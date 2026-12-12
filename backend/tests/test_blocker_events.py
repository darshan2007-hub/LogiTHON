"""Tests for Stage 8 blocker event publishing, privacy guarantees, and self-loop prevention."""

from __future__ import annotations

import json
from pathlib import Path

from app.blocker_agent import BlockerAgent
from app.blocker_service import BlockerService
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventType,
    AgentName,
    BlockerStatus,
    BlockerStatusUpdateRequest,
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


def test_blocker_events_sanitize_sensitive_data_and_avoid_self_loops(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{(tmp_path / 'ev.db').as_posix()}")
    _seed_plan(loader)
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)
    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
        event_service=event_svc,
    )

    doc_meta, _ = doc_svc.upload_document(
        shipment_id="SHP001",
        filename="secret_invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-PRIV-1\n"
            b"Exporter Name: Chennai Tech\nExporter Address: TOP SECRET ADDRESS 777\n"
            b"Consignee Name: Singapore Tech\nCargo Description: Electronic components\n"
            b"Gross Weight: 2000 kg\nTotal Value: 50000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    storage_key = loader.get_document_storage_key(doc_meta.document_id)

    blocker_svc = BlockerService(data_loader=loader, event_service=event_svc)
    analysis = blocker_svc.analyze_shipment("SHP001", actor_id="EXP001")
    assert len(analysis.blockers) == 1
    blocker_id = analysis.blockers[0].blocker_id

    # Transition blocker status -> BLOCKER_ACKNOWLEDGED and BLOCKER_RESOLVED
    blocker_svc.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.ACKNOWLEDGED, note="Owner notified"),
        actor_id="EXP001",
    )
    blocker_svc.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.RESOLVED, note="Fixed invoice"),
        actor_id="EXP001",
    )

    blocker_events = [
        e for e in loader.list_events(shipment_id="SHP001") if e.source_agent == AgentName.BLOCKER_AGENT
    ]
    types = {e.event_type for e in blocker_events}
    assert {
        AgentEventType.BLOCKER_DETECTED,
        AgentEventType.BLOCKER_ACKNOWLEDGED,
        AgentEventType.BLOCKER_RESOLVED,
    }.issubset(types)

    for evt in blocker_events:
        serialized = json.dumps(evt.model_dump(mode="json"))
        assert "TOP SECRET ADDRESS 777" not in serialized
        assert storage_key not in serialized
        assert str(tmp_path) not in serialized
        assert evt.payload.details["blocker_id"] == blocker_id
        assert evt.payload.details["shipment_id"] == "SHP001"
        assert evt.payload.details["source_id"] == doc_meta.document_id
        # Broadcast events exclude source_agent=BLOCKER_AGENT from self-delivery
        deliveries = loader.list_deliveries_for_event(evt.event_id)
        assert all(d.recipient_agent != AgentName.BLOCKER_AGENT for d in deliveries)

    # Even if an external event or targeted BLOCKER_* event arrives in BLOCKER_AGENT queue,
    # BlockerAgent skips re-analysis without triggering an infinite loop.
    self_loop_evt = event_svc.publish_event(
        event_svc.publish_event.__self__.__class__ and __import__("app.schemas").schemas.AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.BLOCKER_DETECTED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="loop-guard-test",
            payload={"summary": "Forwarded blocker event", "data_source": "system"},
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    self_dlv = loader.list_deliveries_for_event(self_loop_evt.event_id)[0]
    agent = BlockerAgent(data_loader=loader, blocker_service=blocker_svc)
    outcome = agent.process_delivery(self_dlv.delivery_id)
    assert outcome.skipped_self_loop is True
    assert outcome.analysis is None
    assert outcome.delivery.delivery_status == DeliveryStatus.PROCESSED
