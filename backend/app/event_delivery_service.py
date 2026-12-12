"""Per-recipient event delivery, atomic claiming, lease recovery, and retry scheduling.

Delivery Guarantee:
    This service provides AT-LEAST-ONCE delivery semantics. A worker that crashes
    after performing side effects but before marking its delivery as PROCESSED will
    have its lease recovered and the delivery re-queued for another attempt.
    Consumers should key side effects on `delivery.consumer_idempotency_key`
    (`{event_id}:{recipient_agent}`).
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import (
    ConcurrentUpdateError,
    DeliveryAuthorizationError,
    LogisticsDataLoader,
)
from app.schemas import (
    AgentEvent,
    AgentName,
    DeliveryStatus,
    EventDelivery,
    LeaseRecoveryResponse,
)

_SENSITIVE_PATTERN = re.compile(
    r"(?i)(bearer\s+[a-z0-9._-]+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+)"
)


class EventDeliveryConfig(BaseModel):
    """Configurable retry, backoff, and lease parameters for EventDeliveryService."""

    model_config = ConfigDict(extra="forbid")

    default_max_attempts: int = Field(default=3, ge=1, le=20)
    base_retry_delay_seconds: int = Field(default=5, ge=0, le=3600)
    max_retry_delay_seconds: int = Field(default=300, ge=1, le=86400)
    default_lease_seconds: int = Field(default=60, ge=1, le=3600)


class DeliveryStateError(Exception):
    """Raised when a delivery cannot be claimed or transitioned in its current state."""


def sanitize_delivery_error(raw_error: str) -> str:
    cleaned = _SENSITIVE_PATTERN.sub("[REDACTED]", raw_error.strip())
    return (cleaned or "Delivery processing failed.")[:500]


DELIVERABLE_AGENTS: Tuple[AgentName, ...] = (
    AgentName.LOGISTICS_PLANNING_AGENT,
    AgentName.DOCUMENT_AGENT,
    AgentName.BLOCKER_AGENT,
    AgentName.UPDATE_AGENT,
    AgentName.COORDINATOR_AGENT,
)


def resolve_broadcast_recipients(
    *,
    source_agent: AgentName,
    target_agent: Optional[AgentName],
    broadcast_recipients: Optional[Sequence[AgentName]] = None,
) -> List[AgentName]:
    """Determine delivery recipients for targeted vs broadcast events.

    Targeted events (`target_agent` set) produce one recipient.
    Broadcast events (`target_agent` is None) target all AI worker agents except `source_agent`
    by default, or the explicit deduplicated `broadcast_recipients` list when provided.
    """
    if target_agent is not None:
        return [target_agent]

    if broadcast_recipients is not None:
        deduped: List[AgentName] = []
        for agent in broadcast_recipients:
            if agent not in deduped:
                deduped.append(agent)
        return deduped

    return [agent for agent in DELIVERABLE_AGENTS if agent != source_agent]


class EventDeliveryService:
    """Manages independent per-recipient delivery records, leases, and retries."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        config: Optional[EventDeliveryConfig] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        if config is not None:
            self.config = config
        else:
            self.config = EventDeliveryConfig(
                default_max_attempts=int(os.getenv("EVENT_MAX_ATTEMPTS", "3")),
                base_retry_delay_seconds=int(os.getenv("EVENT_RETRY_BASE_SECONDS", "5")),
                max_retry_delay_seconds=int(os.getenv("EVENT_RETRY_MAX_SECONDS", "300")),
                default_lease_seconds=int(os.getenv("EVENT_LEASE_SECONDS", "60")),
            )

    def build_deliveries_for_event(
        self,
        event: AgentEvent,
        *,
        broadcast_recipients: Optional[Sequence[AgentName]] = None,
        max_attempts: Optional[int] = None,
    ) -> List[EventDelivery]:
        """Construct initial PENDING EventDelivery records for all resolved recipients."""
        recipients = resolve_broadcast_recipients(
            source_agent=event.source_agent,
            target_agent=event.target_agent,
            broadcast_recipients=broadcast_recipients,
        )
        attempts_limit = max_attempts or self.config.default_max_attempts
        now = datetime.now(timezone.utc)
        deliveries: List[EventDelivery] = []
        for recipient in recipients:
            deliveries.append(
                EventDelivery(
                    delivery_id=f"DLV-{uuid.uuid4().hex[:12].upper()}",
                    event_id=event.event_id,
                    shipment_id=event.shipment_id,
                    recipient_agent=recipient,
                    consumer_idempotency_key=f"{event.event_id}:{recipient.value}",
                    delivery_status=DeliveryStatus.PENDING,
                    attempt_count=0,
                    max_attempts=attempts_limit,
                    created_at=now,
                    updated_at=now,
                )
            )
        return deliveries

    def create_deliveries(
        self,
        event: AgentEvent,
        *,
        broadcast_recipients: Optional[Sequence[AgentName]] = None,
        max_attempts: Optional[int] = None,
    ) -> List[EventDelivery]:
        """Persist independent delivery records for an existing AgentEvent idempotently."""
        deliveries = self.build_deliveries_for_event(
            event,
            broadcast_recipients=broadcast_recipients,
            max_attempts=max_attempts,
        )
        return self.data_loader.save_deliveries(deliveries)

    def get_delivery(self, delivery_id: str) -> EventDelivery:
        """Retrieve a single delivery by delivery_id."""
        return self.data_loader.get_delivery(delivery_id)

    def list_deliveries_for_event(self, event_id: str) -> List[EventDelivery]:
        """List all per-recipient deliveries associated with an event."""
        self.data_loader.get_event(event_id)
        return self.data_loader.list_deliveries_for_event(event_id)

    def list_pending_deliveries(
        self,
        agent_name: AgentName,
        *,
        shipment_id: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> List[EventDelivery]:
        """List deliveries currently claimable by agent_name (pending or due retries)."""
        return self.data_loader.list_deliveries_for_agent(
            agent_name=agent_name,
            shipment_id=shipment_id,
            pending_only=True,
            now=now,
        )

    def list_deliveries_for_agent(
        self,
        agent_name: AgentName,
        *,
        shipment_id: Optional[str] = None,
        delivery_status: Optional[DeliveryStatus] = None,
        pending_only: bool = False,
        now: Optional[datetime] = None,
    ) -> List[EventDelivery]:
        """List deliveries assigned to agent_name with optional shipment/status/claimability filters."""
        return self.data_loader.list_deliveries_for_agent(
            agent_name=agent_name,
            shipment_id=shipment_id,
            delivery_status=delivery_status,
            pending_only=pending_only,
            now=now,
        )

    def claim_delivery(
        self,
        delivery_id: str,
        *,
        acting_agent: AgentName,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> EventDelivery:
        """Atomically claim a pending or due-retry delivery for acting_agent."""
        current_time = now or datetime.now(timezone.utc)
        lease_ttl = lease_seconds if lease_seconds is not None else self.config.default_lease_seconds
        try:
            return self.data_loader.claim_delivery_atomic(
                delivery_id=delivery_id,
                recipient_agent=acting_agent,
                worker_id=worker_id,
                lease_seconds=lease_ttl,
                now=current_time,
            )
        except ConcurrentUpdateError as exc:
            raise DeliveryStateError(str(exc)) from exc

    def mark_delivery_processed(
        self,
        delivery_id: str,
        *,
        acting_agent: AgentName,
        now: Optional[datetime] = None,
    ) -> EventDelivery:
        """Mark a currently PROCESSING delivery as PROCESSED."""
        current_time = now or datetime.now(timezone.utc)
        try:
            return self.data_loader.update_delivery_atomic(
                delivery_id=delivery_id,
                recipient_agent=acting_agent,
                expected_statuses=[DeliveryStatus.PROCESSING],
                mutator=lambda d: d.model_copy(
                    update={
                        "delivery_status": DeliveryStatus.PROCESSED,
                        "processed_at": current_time,
                        "lease_expires_at": None,
                        "next_retry_at": None,
                        "error_detail": None,
                        "updated_at": current_time,
                    }
                ),
            )
        except ConcurrentUpdateError as exc:
            raise DeliveryStateError(str(exc)) from exc

    def _compute_retry_delay_seconds(self, attempt_count: int) -> int:
        exponent = max(0, attempt_count - 1)
        delay = self.config.base_retry_delay_seconds * (2**exponent)
        return min(self.config.max_retry_delay_seconds, delay)

    def schedule_delivery_retry(
        self,
        delivery_id: str,
        *,
        acting_agent: Optional[AgentName],
        error_detail: str,
        retry_delay_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> EventDelivery:
        """Schedule a PROCESSING delivery for retry, or mark FAILED if max_attempts reached."""
        current_time = now or datetime.now(timezone.utc)
        safe_error = sanitize_delivery_error(error_detail)

        def _mutate(d: EventDelivery) -> EventDelivery:
            if d.attempt_count >= d.max_attempts:
                return d.model_copy(
                    update={
                        "delivery_status": DeliveryStatus.FAILED,
                        "lease_expires_at": None,
                        "next_retry_at": None,
                        "error_detail": f"Max attempts ({d.max_attempts}) exhausted: {safe_error}"[:500],
                        "updated_at": current_time,
                    }
                )
            delay_s = (
                retry_delay_seconds
                if retry_delay_seconds is not None
                else self._compute_retry_delay_seconds(d.attempt_count)
            )
            return d.model_copy(
                update={
                    "delivery_status": DeliveryStatus.RETRY_SCHEDULED,
                    "lease_expires_at": None,
                    "next_retry_at": current_time + timedelta(seconds=delay_s),
                    "error_detail": safe_error,
                    "updated_at": current_time,
                }
            )

        try:
            return self.data_loader.update_delivery_atomic(
                delivery_id=delivery_id,
                recipient_agent=acting_agent,
                expected_statuses=[DeliveryStatus.PROCESSING],
                mutator=_mutate,
            )
        except ConcurrentUpdateError as exc:
            raise DeliveryStateError(str(exc)) from exc

    def mark_delivery_failed(
        self,
        delivery_id: str,
        *,
        acting_agent: AgentName,
        error_detail: str,
        retryable: bool = True,
        retry_delay_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> EventDelivery:
        """Handle a processing failure: schedule retry if retryable & under max_attempts, else FAILED."""
        if retryable:
            return self.schedule_delivery_retry(
                delivery_id=delivery_id,
                acting_agent=acting_agent,
                error_detail=error_detail,
                retry_delay_seconds=retry_delay_seconds,
                now=now,
            )

        current_time = now or datetime.now(timezone.utc)
        safe_error = sanitize_delivery_error(error_detail)
        try:
            return self.data_loader.update_delivery_atomic(
                delivery_id=delivery_id,
                recipient_agent=acting_agent,
                expected_statuses=[DeliveryStatus.PROCESSING],
                mutator=lambda d: d.model_copy(
                    update={
                        "delivery_status": DeliveryStatus.FAILED,
                        "lease_expires_at": None,
                        "next_retry_at": None,
                        "error_detail": safe_error,
                        "updated_at": current_time,
                    }
                ),
            )
        except ConcurrentUpdateError as exc:
            raise DeliveryStateError(str(exc)) from exc

    def recover_expired_leases(self, *, now: Optional[datetime] = None) -> LeaseRecoveryResponse:
        """Recover crashed/timed-out PROCESSING deliveries whose lease_expires_at <= now."""
        current_time = now or datetime.now(timezone.utc)
        expired = self.data_loader.list_expired_processing_deliveries(current_time)
        recovered_ids: List[str] = []

        for delivery in expired:
            try:
                self.schedule_delivery_retry(
                    delivery_id=delivery.delivery_id,
                    acting_agent=None,
                    error_detail="Processing lease expired; recovered for retry.",
                    retry_delay_seconds=0,
                    now=current_time,
                )
                recovered_ids.append(delivery.delivery_id)
            except (ConcurrentUpdateError, DeliveryStateError, DeliveryAuthorizationError):
                # Another worker completed or recovered this delivery concurrently; safe to skip
                continue

        return LeaseRecoveryResponse(
            recovered_count=len(recovered_ids),
            recovered_delivery_ids=recovered_ids,
        )
