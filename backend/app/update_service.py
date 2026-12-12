"""Service layer managing ShipmentUpdate generation, private stakeholder notifications, and read state."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional, Sequence

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.notification_adapters import (
    InAppNotificationAdapter,
    NotificationAdapter,
    default_notification_adapters,
)
from app.schemas import (
    ActivityAction,
    ActivityLogRecord,
    AgentEvent,
    AgentName,
    NotificationChannel,
    NotificationListResponse,
    NotificationRecord,
    NotificationStatus,
    ShipmentUpdate,
    ShipmentUpdateListResponse,
    StakeholderRole,
    UpdateCategory,
    UpdateProcessingResult,
)
from app.update_message_builder import BuiltUpdateMessages, sanitize_update_text


class UnauthorizedNotificationAccessError(PermissionError):
    """Raised when a stakeholder attempts to read or modify another stakeholder's notification."""


@dataclass(frozen=True)
class ResolvedRecipient:
    """Concrete stakeholder target resolved from shipment ownership and ACCEPTED collaborations."""

    recipient_user_id: str
    recipient_role: StakeholderRole


class UpdateService:
    """Coordinates idempotent ShipmentUpdate persistence, notification dispatch, and inbox queries."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        adapters: Optional[Sequence[NotificationAdapter]] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.adapters: List[NotificationAdapter] = (
            list(adapters) if adapters is not None else default_notification_adapters()
        )
        # Guarantee in-app adapter is present even if caller supplied external-only adapters
        if not any(a.channel == NotificationChannel.IN_APP for a in self.adapters):
            self.adapters.insert(0, InAppNotificationAdapter())

    def _require_shipment(self, shipment_id: str) -> None:
        if self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )

    def _log_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        action: ActivityAction,
        description: str,
        related_record_id: str,
    ) -> ActivityLogRecord:
        record = ActivityLogRecord(
            activity_id=f"ACT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=description,
            related_record_id=related_record_id,
            timestamp=datetime.now(timezone.utc),
        )
        return self.data_loader.save_activity(record)

    def record_event_update(
        self,
        *,
        event: AgentEvent,
        built: BuiltUpdateMessages,
        recipients: Sequence[ResolvedRecipient],
        idempotency_key: Optional[str] = None,
    ) -> UpdateProcessingResult:
        """Persist ShipmentUpdate idempotently and dispatch channel notifications per recipient."""
        now = datetime.now(timezone.utc)
        upd_idem = idempotency_key or f"upd:{event.event_id}"

        candidate_update = ShipmentUpdate(
            update_id=f"UPD-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=event.shipment_id,
            event_id=event.event_id,
            event_type=event.event_type.value,
            update_category=built.category,
            title=built.title,
            message=built.message,
            stakeholder_messages=built.stakeholder_messages,
            severity=built.severity,
            stakeholder_roles=built.stakeholder_roles,
            source_agent=AgentName.UPDATE_AGENT,
            metadata=built.metadata,
            idempotency_key=upd_idem,
            correlation_id=event.correlation_id,
            generated_by=built.generated_by,  # type: ignore[arg-type]
            created_at=now,
        )

        saved_update, created_new = self.data_loader.save_update_idempotent(candidate_update)
        if created_new:
            self._log_activity(
                shipment_id=saved_update.shipment_id,
                actor_id=AgentName.UPDATE_AGENT.value,
                action=ActivityAction.STAKEHOLDER_UPDATE_CREATED,
                description=(
                    f"Prepared {saved_update.update_category.value} update "
                    f"({saved_update.update_id}) from event {event.event_type.value}."
                ),
                related_record_id=saved_update.update_id,
            )

        # Dispatch In-App first so external mock adapter failures cannot prevent in-app persistence
        ordered_adapters = sorted(
            self.adapters,
            key=lambda a: (0 if a.channel == NotificationChannel.IN_APP else 1, a.channel.value),
        )
        persisted_notifications: List[NotificationRecord] = []
        existing_by_key = (
            {
                n.idempotency_key: n
                for n in self.data_loader.list_notifications(saved_update.shipment_id)
            }
            if not created_new
            else {}
        )

        seen_targets = set()
        for recipient in recipients:
            target_key = (recipient.recipient_user_id, recipient.recipient_role)
            if target_key in seen_targets:
                continue
            seen_targets.add(target_key)

            role_message = sanitize_update_text(
                saved_update.stakeholder_messages.get(
                    recipient.recipient_role.value, saved_update.message
                )
            )

            for adapter in ordered_adapters:
                ntf_idem = (
                    f"ntf:{saved_update.update_id}:{recipient.recipient_user_id}:"
                    f"{recipient.recipient_role.value}:{adapter.channel.value}"
                )
                if ntf_idem in existing_by_key:
                    persisted_notifications.append(existing_by_key[ntf_idem])
                    continue
                base_notif = NotificationRecord(
                    notification_id=f"NTF-{uuid.uuid4().hex[:12].upper()}",
                    update_id=saved_update.update_id,
                    shipment_id=saved_update.shipment_id,
                    event_id=saved_update.event_id,
                    recipient_user_id=recipient.recipient_user_id,
                    recipient_role=recipient.recipient_role,
                    channel=adapter.channel,
                    title=saved_update.title,
                    message=role_message,
                    severity=saved_update.severity,
                    status=NotificationStatus.PREPARED,
                    is_read=False,
                    idempotency_key=ntf_idem,
                    created_at=now,
                    updated_at=now,
                )

                try:
                    dispatch_res = adapter.dispatch(base_notif)
                    final_notif = base_notif.model_copy(
                        update={
                            "status": dispatch_res.status,
                            "delivery_note": dispatch_res.delivery_note,
                            "error_detail": dispatch_res.error_detail,
                        }
                    )
                except Exception as exc:
                    final_notif = base_notif.model_copy(
                        update={
                            "status": NotificationStatus.FAILED,
                            "error_detail": sanitize_update_text(str(exc))[:300]
                            or "Notification adapter error.",
                        }
                    )

                saved_notif, _ = self.data_loader.save_notification_idempotent(final_notif)
                persisted_notifications.append(saved_notif)

        return UpdateProcessingResult(
            update=saved_update,
            created_new=created_new,
            notifications=persisted_notifications,
        )

    def list_shipment_updates(
        self,
        shipment_id: str,
        *,
        category: Optional[UpdateCategory] = None,
    ) -> ShipmentUpdateListResponse:
        self._require_shipment(shipment_id)
        updates = self.data_loader.list_updates(shipment_id, category=category)
        return ShipmentUpdateListResponse(
            shipment_id=shipment_id,
            count=len(updates),
            updates=updates,
        )

    def get_update(self, update_id: str) -> ShipmentUpdate:
        return self.data_loader.get_update(update_id)

    def list_shipment_notifications(
        self,
        shipment_id: str,
        *,
        actor_id: str,
        unread_only: bool = False,
    ) -> NotificationListResponse:
        """Return notifications visible strictly to actor_id (internal agents may inspect all)."""
        self._require_shipment(shipment_id)
        is_internal_agent = actor_id in {agent.value for agent in AgentName}
        recipient_filter = None if is_internal_agent else actor_id
        notifications = self.data_loader.list_notifications(
            shipment_id,
            recipient_user_id=recipient_filter,
            unread_only=unread_only,
        )
        return NotificationListResponse(
            shipment_id=shipment_id,
            count=len(notifications),
            notifications=notifications,
        )

    def get_notification(self, notification_id: str) -> NotificationRecord:
        return self.data_loader.get_notification(notification_id)

    def mark_notification_read(
        self,
        notification_id: str,
        *,
        actor_id: str,
    ) -> NotificationRecord:
        """Mark a notification as read after verifying strict recipient ownership."""
        notif = self.data_loader.get_notification(notification_id)
        is_internal_agent = actor_id in {agent.value for agent in AgentName}
        if not is_internal_agent and notif.recipient_user_id != actor_id:
            raise UnauthorizedNotificationAccessError(
                f"Actor '{actor_id}' cannot access or modify another stakeholder's notification '{notification_id}'."
            )

        if notif.is_read:
            return notif

        now = datetime.now(timezone.utc)
        updated = notif.model_copy(
            update={
                "is_read": True,
                "read_at": now,
                "updated_at": now,
            }
        )
        saved = self.data_loader.update_notification(updated)
        self._log_activity(
            shipment_id=saved.shipment_id,
            actor_id=actor_id,
            action=ActivityAction.NOTIFICATION_MARKED_READ,
            description=f"Marked notification {saved.notification_id} as read.",
            related_record_id=saved.notification_id,
        )
        return saved
