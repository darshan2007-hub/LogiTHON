"""Collaboration workflow, shipment task management, and activity logging service."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.schemas import (
    ActivityAction,
    ActivityListResponse,
    ActivityLogRecord,
    CollaborationInviteRequest,
    CollaborationRecord,
    CollaborationRespondRequest,
    CollaborationStatus,
    LogisticsPlanResponse,
    OutboxStatus,
    ShipmentCollaborationsResponse,
    ShipmentTaskCreateRequest,
    ShipmentTaskRecord,
    ShipmentTasksListResponse,
    ShipmentTaskUpdateRequest,
    TaskStatus,
    WorkflowEventOutboxRecord,
)
from app.workflow_outbox import (
    WorkflowOutboxService,
    is_workflow_event_emission_enabled,
)


class CollaborationValidationError(ValueError):
    """Raised when a collaboration invitation or task update violates business rules."""


class DemoCollaborationNotAllowedError(PermissionError):
    """Raised when inviting a fictional demo partner while demo collaborations are disabled."""


class UnauthorizedPartnerActionError(PermissionError):
    """Raised when a partner attempts to respond to another partner's invitation."""


class DuplicateInvitationError(Exception):
    """Raised when an active invitation already exists for the same shipment and partner."""


class InvalidCollaborationStateError(Exception):
    """Raised when responding to an invitation or updating a task in a terminal state."""


