"""Blocker Agent consuming Stage 6.1 event deliveries with lease claiming, retries, and loop guards."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import FrozenSet, List, Optional

from app.blocker_service import BlockerService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.event_delivery_service import DeliveryStateError, EventDeliveryService, sanitize_delivery_error
from app.event_service import EventService
from app.schemas import (
    AgentEvent,
    AgentEventType,
    AgentName,
    BlockerAnalysisResponse,
    EventDelivery,
    LeaseRecoveryResponse,
)

IGNORED_BLOCKER_EVENT_TYPES: FrozenSet[AgentEventType] = frozenset(
    {
        AgentEventType.BLOCKER_DETECTED,
        AgentEventType.BLOCKER_UPDATED,
        AgentEventType.BLOCKER_ACKNOWLEDGED,
        AgentEventType.BLOCKER_RESOLVED,
        AgentEventType.BLOCKER_DISMISSED,
        AgentEventType.BLOCKER_ESCALATED,
        AgentEventType.BLOCKER_REOPENED,
    }
)

RELEVANT_BLOCKER_INPUT_EVENTS: FrozenSet[AgentEventType] = frozenset(
    {
        AgentEventType.SHIPMENT_CREATED,
        AgentEventType.SHIPMENT_ANALYZED,
        AgentEventType.PLAN_GENERATED,
        AgentEventType.DOCUMENT_UPLOADED,
        AgentEventType.DOCUMENT_MISSING,
        AgentEventType.DOCUMENT_VALIDATION_FAILED,
        AgentEventType.DOCUMENT_VALIDATION_PASSED,
        AgentEventType.DOCUMENT_NEEDS_REVIEW,
        AgentEventType.DOCUMENT_PROCESSING_FAILED,
        AgentEventType.PARTNER_INVITED,
        AgentEventType.PARTNER_ACCEPTED,
        AgentEventType.PARTNER_REJECTED,
        AgentEventType.TASK_CREATED,
        AgentEventType.TASK_UPDATED,
        AgentEventType.TASK_COMPLETED,
        AgentEventType.SHIPMENT_STATUS_CHANGED,
    }
)


@dataclass
class BlockerDeliveryOutcome:
    """Result of processing a single EventDelivery assigned to AgentName.BLOCKER_AGENT."""

    delivery: EventDelivery
    event: Optional[AgentEvent] = None
    analysis: Optional[BlockerAnalysisResponse] = None
    skipped_self_loop: bool = False
    skipped_irrelevant: bool = False
    error: Optional[str] = None


class BlockerAgent:
    """Autonomous consumer processing AgentName.BLOCKER_AGENT deliveries over Stage 6.1 infrastructure."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        blocker_service: Optional[BlockerService] = None,
        delivery_service: Optional[EventDeliveryService] = None,
        event_service: Optional[EventService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.delivery_service = delivery_service or EventDeliveryService(
            data_loader=self.data_loader
        )
        self.event_service = event_service or EventService(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
        )
        self.blocker_service = blocker_service or BlockerService(
            data_loader=self.data_loader,
            event_service=self.event_service,
        )

    def recover_expired_leases(
        self, *, now: Optional[datetime] = None
    ) -> LeaseRecoveryResponse:
        """Recover expired processing leases back to retry_scheduled or failed."""
        return self.delivery_service.recover_expired_leases(now=now)

    def process_delivery(
        self,
        delivery_id: str,
        *,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> BlockerDeliveryOutcome:
        """Claim, evaluate, and acknowledge a single EventDelivery belonging to BLOCKER_AGENT."""
        current_time = now or datetime.now(timezone.utc)
        claimed = self.delivery_service.claim_delivery(
            delivery_id,
            acting_agent=AgentName.BLOCKER_AGENT,
            worker_id=worker_id or "blocker-agent-worker",
            lease_seconds=lease_seconds,
            now=current_time,
        )

        try:
            event = self.event_service.get_event(claimed.event_id)

            # Prevent infinite event-processing loops: never re-run detection on blocker lifecycle events
            if (
                event.source_agent == AgentName.BLOCKER_AGENT
                or event.event_type in IGNORED_BLOCKER_EVENT_TYPES
            ):
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.BLOCKER_AGENT,
                    now=current_time,
                )
                return BlockerDeliveryOutcome(
                    delivery=processed,
                    event=event,
                    skipped_self_loop=True,
                )

            if event.event_type not in RELEVANT_BLOCKER_INPUT_EVENTS:
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.BLOCKER_AGENT,
                    now=current_time,
                )
                return BlockerDeliveryOutcome(
                    delivery=processed,
                    event=event,
                    skipped_irrelevant=True,
                )

            # If shipment plan does not exist yet on SHIPMENT_CREATED kickoff, wait until plan exists
            plan = self.data_loader.get_plan(event.shipment_id)
            if plan is None and event.event_type == AgentEventType.SHIPMENT_CREATED:
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.BLOCKER_AGENT,
                    now=current_time,
                )
                return BlockerDeliveryOutcome(
                    delivery=processed,
                    event=event,
                    skipped_irrelevant=True,
                )

            analysis = self.blocker_service.analyze_shipment(
                event.shipment_id,
                actor_id=AgentName.BLOCKER_AGENT.value,
                correlation_id=event.correlation_id,
            )
            try:
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.BLOCKER_AGENT,
                    now=current_time,
                )
            except DeliveryStateError as exc:
                latest = self.delivery_service.get_delivery(claimed.delivery_id)
                return BlockerDeliveryOutcome(
                    delivery=latest,
                    event=event,
                    analysis=analysis,
                    error=sanitize_delivery_error(str(exc)),
                )
            return BlockerDeliveryOutcome(
                delivery=processed,
                event=event,
                analysis=analysis,
            )

        except (RecordNotFoundError, ValueError) as exc:
            safe_err = sanitize_delivery_error(str(exc))
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.BLOCKER_AGENT,
                error_detail=safe_err,
                retryable=False,
                now=current_time,
            )
            return BlockerDeliveryOutcome(delivery=failed, error=failed.error_detail or safe_err)

        except Exception as exc:
            safe_err = sanitize_delivery_error(str(exc))
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.BLOCKER_AGENT,
                error_detail=safe_err,
                retryable=True,
                now=current_time,
            )
            return BlockerDeliveryOutcome(delivery=failed, error=failed.error_detail or safe_err)

    def process_pending_deliveries(
        self,
        *,
        shipment_id: Optional[str] = None,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
        max_items: int = 50,
    ) -> List[BlockerDeliveryOutcome]:
        """Claim and process claimable deliveries assigned strictly to BLOCKER_AGENT."""
        current_time = now or datetime.now(timezone.utc)
        pending = self.delivery_service.list_pending_deliveries(
            AgentName.BLOCKER_AGENT, shipment_id=shipment_id, now=current_time
        )
        outcomes: List[BlockerDeliveryOutcome] = []
        for delivery in pending[:max_items]:
            if shipment_id is not None and delivery.shipment_id != shipment_id:
                continue
            try:
                outcome = self.process_delivery(
                    delivery.delivery_id,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                    now=current_time,
                )
                outcomes.append(outcome)
            except DeliveryStateError:
                # Lost claim race to another concurrent worker; safe to skip
                continue
        return outcomes
