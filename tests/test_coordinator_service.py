"""Stage 9.3b tests for CoordinatorService context isolation, idempotency, and persistence."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.coordinator_service import CoordinationValidationError, CoordinatorService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    ActivityAction,
    AgentEvent,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationRecord,
    CollaborationStatus,
    CoordinationPhase,
    DocumentMetadata,
    DocumentStatus,
    DocumentType,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentDocumentRequirementsRequest,
    ShipmentDocumentRequirementsRecord,
    ShipmentTaskRecord,
    TaskStatus,
)


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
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


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_coordinator_service_isolated_context_atomic_idempotency_and_restart(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'coord_svc.db').as_posix()}"
    loader1 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    if backend == "sqlite":
        loader1.seed_database_from_json()

    _seed_plan(loader1, "SHP001")
    _seed_plan(loader1, "SHP002")

    # Seed foreign records in SHP002 that MUST NEVER bleed into SHP001 coordination
    loader1.save_document(
        DocumentMetadata(
            document_id="DOC-SHP2",
            shipment_id="SHP002",
            original_filename="inv2.pdf",
            file_format="pdf",
            mime_type="application/pdf",
            file_size=400,
            checksum_sha256="e" * 64,
            uploaded_by="EXP001",
            processing_status=DocumentStatus.UPLOADED,
        ),
        storage_key="SHP002/doc-shp2.pdf",
    )
    loader1.save_task(
        ShipmentTaskRecord(
            task_id="TSK-SHP2",
            shipment_id="SHP002",
            title="Foreign overdue task",
            created_by="EXP001",
            status=TaskStatus.PENDING,
            due_date=date(2025, 1, 1),
        )
    )

    # Seed SHP001 checklist missing doc + accepted partner
    partner = loader1.load_partners()[0]
    loader1.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-SHP1",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-1",
            partner_name=partner.organization_name,
            partner_service_type=partner.service_type,
            requested_responsibility="Forwarding",
            invited_by="EXP001",
            status=CollaborationStatus.ACCEPTED,
        )
    )
    loader1.save_document_requirements(
        ShipmentDocumentRequirementsRecord(
            shipment_id="SHP001",
            required_document_types=[DocumentType.COMMERCIAL_INVOICE],
            missing_document_types=[DocumentType.COMMERCIAL_INVOICE],
            configured_by="EXP001",
        )
    )

    delivery_svc = EventDeliveryService(data_loader=loader1)
    event_svc = EventService(data_loader=loader1, delivery_service=delivery_svc)
    evt = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PARTNER_ACCEPTED,
            source_agent=AgentName.PLATFORM_SERVICE,
            idempotency_key="svc-accept-1",
            payload=AgentEventPayload(summary="Forwarder accepted", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )

    fixed_now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    svc1 = CoordinatorService(
        data_loader=loader1,
        delivery_service=delivery_svc,
        clock=lambda: fixed_now,
    )

    # Unknown shipment rejected
    with pytest.raises(RecordNotFoundError):
        svc1.evaluate_shipment("SHP-MISSING")

    # Cross-shipment mismatch rejected
    with pytest.raises(CoordinationValidationError):
        svc1.record_event_coordination(
            evt,
            consumer_idempotency_key=f"{evt.event_id}:coordinator_agent",
            target_shipment_id="SHP002",
        )

    # First event recording commits atomically without bleeding SHP002 records
    state1, eval1, applied1 = svc1.record_event_coordination(
        evt,
        consumer_idempotency_key=f"{evt.event_id}:coordinator_agent",
    )
    assert applied1 is True
    assert state1.coordination_phase == CoordinationPhase.AWAITING_ACTION
    assert state1.accepted_partner_count == 1
    assert state1.open_task_count == 0
    assert eval1.overdue_task_count == 0
    assert eval1.unprocessed_document_ids == []
    assert eval1.missing_document_types == ["COMMERCIAL_INVOICE"]
    assert state1.processed_event_count == 1

    # Physical plan status was NEVER modified
    plan_after = loader1.get_plan("SHP001")
    assert plan_after is not None and plan_after.planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED

    # Replay with same consumer_idempotency_key is idempotent (no duplicate count or activity)
    state_dup, _eval_dup, applied_dup = svc1.record_event_coordination(
        evt,
        consumer_idempotency_key=f"{evt.event_id}:coordinator_agent",
    )
    assert applied_dup is False
    assert state_dup.processed_event_count == 1
    coord_activities = [
        a
        for a in loader1.list_activities("SHP001")
        if a.action == ActivityAction.COORDINATION_UPDATED
    ]
    assert len(coord_activities) == 1

    # Refresh updates counts without changing processed_event_count
    refreshed, _ = svc1.refresh_coordination_state("SHP001")
    assert refreshed.processed_event_count == 1

    if loader1._engine is not None:
        loader1._engine.dispose()

    # Restart persistence check with fresh loader
    loader2 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    svc2 = CoordinatorService(data_loader=loader2)
    persisted = svc2.get_coordination_state("SHP001")
    assert persisted is not None
    assert persisted.coordination_phase == CoordinationPhase.AWAITING_ACTION
    assert persisted.processed_event_count == 1
    assert len(svc2.list_processed_events("SHP001")) == 1
    if loader2._engine is not None:
        loader2._engine.dispose()
