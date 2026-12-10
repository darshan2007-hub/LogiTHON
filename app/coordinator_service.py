"""Service layer for shipment-scoped coordination evaluation and atomic state persistence."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from app.coordinator_planner import CoordinatorPlanner, ShipmentCoordinationContext
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.document_validator import DocumentValidator
from app.event_delivery_service import EventDeliveryService
from app.schemas import (
    ActivityAction,
    ActivityLogRecord,
    AgentEvent,
    AgentName,
    CoordinationPlanEvaluation,
    CoordinatorProcessedEventRecord,
    DocumentType,
    DocumentValidationResult,
    EventDelivery,
    ShipmentCoordinationState,
)


class CoordinationValidationError(ValueError):
    """Raised when a coordination operation violates shipment boundary or state invariants."""


class CoordinatorService:
    """Coordinates shipment context assembly, planner evaluation, and atomic state persistence."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        delivery_service: Optional[EventDeliveryService] = None,
        planner: Optional[CoordinatorPlanner] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.delivery_service = delivery_service or EventDeliveryService(
            data_loader=self.data_loader
        )
        self.planner = planner or CoordinatorPlanner()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _log_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        description: str,
        related_record_id: str,
        timestamp: datetime,
    ) -> ActivityLogRecord:
        record = ActivityLogRecord(
            activity_id=f"ACT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=ActivityAction.COORDINATION_UPDATED,
            description=description,
            related_record_id=related_record_id,
            timestamp=timestamp,
        )
        return self.data_loader.save_activity(record)

    def load_context(
        self,
        shipment_id: str,
        *,
        allow_missing_plan: bool = False,
        now: Optional[datetime] = None,
    ) -> ShipmentCoordinationContext:
        """Load persisted records strictly scoped to `shipment_id` without modifying shipment status."""
        current_time = now or self.clock()
        plan = self.data_loader.get_plan(shipment_id)
        if plan is None and not allow_missing_plan:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )

        documents = [
            d for d in self.data_loader.list_documents(shipment_id) if d.shipment_id == shipment_id
        ]
        validations: Dict[str, DocumentValidationResult] = {}
        for doc in documents:
            try:
                val = self.data_loader.get_document_validation(doc.document_id)
                if val.shipment_id == shipment_id:
                    validations[doc.document_id] = val
            except RecordNotFoundError:
                continue

        requirements = self.data_loader.get_document_requirements(shipment_id)
        missing_types: List[DocumentType] = []
        if requirements is not None:
            missing_types, _ = DocumentValidator.evaluate_missing_documents(
                requirements, documents
            )

        blockers = [
            b
            for b in self.data_loader.list_blockers(shipment_id=shipment_id)
            if b.shipment_id == shipment_id
        ]
        collaborations = [
            c
            for c in self.data_loader.list_collaborations(shipment_id=shipment_id)
            if c.shipment_id == shipment_id
        ]
        tasks = [
            t
            for t in self.data_loader.list_tasks(shipment_id=shipment_id)
            if t.shipment_id == shipment_id
        ]
        outbox_records = [
            o
            for o in self.data_loader.list_outbox_records(shipment_id=shipment_id)
            if o.shipment_id == shipment_id
        ]

        pending_deliveries: Dict[str, List[EventDelivery]] = {}
        for agent in (
            AgentName.COORDINATOR_AGENT,
            AgentName.BLOCKER_AGENT,
            AgentName.UPDATE_AGENT,
        ):
            pending_deliveries[agent.value] = [
                d
                for d in self.delivery_service.list_pending_deliveries(
                    agent, shipment_id=shipment_id, now=current_time
                )
                if d.shipment_id == shipment_id
            ]

        previous_state = self.data_loader.get_coordination_state(shipment_id)

        return ShipmentCoordinationContext(
            shipment_id=shipment_id,
            plan=plan,
            documents=documents,
            document_validations=validations,
            requirements=requirements,
            missing_document_types=missing_types,
            blockers=blockers,
            collaborations=collaborations,
            tasks=tasks,
            outbox_records=outbox_records,
            pending_deliveries=pending_deliveries,
            previous_state=previous_state,
            now=current_time,
        )

    def evaluate_shipment(
        self,
        shipment_id: str,
        *,
        event: Optional[AgentEvent] = None,
        allow_missing_plan: bool = False,
        now: Optional[datetime] = None,
    ) -> CoordinationPlanEvaluation:
        """Assemble single-shipment context and compute bounded coordination decisions."""
        context = self.load_context(
            shipment_id, allow_missing_plan=allow_missing_plan, now=now
        )
        return self.planner.evaluate(context, event=event)

    @staticmethod
    def _build_next_state(
        *,
        shipment_id: str,
        current: Optional[ShipmentCoordinationState],
        evaluation: CoordinationPlanEvaluation,
        now: datetime,
        event: Optional[AgentEvent] = None,
        consumer_idempotency_key: Optional[str] = None,
        increment_processed: bool = False,
    ) -> ShipmentCoordinationState:
        base_created = current.created_at if current is not None else now
        processed_count = current.processed_event_count if current is not None else 0
        if increment_processed:
            processed_count += 1

        return ShipmentCoordinationState(
            shipment_id=shipment_id,
            coordination_phase=evaluation.recommended_phase,
            last_event_id=(
                event.event_id
                if event is not None
                else (current.last_event_id if current is not None else None)
            ),
            last_correlation_id=(
                event.correlation_id
                if event is not None
                else (current.last_correlation_id if current is not None else None)
            ),
            last_consumer_idempotency_key=(
                consumer_idempotency_key
                if consumer_idempotency_key is not None
                else (current.last_consumer_idempotency_key if current is not None else None)
            ),
            processed_event_count=processed_count,
            open_blocker_count=evaluation.open_blocker_count,
            document_issue_count=evaluation.document_issue_count,
            accepted_partner_count=evaluation.accepted_partner_count,
            open_task_count=evaluation.open_task_count,
            failed_outbox_count=evaluation.failed_outbox_count,
            pending_delivery_counts=evaluation.pending_delivery_counts,
            last_error=None,
            version=(current.version + 1) if current is not None else 1,
            created_at=base_created,
            updated_at=now,
        )

    def record_event_coordination(
        self,
        event: AgentEvent,
        *,
        consumer_idempotency_key: str,
        target_shipment_id: Optional[str] = None,
        allow_missing_plan: bool = False,
        now: Optional[datetime] = None,
    ) -> Tuple[ShipmentCoordinationState, CoordinationPlanEvaluation, bool]:
        """Evaluate shipment and atomically record processed event + updated coordination state."""
        shipment_id = target_shipment_id or event.shipment_id
        if event.shipment_id != shipment_id:
            raise CoordinationValidationError(
                f"Event '{event.event_id}' belongs to shipment '{event.shipment_id}', "
                f"cannot mutate coordination state for '{shipment_id}'."
            )

        current_time = now or self.clock()
        evaluation = self.evaluate_shipment(
            shipment_id,
            event=event,
            allow_missing_plan=allow_missing_plan,
            now=current_time,
        )
        summary_action = (
            evaluation.decisions[0].action_taken
            if evaluation.decisions
            else "coordination_snapshot_refreshed"
        )
        processed_rec = CoordinatorProcessedEventRecord(
            record_id=f"CPE-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            event_id=event.event_id,
            consumer_idempotency_key=consumer_idempotency_key,
            action_taken=summary_action,
            created_at=current_time,
        )

        saved_state, applied_new = self.data_loader.apply_coordination_event_atomic(
            processed_event=processed_rec,
            state_builder=lambda cur: self._build_next_state(
                shipment_id=shipment_id,
                current=cur,
                evaluation=evaluation,
                now=current_time,
                event=event,
                consumer_idempotency_key=consumer_idempotency_key,
                increment_processed=True,
            ),
        )

        if applied_new:
            self._log_activity(
                shipment_id=shipment_id,
                actor_id=AgentName.COORDINATOR_AGENT.value,
                description=(
                    f"Coordinator phase evaluated to '{saved_state.coordination_phase.value}' "
                    f"on event {event.event_type.value} ({event.event_id}); "
                    "does not alter shipment execution status."
                ),
                related_record_id=event.event_id,
                timestamp=current_time,
            )

        return saved_state, evaluation, applied_new

    def refresh_coordination_state(
        self,
        shipment_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> Tuple[ShipmentCoordinationState, CoordinationPlanEvaluation]:
        """Recompute coordination snapshot and persist atomically without touching physical status."""
        current_time = now or self.clock()
        evaluation = self.evaluate_shipment(shipment_id, now=current_time)
        saved = self.data_loader.save_coordination_state_atomic(
            shipment_id,
            lambda cur: self._build_next_state(
                shipment_id=shipment_id,
                current=cur,
                evaluation=evaluation,
                now=current_time,
                increment_processed=False,
            ),
        )
        return saved, evaluation

    def get_coordination_state(self, shipment_id: str) -> Optional[ShipmentCoordinationState]:
        """Retrieve persisted ShipmentCoordinationState after verifying shipment plan exists."""
        if self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )
        return self.data_loader.get_coordination_state(shipment_id)

    def get_live_coordination_state(
        self,
        shipment_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> ShipmentCoordinationState:
        """Return live ShipmentCoordinationState view without mutating stored physical shipment state."""
        current_time = now or self.clock()
        stored = self.get_coordination_state(shipment_id)
        evaluation = self.evaluate_shipment(shipment_id, now=current_time)
        snapshot = self._build_next_state(
            shipment_id=shipment_id,
            current=stored,
            evaluation=evaluation,
            now=current_time,
            increment_processed=False,
        )
        if stored is not None:
            return snapshot.model_copy(update={"version": stored.version})
        return snapshot.model_copy(update={"version": 1})

    def list_processed_events(
        self, shipment_id: str
    ) -> List[CoordinatorProcessedEventRecord]:
        """List deduplicated events committed for shipment_id."""
        if self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )
        return self.data_loader.list_processed_coordinator_events(shipment_id)
