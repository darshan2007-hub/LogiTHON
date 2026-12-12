"""Shared event service enabling validated, idempotent inter-agent communication."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from app.data_loader import (
    ConcurrentUpdateError,
    IdempotencyConflictError,
    LogisticsDataLoader,
    RecordNotFoundError,
)
from app.event_delivery_service import EventDeliveryService, sanitize_delivery_error
from app.schemas import (
    AgentEvent,
    AgentEventCreateRequest,
    AgentEventType,
    AgentName,
    EventDeliveryStatus,
)


class DuplicateEventError(Exception):
    """Raised when an idempotency_key is reused with conflicting event contents."""


class InvalidEventStateError(Exception):
    """Raised when an invalid delivery_status transition is requested on an AgentEvent."""


class UnauthorizedAgentActionError(PermissionError):
    """Raised when an authenticated agent attempts to impersonate another source_agent."""


class EventService:
    """Manages publishing and querying immutable AgentEvent records with atomic deliveries."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        delivery_service: Optional[EventDeliveryService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.delivery_service = delivery_service or EventDeliveryService(data_loader=self.data_loader)

    def _require_shipment_exists(self, shipment_id: str) -> None:
        if self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate or register the shipment first."
            )

    def publish_event_with_status(
        self,
        request: AgentEventCreateRequest,
        *,
        authenticated_source_agent: Optional[AgentName] = None,
        validate_shipment: bool = True,
    ) -> Tuple[AgentEvent, bool]:
        """Atomically publish an AgentEvent and its per-recipient deliveries.

        When `authenticated_source_agent` is provided, `request.source_agent` must match it;
        impersonation attempts raise UnauthorizedAgentActionError.
        """
        if authenticated_source_agent is not None and authenticated_source_agent != request.source_agent:
            raise UnauthorizedAgentActionError(
                f"Authenticated agent '{authenticated_source_agent.value}' cannot publish events "
                f"as '{request.source_agent.value}'."
            )
        effective_source = authenticated_source_agent or request.source_agent

        if validate_shipment and request.event_type != AgentEventType.SHIPMENT_CREATED:
            self._require_shipment_exists(request.shipment_id)

        now = datetime.now(timezone.utc)
        event_timestamp = request.timestamp or now
        correlation_id = request.correlation_id or f"COR-{uuid.uuid4().hex[:12].upper()}"

        event = AgentEvent(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=request.shipment_id,
            event_type=request.event_type,
            source_agent=effective_source,
            target_agent=request.target_agent,
            payload=request.payload,
            timestamp=event_timestamp,
            correlation_id=correlation_id,
            idempotency_key=request.idempotency_key,
            delivery_status=EventDeliveryStatus.PENDING,
            schema_version=request.schema_version,
            updated_at=now,
        )
        deliveries = self.delivery_service.build_deliveries_for_event(
            event,
            broadcast_recipients=request.broadcast_recipients,
        )

        def _is_same_event(existing: AgentEvent) -> bool:
            return (
                existing.shipment_id == request.shipment_id
                and existing.event_type == request.event_type
                and existing.source_agent == effective_source
                and existing.target_agent == request.target_agent
                and existing.payload == request.payload
                and existing.schema_version == request.schema_version
            )

        try:
            return self.data_loader.save_event_with_deliveries(event, deliveries, _is_same_event)
        except IdempotencyConflictError as exc:
            raise DuplicateEventError(str(exc)) from exc

    def publish_event(
        self,
        request: AgentEventCreateRequest,
        *,
        authenticated_source_agent: Optional[AgentName] = None,
        validate_shipment: bool = True,
    ) -> AgentEvent:
        """Publish a validated AgentEvent, returning the persisted or idempotently matched event."""
        event, _ = self.publish_event_with_status(
            request,
            authenticated_source_agent=authenticated_source_agent,
            validate_shipment=validate_shipment,
        )
        return event

    def get_event(self, event_id: str) -> AgentEvent:
        """Retrieve a single persisted event by event_id."""
        return self.data_loader.get_event(event_id)

    def list_events(
        self,
        *,
        shipment_id: Optional[str] = None,
        event_type: Optional[AgentEventType] = None,
        delivery_status: Optional[EventDeliveryStatus] = None,
        validate_shipment: bool = False,
    ) -> List[AgentEvent]:
        """List stored events chronologically, optionally filtered by shipment, type, or status."""
        if validate_shipment and shipment_id is not None:
            self._require_shipment_exists(shipment_id)
        return self.data_loader.list_events(
            shipment_id=shipment_id,
            event_type=event_type,
            delivery_status=delivery_status,
        )

    def list_events_for_agent(
        self,
        agent_name: AgentName,
        *,
        include_broadcast: bool = True,
        shipment_id: Optional[str] = None,
        delivery_status: Optional[EventDeliveryStatus] = None,
    ) -> List[AgentEvent]:
        """List events directed to agent_name and (optionally) broadcast events."""
        return self.data_loader.list_events_for_agent(
            agent_name=agent_name,
            include_broadcast=include_broadcast,
            shipment_id=shipment_id,
            delivery_status=delivery_status,
        )

    def mark_event_delivered(self, event_id: str) -> AgentEvent:
        """Mark a pending event as delivered (legacy global status; prefer EventDeliveryService)."""
        now = datetime.now(timezone.utc)
        try:
            return self.data_loader.update_event_atomic(
                event_id=event_id,
                expected_statuses=[EventDeliveryStatus.PENDING],
                mutator=lambda e: e.model_copy(
                    update={"delivery_status": EventDeliveryStatus.DELIVERED, "updated_at": now}
                ),
            )
        except ConcurrentUpdateError as exc:
            raise InvalidEventStateError(str(exc)) from exc

    def mark_event_processed(self, event_id: str) -> AgentEvent:
        """Mark a pending or delivered event as processed (legacy global status)."""
        now = datetime.now(timezone.utc)
        try:
            return self.data_loader.update_event_atomic(
                event_id=event_id,
                expected_statuses=[EventDeliveryStatus.PENDING, EventDeliveryStatus.DELIVERED],
                mutator=lambda e: e.model_copy(
                    update={
                        "delivery_status": EventDeliveryStatus.PROCESSED,
                        "processed_at": now,
                        "updated_at": now,
                    }
                ),
            )
        except ConcurrentUpdateError as exc:
            raise InvalidEventStateError(str(exc)) from exc

    def mark_event_failed(self, event_id: str, error_detail: str) -> AgentEvent:
        """Mark a pending or delivered event as failed with sanitized error details."""
        now = datetime.now(timezone.utc)
        safe_error = sanitize_delivery_error(error_detail)
        try:
            return self.data_loader.update_event_atomic(
                event_id=event_id,
                expected_statuses=[EventDeliveryStatus.PENDING, EventDeliveryStatus.DELIVERED],
                mutator=lambda e: e.model_copy(
                    update={
                        "delivery_status": EventDeliveryStatus.FAILED,
                        "error_detail": safe_error,
                        "updated_at": now,
                    }
                ),
            )
        except ConcurrentUpdateError as exc:
            raise InvalidEventStateError(str(exc)) from exc
