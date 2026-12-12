"""Update Agent consuming Stage 6.1 event deliveries for AgentName.UPDATE_AGENT."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.event_delivery_service import DeliveryStateError, EventDeliveryService, sanitize_delivery_error
from app.event_service import EventService
from app.schemas import (
    AgentEvent,
    AgentName,
    EventDelivery,
    LeaseRecoveryResponse,
    UpdateProcessingResult,
)
from app.update_event_handler import UnsupportedUpdateEventError, UpdateEventHandler
from app.update_message_builder import UpdateMessageBuilder
from app.update_service import UpdateService
from app.update_templates import EVENT_TEMPLATE_SPECS


@dataclass
class UpdateDeliveryOutcome:
    """Result of claiming and processing one EventDelivery for AgentName.UPDATE_AGENT."""

    delivery: EventDelivery
    event: Optional[AgentEvent] = None
    result: Optional[UpdateProcessingResult] = None
    skipped_irrelevant: bool = False
    error: Optional[str] = None


class UpdateAgent:
    """Consumes AgentName.UPDATE_AGENT deliveries via Stage 6.1 locking, retries, and leases."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        delivery_service: Optional[EventDeliveryService] = None,
        event_service: Optional[EventService] = None,
        update_service: Optional[UpdateService] = None,
        message_builder: Optional[UpdateMessageBuilder] = None,
        event_handler: Optional[UpdateEventHandler] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.delivery_service = delivery_service or EventDeliveryService(
            data_loader=self.data_loader
        )
        self.event_service = event_service or EventService(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
        )
        self.update_service = update_service or UpdateService(data_loader=self.data_loader)
        self.message_builder = message_builder or UpdateMessageBuilder()
        self.event_handler = event_handler or UpdateEventHandler(
            data_loader=self.data_loader,
            message_builder=self.message_builder,
            update_service=self.update_service,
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
    ) -> UpdateDeliveryOutcome:
        """Claim, process, and acknowledge a single EventDelivery assigned to UPDATE_AGENT."""
        current_time = now or datetime.now(timezone.utc)
        claimed = self.delivery_service.claim_delivery(
            delivery_id,
            acting_agent=AgentName.UPDATE_AGENT,
            worker_id=worker_id or "update-agent-worker",
            lease_seconds=lease_seconds,
            now=current_time,
        )

        try:
            event = self.event_service.get_event(claimed.event_id)

            # Avoid self-looping or crashing on unrecognized/non-update event types
            if (
                event.source_agent == AgentName.UPDATE_AGENT
                or event.event_type not in EVENT_TEMPLATE_SPECS
            ):
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.UPDATE_AGENT,
                    now=current_time,
                )
                return UpdateDeliveryOutcome(
                    delivery=processed,
                    event=event,
                    skipped_irrelevant=True,
                )

            result = self.event_handler.handle_event(event, delivery=claimed)
            try:
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.UPDATE_AGENT,
                    now=current_time,
                )
            except DeliveryStateError as exc:
                latest = self.delivery_service.get_delivery(claimed.delivery_id)
                return UpdateDeliveryOutcome(
                    delivery=latest,
                    event=event,
                    result=result,
                    error=sanitize_delivery_error(str(exc)),
                )
            return UpdateDeliveryOutcome(
                delivery=processed,
                event=event,
                result=result,
            )

        except (RecordNotFoundError, UnsupportedUpdateEventError, ValueError) as exc:
            safe_err = sanitize_delivery_error(str(exc))
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.UPDATE_AGENT,
                error_detail=safe_err,
                retryable=False,
                now=current_time,
            )
            return UpdateDeliveryOutcome(delivery=failed, error=failed.error_detail or safe_err)

        except Exception as exc:
            safe_err = sanitize_delivery_error(str(exc))
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.UPDATE_AGENT,
                error_detail=safe_err,
                retryable=True,
                now=current_time,
            )
            return UpdateDeliveryOutcome(delivery=failed, error=failed.error_detail or safe_err)

    def process_pending_deliveries(
        self,
        *,
        shipment_id: Optional[str] = None,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
        max_items: int = 50,
    ) -> List[UpdateDeliveryOutcome]:
        """Claim and process all claimable deliveries assigned strictly to AgentName.UPDATE_AGENT."""
        current_time = now or datetime.now(timezone.utc)
        pending = self.delivery_service.list_pending_deliveries(
            AgentName.UPDATE_AGENT, shipment_id=shipment_id, now=current_time
        )
        outcomes: List[UpdateDeliveryOutcome] = []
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
                # Lost atomic claim race to another worker; skip safely
                continue
        return outcomes
