"""Transactional workflow outbox builders and idempotent dispatcher."""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from app.data_loader import LogisticsDataLoader
from app.event_delivery_service import sanitize_delivery_error
from app.event_service import DuplicateEventError, EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationRecord,
    CollaborationStatus,
    LogisticsPlanResponse,
    OutboxStatus,
    ShipmentTaskRecord,
    TaskStatus,
    WorkflowEventOutboxRecord,
)


def is_workflow_event_emission_enabled(explicit: Optional[bool] = None) -> bool:
    """Check whether workflow producer event emission is enabled (defaults to False)."""
    if explicit is not None:
        return bool(explicit)
    return os.getenv("EMIT_WORKFLOW_EVENTS", "false").strip().lower() == "true"


@dataclass(frozen=True)
class OutboxDispatchSummary:
    """Summary returned after a bounded outbox dispatch/retry pass."""

    retried_count: int = 0
    published_count: int = 0
    failed_count: int = 0
    skipped_max_attempts: int = 0


class WorkflowOutboxService:
    """Creates, dispatches, and safely retries transactional workflow event outbox records."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        event_service: Optional[EventService] = None,
        max_attempts: Optional[int] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.event_service = event_service or EventService(data_loader=self.data_loader)
        if max_attempts is None:
            env_max = int(os.getenv("WORKFLOW_OUTBOX_MAX_ATTEMPTS", "5"))
            self.max_attempts = max(1, min(20, env_max))
        else:
            self.max_attempts = max(1, min(20, int(max_attempts)))

    @staticmethod
    def _plan_digest(plan: LogisticsPlanResponse) -> str:
        canonical = "|".join(
            [
                plan.shipment_id,
                plan.exporter_id,
                plan.planning_status.value,
                plan.shipment_analysis.recommended_mode,
                str(len(plan.origin_port_recommendations)),
                str(len(plan.destination_port_recommendations)),
                str(len(plan.route_recommendations)),
            ]
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def _task_update_digest(task: ShipmentTaskRecord) -> str:
        canonical = "|".join(
            [
                task.task_id,
                task.status.value,
                task.title,
                task.description or "",
                task.assigned_to or "",
                task.due_date.isoformat() if task.due_date else "",
                task.priority or "",
                task.category or "",
            ]
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def build_shipment_created_outbox(plan: LogisticsPlanResponse) -> WorkflowEventOutboxRecord:
        """Construct SHIPMENT_CREATED outbox entry attributed strictly to PLATFORM_SERVICE."""
        now = datetime.now(timezone.utc)
        key = f"wf:shipment:{plan.shipment_id}:created"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=plan.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=plan.shipment_id,
                event_type=AgentEventType.SHIPMENT_CREATED,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=f"Shipment {plan.shipment_id} registered for exporter {plan.exporter_id}.",
                    data_source="system",
                    related_record_id=plan.shipment_id,
                    status="created",
                    details={"shipment_id": plan.shipment_id},
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    def build_plan_generated_outbox(self, plan: LogisticsPlanResponse) -> WorkflowEventOutboxRecord:
        """Construct PLAN_GENERATED outbox entry attributed genuinely to LOGISTICS_PLANNING_AGENT."""
        now = datetime.now(timezone.utc)
        digest = self._plan_digest(plan)
        key = f"wf:plan:{plan.shipment_id}:generated:{digest}"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=plan.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=plan.shipment_id,
                event_type=AgentEventType.PLAN_GENERATED,
                source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=(
                        f"Logistics plan generated for {plan.shipment_id} "
                        f"(status='{plan.planning_status.value}', mode='{plan.shipment_analysis.recommended_mode}')."
                    ),
                    data_source=plan.data_source.value if plan.data_source.value in {"demo", "verified"} else "system",
                    related_record_id=plan.shipment_id,
                    status=plan.planning_status.value,
                    details={
                        "planning_status": plan.planning_status.value,
                        "recommended_mode": plan.shipment_analysis.recommended_mode,
                        "origin_port_count": len(plan.origin_port_recommendations),
                        "destination_port_count": len(plan.destination_port_recommendations),
                        "route_count": len(plan.route_recommendations),
                    },
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def build_partner_invited_outbox(record: CollaborationRecord) -> WorkflowEventOutboxRecord:
        """Construct PARTNER_INVITED outbox entry attributed strictly to PLATFORM_SERVICE."""
        now = datetime.now(timezone.utc)
        key = f"wf:collab:{record.collaboration_id}:invited"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=record.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=record.shipment_id,
                event_type=AgentEventType.PARTNER_INVITED,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=(
                        f"Collaboration invitation {record.collaboration_id} sent for "
                        f"role '{record.partner_service_type.value}'."
                    ),
                    data_source="demo" if record.is_fictional_demo else "system",
                    is_fictional_demo=record.is_fictional_demo,
                    related_record_id=record.collaboration_id,
                    status=record.status.value,
                    details={
                        "collaboration_id": record.collaboration_id,
                        "partner_id": record.partner_id,
                        "partner_service_type": record.partner_service_type.value,
                    },
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def build_partner_responded_outbox(record: CollaborationRecord) -> WorkflowEventOutboxRecord:
        """Construct PARTNER_ACCEPTED or PARTNER_REJECTED outbox entry under PLATFORM_SERVICE."""
        now = datetime.now(timezone.utc)
        event_type = (
            AgentEventType.PARTNER_ACCEPTED
            if record.status == CollaborationStatus.ACCEPTED
            else AgentEventType.PARTNER_REJECTED
        )
        key = f"wf:collab:{record.collaboration_id}:{record.status.value}"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=record.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=record.shipment_id,
                event_type=event_type,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=(
                        f"Partner {record.partner_id} {record.status.value} invitation "
                        f"{record.collaboration_id} ({record.partner_service_type.value})."
                    ),
                    data_source="demo" if record.is_fictional_demo else "system",
                    is_fictional_demo=record.is_fictional_demo,
                    related_record_id=record.collaboration_id,
                    status=record.status.value,
                    details={
                        "collaboration_id": record.collaboration_id,
                        "partner_id": record.partner_id,
                        "partner_service_type": record.partner_service_type.value,
                    },
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def build_task_created_outbox(task: ShipmentTaskRecord) -> WorkflowEventOutboxRecord:
        """Construct TASK_CREATED outbox entry under PLATFORM_SERVICE."""
        now = datetime.now(timezone.utc)
        key = f"wf:task:{task.task_id}:created"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=task.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=task.shipment_id,
                event_type=AgentEventType.TASK_CREATED,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=f"Task '{task.title}' ({task.task_id}) created for shipment {task.shipment_id}.",
                    data_source="system",
                    related_record_id=task.task_id,
                    status=task.status.value,
                    details={
                        "task_id": task.task_id,
                        "status": task.status.value,
                        "priority": task.priority,
                        "category": task.category,
                    },
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    def build_task_updated_outbox(self, task: ShipmentTaskRecord) -> WorkflowEventOutboxRecord:
        """Construct TASK_COMPLETED or TASK_UPDATED outbox entry under PLATFORM_SERVICE."""
        now = datetime.now(timezone.utc)
        event_type = (
            AgentEventType.TASK_COMPLETED
            if task.status == TaskStatus.COMPLETED
            else AgentEventType.TASK_UPDATED
        )
        digest = self._task_update_digest(task)
        key = f"wf:task:{task.task_id}:{event_type.value.lower()}:{digest}"
        return WorkflowEventOutboxRecord(
            outbox_id=f"OBX-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=task.shipment_id,
            idempotency_key=key,
            event_request=AgentEventCreateRequest(
                shipment_id=task.shipment_id,
                event_type=event_type,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=key,
                payload=AgentEventPayload(
                    summary=(
                        f"Task '{task.title}' ({task.task_id}) updated -> status='{task.status.value}'."
                    ),
                    data_source="system",
                    related_record_id=task.task_id,
                    status=task.status.value,
                    details={
                        "task_id": task.task_id,
                        "status": task.status.value,
                        "priority": task.priority,
                        "category": task.category,
                    },
                ),
            ),
            created_at=now,
            updated_at=now,
        )

    def dispatch_outbox_record(
        self, record: WorkflowEventOutboxRecord
    ) -> WorkflowEventOutboxRecord:
        """Publish one outbox record idempotently and update status without raising on transient failure."""
        if record.status == OutboxStatus.PUBLISHED:
            return record

        now = datetime.now(timezone.utc)
        if record.attempt_count >= self.max_attempts:
            return record

        next_attempts = record.attempt_count + 1
        try:
            event, _created = self.event_service.publish_event_with_status(
                record.event_request,
                authenticated_source_agent=record.event_request.source_agent,
                validate_shipment=False,
            )
            updated = record.model_copy(
                update={
                    "status": OutboxStatus.PUBLISHED,
                    "published_event_id": event.event_id,
                    "attempt_count": next_attempts,
                    "last_error": None,
                    "updated_at": now,
                }
            )
            return self.data_loader.update_outbox_record(updated)
        except DuplicateEventError as exc:
            # Conflicting idempotency key cannot be retried safely with same payload
            safe_err = sanitize_delivery_error(str(exc))
            failed = record.model_copy(
                update={
                    "status": OutboxStatus.PUBLISH_FAILED,
                    "attempt_count": self.max_attempts,
                    "last_error": safe_err,
                    "updated_at": now,
                }
            )
            try:
                return self.data_loader.update_outbox_record(failed)
            except Exception:
                return failed
        except Exception as exc:
            safe_err = sanitize_delivery_error(str(exc))
            failed = record.model_copy(
                update={
                    "status": OutboxStatus.PUBLISH_FAILED,
                    "attempt_count": next_attempts,
                    "last_error": safe_err,
                    "updated_at": now,
                }
            )
            try:
                return self.data_loader.update_outbox_record(failed)
            except Exception:
                return failed

    def count_retryable_outbox(self, *, shipment_id: Optional[str] = None) -> int:
        """Count outbox records still eligible for retry under max_attempts."""
        pending = self.data_loader.list_outbox_records(
            shipment_id=shipment_id,
            statuses=[OutboxStatus.PENDING, OutboxStatus.PUBLISH_FAILED],
        )
        return sum(1 for rec in pending if rec.attempt_count < self.max_attempts)

    def retry_pending_outbox(
        self,
        *,
        shipment_id: Optional[str] = None,
        max_items: int = 50,
    ) -> OutboxDispatchSummary:
        """Retry eligible PENDING / PUBLISH_FAILED outbox records safely up to max_attempts."""
        candidates = self.data_loader.list_outbox_records(
            shipment_id=shipment_id,
            statuses=[OutboxStatus.PENDING, OutboxStatus.PUBLISH_FAILED],
        )
        retried = 0
        published = 0
        failed = 0
        skipped_max = 0

        for rec in candidates:
            if rec.attempt_count >= self.max_attempts:
                skipped_max += 1
                continue
            if retried >= max_items:
                break
            retried += 1
            after = self.dispatch_outbox_record(rec)
            if after.status == OutboxStatus.PUBLISHED:
                published += 1
            else:
                failed += 1

        return OutboxDispatchSummary(
            retried_count=retried,
            published_count=published,
            failed_count=failed,
            skipped_max_attempts=skipped_max,
        )
