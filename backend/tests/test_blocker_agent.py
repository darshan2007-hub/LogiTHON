"""Tests for Stage 8 BlockerAgent event delivery consumption, retries, and lease recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.blocker_agent import BlockerAgent
from app.blocker_service import BlockerService
from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    DeliveryStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)


def _seed_plan(loader: LogisticsDataLoader) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id="SHP001",
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Sea LCL",
                package_count=100,
                total_weight_kg=5000.0,
            ),
        )
    )


def test_blocker_agent_consumes_only_assigned_deliveries_and_handles_retries_and_leases(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'agent.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader)
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)
    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
        event_service=event_svc,
    )

    # Trigger DOCUMENT_VALIDATION_FAILED via Stage 7 DocumentService
    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-AGT-1\nExporter Name: Chennai Tech\n"
            b"Consignee Name: Singapore Co\nCargo Description: Electronic components\n"
            b"Gross Weight: 3000 kg\nTotal Value: 12000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )

    agent = BlockerAgent(
        data_loader=loader,
        delivery_service=delivery_svc,
        event_service=event_svc,
    )
    outcomes = agent.process_pending_deliveries()
    assert len(outcomes) >= 1
    assert all(
        o.delivery.recipient_agent == AgentName.BLOCKER_AGENT
        and o.delivery.delivery_status == DeliveryStatus.PROCESSED
        for o in outcomes
    )

    # Blocker was detected and persisted from Document Agent events
    blockers = loader.list_blockers(shipment_id="SHP001")
    assert len(blockers) == 1

    # Other agents' deliveries must remain untouched (PENDING)
    other_pending = delivery_svc.list_pending_deliveries(AgentName.COORDINATOR_AGENT)
    assert len(other_pending) >= 1

    # Test transient failure -> retry_scheduled -> recovery / retry -> processed
    evt2 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.SHIPMENT_STATUS_CHANGED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="coord-status-retry-test",
            payload=AgentEventPayload(summary="Status updated", data_source="system"),
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    dlv2 = loader.list_deliveries_for_event(evt2.event_id)[0]

    # Simulate transient DB error on first processing attempt
    flaky_blocker_svc = BlockerService(data_loader=loader, event_service=event_svc)
    orig_analyze = flaky_blocker_svc.analyze_shipment

    def _boom(*_args, **_kwargs):
        raise DataLoaderError("Transient lock contention")

    flaky_blocker_svc.analyze_shipment = _boom  # type: ignore[method-assign]
    flaky_agent = BlockerAgent(
        data_loader=loader,
        blocker_service=flaky_blocker_svc,
        delivery_service=delivery_svc,
        event_service=event_svc,
    )
    t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    fail_outcome = flaky_agent.process_delivery(dlv2.delivery_id, now=t0)
    assert fail_outcome.delivery.delivery_status == DeliveryStatus.RETRY_SCHEDULED
    assert fail_outcome.error is not None

    # Wait past backoff, restore healthy analyzer, and retry cleanly
    flaky_blocker_svc.analyze_shipment = orig_analyze  # type: ignore[method-assign]
    retry_outcome = flaky_agent.process_delivery(
        dlv2.delivery_id, now=t0 + timedelta(minutes=2)
    )
    assert retry_outcome.delivery.delivery_status == DeliveryStatus.PROCESSED

    # Test lease expiration crash recovery
    evt3 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="plan-lease-crash-test",
            payload=AgentEventPayload(summary="Plan regenerated", data_source="demo"),
        ),
        authenticated_source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
    )
    dlv3 = loader.list_deliveries_for_event(evt3.event_id)[0]
    delivery_svc.claim_delivery(
        dlv3.delivery_id,
        acting_agent=AgentName.BLOCKER_AGENT,
        worker_id="crashed-worker",
        lease_seconds=10,
        now=t0,
    )
    recovered = agent.recover_expired_leases(now=t0 + timedelta(seconds=30))
    assert recovered.recovered_count == 1
    post_recovery = agent.process_delivery(dlv3.delivery_id, now=t0 + timedelta(seconds=35))
    assert post_recovery.delivery.delivery_status == DeliveryStatus.PROCESSED
    # Repeated/recovered analysis does not create duplicate blockers
    assert len(loader.list_blockers(shipment_id="SHP001")) == 1

    # Non-retryable failure (missing shipment) transitions delivery to terminal FAILED, never PROCESSED
    evt_bad = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP-MISSING-999",
            event_type=AgentEventType.DOCUMENT_VALIDATION_FAILED,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="bad-shipment-terminal-fail",
            payload=AgentEventPayload(summary="Orphan event", data_source="system"),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
        validate_shipment=False,
    )
    dlv_bad = loader.list_deliveries_for_event(evt_bad.event_id)[0]
    bad_outcome = agent.process_delivery(dlv_bad.delivery_id, now=t0 + timedelta(seconds=40))
    assert bad_outcome.delivery.delivery_status == DeliveryStatus.FAILED
    assert bad_outcome.error is not None
