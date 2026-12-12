"""Event handler translating persisted AgentEvents into ShipmentUpdates and verified recipients."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.schemas import (
    AgentEvent,
    AgentEventType,
    CollaborationStatus,
    EventDelivery,
    PartnerServiceType,
    StakeholderRole,
    UpdateProcessingResult,
)
from app.update_message_builder import UpdateMessageBuilder
from app.update_service import ResolvedRecipient, UpdateService
from app.update_templates import EVENT_TEMPLATE_SPECS

_PARTNER_SERVICE_TO_ROLES: Dict[PartnerServiceType, Tuple[StakeholderRole, ...]] = {
    PartnerServiceType.FREIGHT_FORWARDER: (StakeholderRole.FREIGHT_FORWARDER,),
    PartnerServiceType.ORIGIN_CUSTOMS_BROKER: (
        StakeholderRole.CUSTOMS_BROKER,
        StakeholderRole.ORIGIN_CUSTOMS_BROKER,
    ),
    PartnerServiceType.DESTINATION_CUSTOMS_BROKER: (
        StakeholderRole.CUSTOMS_BROKER,
        StakeholderRole.DESTINATION_CUSTOMS_BROKER,
    ),
    PartnerServiceType.TRANSPORTER: (StakeholderRole.TRANSPORTER,),
}


class UnsupportedUpdateEventError(ValueError):
    """Raised when an event type is not registered in EVENT_TEMPLATE_SPECS."""


class UpdateEventHandler:
    """Resolves verified shipment stakeholders and converts events into persisted updates."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        message_builder: Optional[UpdateMessageBuilder] = None,
        update_service: Optional[UpdateService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.message_builder = message_builder or UpdateMessageBuilder()
        self.update_service = update_service or UpdateService(data_loader=self.data_loader)

    def resolve_recipients(
        self,
        shipment_id: str,
        target_roles: List[StakeholderRole],
        *,
        event: Optional[AgentEvent] = None,
    ) -> List[ResolvedRecipient]:
        """Resolve concrete recipients from shipment ownership and ACCEPTED collaborations."""
        plan = self.data_loader.get_plan(shipment_id)
        if plan is None:
            if event is not None and event.event_type == AgentEventType.SHIPMENT_CREATED:
                exp_id = str((event.payload.details or {}).get("exporter_id", "")).strip()
                if exp_id and StakeholderRole.EXPORTER in target_roles:
                    return [
                        ResolvedRecipient(
                            recipient_user_id=exp_id,
                            recipient_role=StakeholderRole.EXPORTER,
                        )
                    ]
                return []
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Cannot prepare notifications."
            )

        recipients: List[ResolvedRecipient] = []
        if StakeholderRole.EXPORTER in target_roles:
            recipients.append(
                ResolvedRecipient(
                    recipient_user_id=plan.exporter_id,
                    recipient_role=StakeholderRole.EXPORTER,
                )
            )

        collabs = self.data_loader.list_collaborations(shipment_id=shipment_id)
        for collab in collabs:
            if collab.status != CollaborationStatus.ACCEPTED:
                continue
            # Strictly map notifications to the authenticated collaborator account ID,
            # never treating business organization partner_id as a user account ID.
            if not collab.partner_user_id:
                continue
            mapped_roles = _PARTNER_SERVICE_TO_ROLES.get(collab.partner_service_type, ())
            for candidate_role in mapped_roles:
                if candidate_role in target_roles:
                    recipients.append(
                        ResolvedRecipient(
                            recipient_user_id=collab.partner_user_id,
                            recipient_role=candidate_role,
                        )
                    )
                    break

        return recipients

    def handle_event(
        self,
        event: AgentEvent,
        *,
        delivery: Optional[EventDelivery] = None,
    ) -> UpdateProcessingResult:
        """Transform event into a deduplicated ShipmentUpdate and channel notifications."""
        if event.event_type not in EVENT_TEMPLATE_SPECS:
            raise UnsupportedUpdateEventError(
                f"Unsupported event_type '{event.event_type}' for Update Agent."
            )

        built = self.message_builder.build(event)
        recipients = self.resolve_recipients(
            event.shipment_id, built.stakeholder_roles, event=event
        )

        idempotency_key = f"upd:{event.event_id}"
        return self.update_service.record_event_update(
            event=event,
            built=built,
            recipients=recipients,
            idempotency_key=idempotency_key,
        )
