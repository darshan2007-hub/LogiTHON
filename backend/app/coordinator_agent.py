"""Coordinator Agent consuming COORDINATOR_AGENT deliveries and running bounded agent cascades."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

from app.blocker_agent import BlockerAgent
from app.coordinator_service import CoordinationValidationError, CoordinatorService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.document_agent import DocumentAgent, DocumentQuarantinedError
from app.event_delivery_service import DeliveryStateError, EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEvent,
    AgentEventType,
    AgentName,
    CoordinatorCycleResponse,
    CoordinatorDeliveryOutcomeItem,
    DeliveryStatus,
    DocumentMetadata,
    DocumentStatus,
    LeaseRecoveryResponse,
    ShipmentCoordinationDecision,
)
from app.update_agent import UpdateAgent
from app.workflow_outbox import OutboxDispatchSummary, WorkflowOutboxService


class CoordinationAuthorizationError(PermissionError):
    """Raised when global orchestration or lease recovery is attempted without Coordinator auth."""


class CoordinatorAgent:
    """Orchestrates existing agents strictly over Stage 6.1 deliveries and validated interfaces."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        delivery_service: Optional[EventDeliveryService] = None,
        event_service: Optional[EventService] = None,
        coordinator_service: Optional[CoordinatorService] = None,
        document_agent: Optional[DocumentAgent] = None,
        blocker_agent: Optional[BlockerAgent] = None,
        update_agent: Optional[UpdateAgent] = None,
        outbox_service: Optional[WorkflowOutboxService] = None,
        max_cascade_rounds: Optional[int] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.delivery_service = delivery_service or EventDeliveryService(
            data_loader=self.data_loader
        )
        self.event_service = event_service or EventService(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
        )
        self.coordinator_service = coordinator_service or CoordinatorService(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
        )
        self.document_agent = document_agent or DocumentAgent(
            data_loader=self.data_loader,
            event_service=self.event_service,
        )
        self.blocker_agent = blocker_agent or BlockerAgent(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
            event_service=self.event_service,
        )
        self.update_agent = update_agent or UpdateAgent(
            data_loader=self.data_loader,
            delivery_service=self.delivery_service,
            event_service=self.event_service,
        )
        self.outbox_service = outbox_service or WorkflowOutboxService(
            data_loader=self.data_loader,
            event_service=self.event_service,
        )
        if max_cascade_rounds is None:
            env_rounds = int(os.getenv("COORDINATOR_MAX_CASCADE_ROUNDS", "3"))
            self.default_max_cascade_rounds = max(1, min(10, env_rounds))
        else:
            self.default_max_cascade_rounds = max(1, min(10, int(max_cascade_rounds)))

    def recover_expired_leases(
        self,
        *,
        acting_agent: Optional[AgentName] = None,
        now: Optional[datetime] = None,
    ) -> LeaseRecoveryResponse:
        """Execute authorized global expired-lease recovery without claiming agent deliveries."""
        if acting_agent != AgentName.COORDINATOR_AGENT:
            raise CoordinationAuthorizationError(
                "Global expired-lease recovery requires authenticated internal 'coordinator_agent' identity."
            )
        return self.delivery_service.recover_expired_leases(now=now)

    def _validate_document_ownership_and_status(
        self,
        document_id: str,
        *,
        expected_shipment_id: Optional[str],
        require_uploaded: bool,
    ) -> Optional[DocumentMetadata]:
        """Verify document exists, belongs to expected shipment, and holds UPLOADED status."""
        doc = self.data_loader.get_document(document_id)
        if expected_shipment_id is not None and doc.shipment_id != expected_shipment_id:
            raise CoordinationValidationError(
                f"Document '{document_id}' belongs to shipment '{doc.shipment_id}', "
                f"not target shipment '{expected_shipment_id}'."
            )
        if self.data_loader.get_plan(doc.shipment_id) is None:
            raise RecordNotFoundError(
                f"Parent shipment '{doc.shipment_id}' for document '{document_id}' not found."
            )
        if require_uploaded and doc.processing_status != DocumentStatus.UPLOADED:
            return None
        return doc

    def process_delivery(
        self,
        delivery_id: str,
        *,
        expected_shipment_id: Optional[str] = None,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> CoordinatorDeliveryOutcomeItem:
        """Claim, evaluate, and acknowledge one EventDelivery assigned strictly to COORDINATOR_AGENT."""
        current_time = now or datetime.now(timezone.utc)
        pre = self.delivery_service.get_delivery(delivery_id)
        if expected_shipment_id is not None and pre.shipment_id != expected_shipment_id:
            raise CoordinationValidationError(
                f"Delivery '{delivery_id}' belongs to shipment '{pre.shipment_id}', "
                f"cannot be processed in shipment '{expected_shipment_id}' scope."
            )

        claimed = self.delivery_service.claim_delivery(
            delivery_id,
            acting_agent=AgentName.COORDINATOR_AGENT,
            worker_id=worker_id or "coordinator-agent-worker",
            lease_seconds=lease_seconds,
            now=current_time,
        )

        try:
            event = self.event_service.get_event(claimed.event_id)
            if event.shipment_id != claimed.shipment_id:
                raise CoordinationValidationError(
                    f"Event '{event.event_id}' shipment '{event.shipment_id}' does not match "
                    f"delivery shipment '{claimed.shipment_id}'."
                )

            # Prevent circular self-triggering on events published by COORDINATOR_AGENT
            if event.source_agent == AgentName.COORDINATOR_AGENT:
                processed = self.delivery_service.mark_delivery_processed(
                    claimed.delivery_id,
                    acting_agent=AgentName.COORDINATOR_AGENT,
                    now=current_time,
                )
                return CoordinatorDeliveryOutcomeItem(
                    delivery_id=processed.delivery_id,
                    event_id=processed.event_id,
                    shipment_id=processed.shipment_id,
                    delivery_status=processed.delivery_status,
                    skipped_self_loop=True,
                    decision=ShipmentCoordinationDecision(
                        event_id=event.event_id,
                        shipment_id=event.shipment_id,
                        event_type=event.event_type.value,
                        responsible_agent=AgentName.COORDINATOR_AGENT,
                        action_taken="skip_circular_coordinator_event",
                        priority="info",
                        reason="Coordinator ignores events it published to prevent self-loops.",
                        evidence=[f"event:{event.event_id}(source=coordinator_agent)"],
                        skipped_reason="Circular self-triggered event ignored",
                    ),
                )

            # Validate document ownership before downstream processing when event names a document
            if event.event_type == AgentEventType.DOCUMENT_UPLOADED:
                doc_id = event.payload.related_record_id or event.payload.details.get("document_id")
                if isinstance(doc_id, str) and doc_id:
                    self._validate_document_ownership_and_status(
                        doc_id,
                        expected_shipment_id=claimed.shipment_id,
                        require_uploaded=False,
                    )

            _state, evaluation, applied_new = self.coordinator_service.record_event_coordination(
                event,
                consumer_idempotency_key=claimed.consumer_idempotency_key,
                target_shipment_id=claimed.shipment_id,
                allow_missing_plan=(event.event_type == AgentEventType.SHIPMENT_CREATED),
                now=current_time,
            )

            processed = self.delivery_service.mark_delivery_processed(
                claimed.delivery_id,
                acting_agent=AgentName.COORDINATOR_AGENT,
                now=current_time,
            )
            primary_decision = evaluation.decisions[0] if evaluation.decisions else None
            return CoordinatorDeliveryOutcomeItem(
                delivery_id=processed.delivery_id,
                event_id=processed.event_id,
                shipment_id=processed.shipment_id,
                delivery_status=processed.delivery_status,
                duplicate_ignored=(not applied_new),
                decision=primary_decision,
            )

        except (RecordNotFoundError, CoordinationValidationError, ValueError) as exc:
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.COORDINATOR_AGENT,
                error_detail=str(exc),
                retryable=False,
                now=current_time,
            )
            return CoordinatorDeliveryOutcomeItem(
                delivery_id=failed.delivery_id,
                event_id=failed.event_id,
                shipment_id=failed.shipment_id,
                delivery_status=failed.delivery_status,
                error=failed.error_detail or str(exc),
            )

        except Exception as exc:
            failed = self.delivery_service.mark_delivery_failed(
                claimed.delivery_id,
                acting_agent=AgentName.COORDINATOR_AGENT,
                error_detail=str(exc),
                retryable=True,
                now=current_time,
            )
            return CoordinatorDeliveryOutcomeItem(
                delivery_id=failed.delivery_id,
                event_id=failed.event_id,
                shipment_id=failed.shipment_id,
                delivery_status=failed.delivery_status,
                error=failed.error_detail or str(exc),
            )

    def process_pending_deliveries(
        self,
        *,
        shipment_id: Optional[str] = None,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
        max_items: int = 50,
    ) -> List[CoordinatorDeliveryOutcomeItem]:
        """Claim and process pending COORDINATOR_AGENT deliveries, optionally scoped to shipment_id."""
        current_time = now or datetime.now(timezone.utc)
        pending = self.delivery_service.list_pending_deliveries(
            AgentName.COORDINATOR_AGENT,
            shipment_id=shipment_id,
            now=current_time,
        )
        outcomes: List[CoordinatorDeliveryOutcomeItem] = []
        for delivery in pending[:max_items]:
            if shipment_id is not None and delivery.shipment_id != shipment_id:
                continue
            try:
                outcomes.append(
                    self.process_delivery(
                        delivery.delivery_id,
                        expected_shipment_id=shipment_id,
                        worker_id=worker_id,
                        lease_seconds=lease_seconds,
                        now=current_time,
                    )
                )
            except DeliveryStateError:
                # Lost atomic claim race to a concurrent worker; safe to skip
                continue
        return outcomes

    def _run_document_step(
        self,
        *,
        shipment_id: Optional[str],
        max_items: int,
        failed_doc_ids: Set[str],
    ) -> int:
        """Safely invoke DocumentAgent on validated, shipment-scoped UPLOADED documents."""
        candidates = self.data_loader.list_documents_by_status(
            DocumentStatus.UPLOADED, shipment_id=shipment_id
        )
        processed_count = 0
        for candidate in candidates:
            if processed_count >= max_items:
                break
            if candidate.document_id in failed_doc_ids:
                continue
            try:
                validated_doc = self._validate_document_ownership_and_status(
                    candidate.document_id,
                    expected_shipment_id=shipment_id,
                    require_uploaded=True,
                )
                if validated_doc is None:
                    continue
                self.document_agent.process_document(
                    validated_doc.document_id, force_reprocess=False
                )
                processed_count += 1
            except (DocumentQuarantinedError, CoordinationValidationError, RecordNotFoundError):
                failed_doc_ids.add(candidate.document_id)
            except Exception:
                failed_doc_ids.add(candidate.document_id)
        return processed_count

    def _snapshot_remaining_work(
        self,
        *,
        shipment_id: Optional[str],
        cascade: bool,
        now: datetime,
        failed_doc_ids: Set[str],
    ) -> tuple[Dict[str, int], int]:
        remaining_dlvs: Dict[str, int] = {
            AgentName.COORDINATOR_AGENT.value: len(
                self.delivery_service.list_pending_deliveries(
                    AgentName.COORDINATOR_AGENT, shipment_id=shipment_id, now=now
                )
            )
        }
        if cascade:
            remaining_dlvs[AgentName.BLOCKER_AGENT.value] = len(
                self.delivery_service.list_pending_deliveries(
                    AgentName.BLOCKER_AGENT, shipment_id=shipment_id, now=now
                )
            )
            remaining_dlvs[AgentName.UPDATE_AGENT.value] = len(
                self.delivery_service.list_pending_deliveries(
                    AgentName.UPDATE_AGENT, shipment_id=shipment_id, now=now
                )
            )
            uploaded_remaining = [
                d
                for d in self.data_loader.list_documents_by_status(
                    DocumentStatus.UPLOADED, shipment_id=shipment_id
                )
                if d.document_id not in failed_doc_ids
            ]
            remaining_docs = len(uploaded_remaining)
        else:
            remaining_docs = 0

        return remaining_dlvs, remaining_docs

    def run_coordination_cycle(
        self,
        *,
        shipment_id: Optional[str] = None,
        authorized_internal: bool = False,
        acting_agent: Optional[AgentName] = None,
        recover_leases: bool = False,
        cascade: bool = True,
        max_cascade_rounds: Optional[int] = None,
        max_items_per_step: int = 50,
        worker_id: Optional[str] = None,
        lease_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> CoordinatorCycleResponse:
        """Execute bounded 4-step coordination cascade without claiming non-Coordinator deliveries."""
        current_time = now or datetime.now(timezone.utc)
        rounds_limit = (
            max(1, min(10, int(max_cascade_rounds)))
            if max_cascade_rounds is not None
            else self.default_max_cascade_rounds
        )

        # Enforce strict authorization boundary on global lease recovery
        recovered: Optional[LeaseRecoveryResponse] = None
        if recover_leases:
            if not authorized_internal or acting_agent != AgentName.COORDINATOR_AGENT:
                raise CoordinationAuthorizationError(
                    "Global expired-lease recovery cannot be triggered from a normal user coordination request."
                )
            recovered = self.recover_expired_leases(
                acting_agent=AgentName.COORDINATOR_AGENT,
                now=current_time,
            )

        if shipment_id is not None and self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )

        outbox_summary: OutboxDispatchSummary = self.outbox_service.retry_pending_outbox(
            shipment_id=shipment_id,
            max_items=max_items_per_step,
        )

        effective_worker = worker_id or (
            f"coordinator-user-sync:{shipment_id}"
            if shipment_id is not None and not authorized_internal
            else "coordinator-agent-worker"
        )

        rounds_executed = 0
        coord_processed = 0
        coord_skipped = 0
        coord_failed = 0
        docs_processed = 0
        blocker_processed = 0
        update_processed = 0
        decisions: List[ShipmentCoordinationDecision] = []
        outcomes: List[CoordinatorDeliveryOutcomeItem] = []
        failed_doc_ids: Set[str] = set()

        for round_idx in range(1, rounds_limit + 1):
            rounds_executed = round_idx
            round_work = 0

            # Step 1: Document Agent (direct validated interface on UPLOADED shipment documents)
            if cascade:
                doc_count = self._run_document_step(
                    shipment_id=shipment_id,
                    max_items=max_items_per_step,
                    failed_doc_ids=failed_doc_ids,
                )
                docs_processed += doc_count
                round_work += doc_count

            # Step 2: Blocker Agent (claims only BLOCKER_AGENT deliveries, shipment-scoped if given)
            if cascade:
                blk_outcomes = self.blocker_agent.process_pending_deliveries(
                    shipment_id=shipment_id,
                    worker_id=f"{effective_worker}:blocker",
                    lease_seconds=lease_seconds,
                    now=current_time,
                    max_items=max_items_per_step,
                )
                blocker_processed += len(blk_outcomes)
                round_work += len(blk_outcomes)

            # Step 3: Coordinator Agent reevaluation (claims only COORDINATOR_AGENT deliveries)
            coord_outcomes = self.process_pending_deliveries(
                shipment_id=shipment_id,
                worker_id=effective_worker,
                lease_seconds=lease_seconds,
                now=current_time,
                max_items=max_items_per_step,
            )
            round_work += len(coord_outcomes)
            outcomes.extend(coord_outcomes)
            for item in coord_outcomes:
                if item.decision is not None:
                    decisions.append(item.decision)
                if item.error is not None or item.delivery_status in {
                    DeliveryStatus.RETRY_SCHEDULED,
                    DeliveryStatus.FAILED,
                }:
                    coord_failed += 1
                elif item.skipped_self_loop or item.skipped_irrelevant or item.duplicate_ignored:
                    coord_skipped += 1
                else:
                    coord_processed += 1

            # Step 4: Update Agent (claims only UPDATE_AGENT deliveries, shipment-scoped if given)
            if cascade:
                upd_outcomes = self.update_agent.process_pending_deliveries(
                    shipment_id=shipment_id,
                    worker_id=f"{effective_worker}:update",
                    lease_seconds=lease_seconds,
                    now=current_time,
                    max_items=max_items_per_step,
                )
                update_processed += len(upd_outcomes)
                round_work += len(upd_outcomes)

            remaining_dlvs, remaining_docs = self._snapshot_remaining_work(
                shipment_id=shipment_id,
                cascade=cascade,
                now=current_time,
                failed_doc_ids=failed_doc_ids,
            )
            remaining_total = sum(remaining_dlvs.values()) + remaining_docs
            if round_work == 0 or remaining_total == 0:
                break

        remaining_dlvs, remaining_docs = self._snapshot_remaining_work(
            shipment_id=shipment_id,
            cascade=cascade,
            now=current_time,
            failed_doc_ids=failed_doc_ids,
        )
        retryable_outbox = self.outbox_service.count_retryable_outbox(shipment_id=shipment_id)
        more_work = (sum(remaining_dlvs.values()) + remaining_docs + retryable_outbox) > 0

        if shipment_id is not None and self.data_loader.get_plan(shipment_id) is not None:
            refreshed_state, eval_snap = self.coordinator_service.refresh_coordination_state(
                shipment_id, now=current_time
            )
            if not decisions and eval_snap.decisions:
                decisions.extend(eval_snap.decisions[:5])
            _ = refreshed_state

        return CoordinatorCycleResponse(
            shipment_id=shipment_id,
            recovered_leases=recovered,
            rounds_executed=rounds_executed,
            max_cascade_rounds=rounds_limit,
            coordinator_processed=coord_processed,
            coordinator_skipped=coord_skipped,
            coordinator_failed=coord_failed,
            documents_processed=docs_processed,
            blocker_deliveries_processed=blocker_processed,
            update_deliveries_processed=update_processed,
            outbox_retried=outbox_summary.retried_count,
            outbox_published_on_retry=outbox_summary.published_count,
            outbox_failed=outbox_summary.failed_count,
            remaining_pending_deliveries=remaining_dlvs,
            remaining_unprocessed_documents=remaining_docs,
            more_work_available=more_work,
            decisions=decisions,
            outcomes=outcomes,
        )