class CollaborationService:
    """Coordinates partner invitations, responses, tasks, and stored activity events."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        allow_demo_collaborations: Optional[bool] = None,
        outbox_service: Optional[WorkflowOutboxService] = None,
        emit_workflow_events: Optional[bool] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.outbox_service = outbox_service or WorkflowOutboxService(
            data_loader=self.data_loader
        )
        self.emit_workflow_events = emit_workflow_events
        if allow_demo_collaborations is None:
            env_val = os.getenv("ALLOW_DEMO_COLLABORATIONS")
            if env_val is not None:
                self.allow_demo_collaborations = env_val.strip().lower() == "true"
            else:
                # Default to permitted only in json/sqlite demo setups; disabled by default in postgresql
                self.allow_demo_collaborations = self.data_loader.backend in {"json", "sqlite"}
        else:
            self.allow_demo_collaborations = allow_demo_collaborations

    def _should_emit_events(self) -> bool:
        return is_workflow_event_emission_enabled(self.emit_workflow_events)

    def _require_shipment_plan(self, shipment_id: str) -> LogisticsPlanResponse:
        plan = self.data_loader.get_plan(shipment_id)
        if plan is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan before collaborating."
            )
        return plan

    def _build_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        action: ActivityAction,
        description: str,
        related_record_id: Optional[str] = None,
    ) -> ActivityLogRecord:
        return ActivityLogRecord(
            activity_id=f"ACT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=description,
            related_record_id=related_record_id,
            timestamp=datetime.now(timezone.utc),
        )

    def _log_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        action: ActivityAction,
        description: str,
        related_record_id: Optional[str] = None,
    ) -> ActivityLogRecord:
        record = self._build_activity(
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=description,
            related_record_id=related_record_id,
        )
        return self.data_loader.save_activity(record)

    def _dispatch_outbox_if_pending(
        self, candidate: Optional[WorkflowEventOutboxRecord]
    ) -> None:
        """Dispatch an outbox item only if not already PUBLISHED (prevents duplicate retries)."""
        if candidate is None:
            return
        existing = [
            o
            for o in self.data_loader.list_outbox_records(shipment_id=candidate.shipment_id)
            if o.idempotency_key == candidate.idempotency_key
        ]
        target = existing[0] if existing else candidate
        if target.status == OutboxStatus.PUBLISHED:
            return
        self.outbox_service.dispatch_outbox_record(target)

    def record_plan_generated(
        self,
        plan: LogisticsPlanResponse,
        authenticated_actor_id: Optional[str] = None,
        *,
        is_new_shipment: Optional[bool] = None,
    ) -> ActivityLogRecord:
        """Record activity and, when enabled, atomic SHIPMENT_CREATED + PLAN_GENERATED outbox events."""
        actor = authenticated_actor_id or plan.exporter_id
        activity = self._build_activity(
            shipment_id=plan.shipment_id,
            actor_id=actor,
            action=ActivityAction.SHIPMENT_STATUS_UPDATED,
            description=(
                f"Logistics plan status set to '{plan.planning_status.value}' "
                f"(mode={plan.shipment_analysis.recommended_mode})."
            ),
            related_record_id=plan.shipment_id,
        )
        if not self._should_emit_events():
            self.data_loader.save_plan_with_outbox(
                plan,
                activity=activity,
                outbox_records=[],
            )
            return activity

        outbox_items: List[WorkflowEventOutboxRecord] = []
        created_flag = (
            is_new_shipment
            if is_new_shipment is not None
            else (self.data_loader.get_plan(plan.shipment_id) is None)
        )
        if created_flag:
            outbox_items.append(self.outbox_service.build_shipment_created_outbox(plan))
        outbox_items.append(self.outbox_service.build_plan_generated_outbox(plan))

        self.data_loader.save_plan_with_outbox(
            plan,
            activity=activity,
            outbox_records=outbox_items,
        )
        for item in outbox_items:
            self._dispatch_outbox_if_pending(item)
        return activity

    def invite_partner(
        self,
        request: CollaborationInviteRequest,
        authenticated_actor_id: Optional[str] = None,
    ) -> CollaborationRecord:
        """Create a pending ('invited') collaboration request without confirming a booking."""
        actor_id = authenticated_actor_id or request.invited_by or request.exporter_id
        assert actor_id is not None

        plan = self._require_shipment_plan(request.shipment_id)
        partner = self.data_loader.get_partner_by_id(request.partner_id)

        if partner.service_type != request.partner_service_type:
            raise CollaborationValidationError(
                f"Partner '{partner.partner_id}' has service_type '{partner.service_type.value}', "
                f"which does not match requested '{request.partner_service_type.value}'."
            )

        if (partner.is_fictional_demo or partner.data_source == "demo") and not self.allow_demo_collaborations:
            raise DemoCollaborationNotAllowedError(
                f"Partner '{partner.partner_id}' is a fictional demo record and demo collaborations are disabled."
            )

        existing_collabs = self.data_loader.list_collaborations(shipment_id=request.shipment_id)
        for existing in existing_collabs:
            if (
                existing.partner_id == request.partner_id
                and existing.status in {CollaborationStatus.INVITED, CollaborationStatus.ACCEPTED}
            ):
                raise DuplicateInvitationError(
                    f"An active invitation ({existing.collaboration_id}, status='{existing.status.value}') "
                    f"already exists for shipment '{request.shipment_id}' and partner '{request.partner_id}'."
                )

        responsibility = (
            request.requested_responsibility
            or f"{request.partner_service_type.value} collaboration for shipment {request.shipment_id}"
        )
        message_text = request.message if request.message is not None else request.message_to_partner
        now = datetime.now(timezone.utc)

        record = CollaborationRecord(
            collaboration_id=f"COL-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=request.shipment_id,
            exporter_id=request.exporter_id or plan.exporter_id,
            invited_by=actor_id,
            partner_id=partner.partner_id,
            partner_user_id=request.partner_user_id,
            partner_name=partner.organization_name,
            partner_service_type=partner.service_type,
            requested_responsibility=responsibility,
            shipment_snapshot={
                "shipment_id": plan.shipment_id,
                "exporter_id": plan.exporter_id,
                "cargo_category": plan.shipment_analysis.cargo_category,
                "recommended_mode": plan.shipment_analysis.recommended_mode,
                "total_weight_kg": plan.shipment_analysis.total_weight_kg,
                "total_volume_cbm": plan.shipment_analysis.total_volume_cbm,
            },
            selected_origin_port_id=request.selected_origin_port_id,
            selected_destination_port_id=request.selected_destination_port_id,
            selected_origin_port_code=request.selected_origin_port_code,
            selected_destination_port_code=request.selected_destination_port_code,
            message_to_partner=message_text,
            status=CollaborationStatus.INVITED,
            is_fictional_demo=partner.is_fictional_demo,
            data_source=partner.data_source,
            created_at=now,
            updated_at=now,
        )
        activity = self._build_activity(
            shipment_id=request.shipment_id,
            actor_id=actor_id,
            action=ActivityAction.INVITATION_CREATED,
            description=(
                f"Invited {partner.organization_name} ({partner.partner_id}) as "
                f"{partner.service_type.value}."
            ),
            related_record_id=record.collaboration_id,
        )
        outbox = (
            self.outbox_service.build_partner_invited_outbox(record)
            if self._should_emit_events()
            else None
        )
        saved = self.data_loader.save_collaboration_with_outbox(
            record, activity=activity, outbox_record=outbox
        )
        self._dispatch_outbox_if_pending(outbox)
        return saved

    def respond_to_invitation(
        self,
        request: CollaborationRespondRequest,
        authenticated_partner_id: Optional[str] = None,
        authenticated_actor_id: Optional[str] = None,
    ) -> CollaborationRecord:
        """Record a partner's acceptance or rejection for a pending invitation."""
        acting_partner_id = authenticated_partner_id or request.partner_id
        record = self.data_loader.get_collaboration(request.collaboration_id)

        if acting_partner_id != record.partner_id:
            raise UnauthorizedPartnerActionError(
                f"Partner '{acting_partner_id}' is not authorized to respond to invitation "
                f"'{record.collaboration_id}' addressed to '{record.partner_id}'."
            )

        resolved_user_id = (
            authenticated_actor_id or request.partner_user_id or record.partner_user_id
        )
        if authenticated_actor_id is not None and record.partner_user_id is None:
            raise UnauthorizedPartnerActionError(
                f"Invitation '{record.collaboration_id}' has no bound partner_user_id account "
                "and cannot be claimed by an arbitrary authenticated user."
            )
        if (
            record.partner_user_id is not None
            and resolved_user_id is not None
            and resolved_user_id != record.partner_user_id
        ):
            raise UnauthorizedPartnerActionError(
                f"User account '{resolved_user_id}' cannot respond to invitation "
                f"'{record.collaboration_id}' assigned to '{record.partner_user_id}'."
            )

        if record.status != CollaborationStatus.INVITED:
            raise InvalidCollaborationStateError(
                f"Invitation '{record.collaboration_id}' already has status '{record.status.value}' "
                "and can no longer receive a response."
            )

        new_status = (
            CollaborationStatus.ACCEPTED
            if request.response == "accepted"
            else CollaborationStatus.REJECTED
        )
        now = datetime.now(timezone.utc)
        updated_rec = record.model_copy(
            update={
                "status": new_status,
                "partner_note": (
                    request.response_message
                    if request.response_message is not None
                    else record.partner_note
                ),
                "partner_user_id": (
                    resolved_user_id if resolved_user_id is not None else record.partner_user_id
                ),
                "updated_at": now,
                "responded_at": now,
            }
        )

        action = (
            ActivityAction.INVITATION_ACCEPTED
            if new_status == CollaborationStatus.ACCEPTED
            else ActivityAction.INVITATION_REJECTED
        )
        actor_for_log = resolved_user_id or acting_partner_id
        activity = self._build_activity(
            shipment_id=updated_rec.shipment_id,
            actor_id=actor_for_log,
            action=action,
            description=(
                f"Partner '{updated_rec.partner_name}' ({acting_partner_id}) {new_status.value} "
                f"invitation '{updated_rec.collaboration_id}'."
            ),
            related_record_id=updated_rec.collaboration_id,
        )
        outbox = (
            self.outbox_service.build_partner_responded_outbox(updated_rec)
            if self._should_emit_events()
            else None
        )
        updated = self.data_loader.save_collaboration_with_outbox(
            updated_rec, activity=activity, outbox_record=outbox
        )
        self._dispatch_outbox_if_pending(outbox)
        return updated

    def list_shipment_collaborations(self, shipment_id: str) -> ShipmentCollaborationsResponse:
        """Retrieve all collaboration records for a shipment."""
        self._require_shipment_plan(shipment_id)
        records = self.data_loader.list_collaborations(shipment_id=shipment_id)
        records.sort(key=lambda r: r.created_at)
        return ShipmentCollaborationsResponse(
            shipment_id=shipment_id,
            count=len(records),
            collaborations=records,
        )

    def list_shipment_activities(self, shipment_id: str) -> ActivityListResponse:
        """Retrieve chronological stored activity events for a shipment."""
        self._require_shipment_plan(shipment_id)
        activities = self.data_loader.list_activities(shipment_id=shipment_id)
        return ActivityListResponse(
            shipment_id=shipment_id,
            count=len(activities),
            activities=activities,
        )

    def create_task(
        self,
        shipment_id: str,
        request: ShipmentTaskCreateRequest,
        authenticated_actor_id: Optional[str] = None,
    ) -> ShipmentTaskRecord:
        """Create a shipment preparation task and log a task_created event."""
        self._require_shipment_plan(shipment_id)
        actor_id = authenticated_actor_id or request.created_by
        now = datetime.now(timezone.utc)

        task = ShipmentTaskRecord(
            task_id=f"TSK-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            title=request.title,
            description=request.description,
            assigned_to=request.assigned_to,
            created_by=actor_id,
            status=TaskStatus.PENDING,
            due_date=request.due_date,
            priority=request.priority,
            category=request.category,
            idempotency_key=request.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        activity = self._build_activity(
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=ActivityAction.TASK_CREATED,
            description=f"Created task '{task.title}' ({task.task_id}).",
            related_record_id=task.task_id,
        )
        outbox = (
            self.outbox_service.build_task_created_outbox(task)
            if self._should_emit_events()
            else None
        )
        saved, created_new = self.data_loader.save_task_idempotent_with_outbox(
            task, activity=activity, outbox_record=outbox
        )
        if created_new:
            self._dispatch_outbox_if_pending(outbox)
        return saved

    def list_tasks(self, shipment_id: str) -> ShipmentTasksListResponse:
        """List all tasks belonging to a shipment."""
        self._require_shipment_plan(shipment_id)
        tasks = self.data_loader.list_tasks(shipment_id=shipment_id)
        return ShipmentTasksListResponse(
            shipment_id=shipment_id,
            count=len(tasks),
            tasks=tasks,
        )

    def update_task(
        self,
        shipment_id: str,
        task_id: str,
        request: ShipmentTaskUpdateRequest,
        authenticated_actor_id: Optional[str] = None,
    ) -> ShipmentTaskRecord:
        """Update a shipment task with state-transition validation and activity logging."""
        self._require_shipment_plan(shipment_id)
        existing = self.data_loader.get_task(task_id)
        if existing.shipment_id != shipment_id:
            raise RecordNotFoundError(
                f"Task '{task_id}' does not belong to shipment '{shipment_id}'."
            )

        if existing.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            raise InvalidCollaborationStateError(
                f"Task '{task_id}' is already '{existing.status.value}' and cannot be modified."
            )

        actor_id = authenticated_actor_id or request.updated_by
        updates = {
            "updated_at": datetime.now(timezone.utc),
        }
        if request.title is not None:
            updates["title"] = request.title
        if request.description is not None:
            updates["description"] = request.description
        if request.assigned_to is not None:
            updates["assigned_to"] = request.assigned_to
        if request.due_date is not None:
            updates["due_date"] = request.due_date
        if request.priority is not None:
            updates["priority"] = request.priority
        if request.category is not None:
            updates["category"] = request.category
        if request.status is not None:
            updates["status"] = request.status

        updated = existing.model_copy(update=updates)

        if updated.status == TaskStatus.COMPLETED:
            action = ActivityAction.TASK_COMPLETED
            desc = f"Completed task '{updated.title}' ({updated.task_id})."
        elif updated.status == TaskStatus.CANCELLED:
            action = ActivityAction.TASK_CANCELLED
            desc = f"Cancelled task '{updated.title}' ({updated.task_id})."
        else:
            action = ActivityAction.TASK_UPDATED
            desc = f"Updated task '{updated.title}' ({updated.task_id}) -> status='{updated.status.value}'."

        activity = self._build_activity(
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=desc,
            related_record_id=updated.task_id,
        )
        outbox = (
            self.outbox_service.build_task_updated_outbox(updated)
            if self._should_emit_events()
            else None
        )
        saved = self.data_loader.save_task_with_outbox(
            updated, activity=activity, outbox_record=outbox
        )
        self._dispatch_outbox_if_pending(outbox)
        return saved
