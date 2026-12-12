"""Tests for deterministic Stage 8 BlockerDetector rules with injectable clock."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.blocker_detector import BlockerDetectionConfig, BlockerDetector
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.schemas import (
    BlockerCategory,
    BlockerRiskNature,
    CollaborationRecord,
    CollaborationStatus,
    DocumentType,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentDocumentRequirementsRequest,
    ShipmentTaskCreateRequest,
    ShipmentTaskUpdateRequest,
    TaskStatus,
)


def _seed_plan(
    loader: LogisticsDataLoader,
    *,
    shipment_id: str = "SHP001",
    is_complete: bool = True,
    missing_info: list[str] | None = None,
    ready_date: date | None = None,
) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
            exporter_id="EXP001",
            planning_status=(
                PlanningStatus.RECOMMENDATIONS_GENERATED
                if is_complete
                else PlanningStatus.NEEDS_CLARIFICATION
            ),
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Sea LCL default",
                package_count=100,
                total_weight_kg=5000.0,
                cargo_ready_date=ready_date,
                missing_information=missing_info or [],
                is_complete_for_planning=is_complete,
            ),
        )
    )


def test_detects_document_validation_failed_needs_review_and_missing_required_doc(
    tmp_path: Path,
) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)
    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    # Explicit checklist requires COMMERCIAL_INVOICE and CERTIFICATE_OF_ORIGIN
    doc_svc.configure_requirements(
        "SHP001",
        ShipmentDocumentRequirementsRequest(
            required_document_types=[
                DocumentType.COMMERCIAL_INVOICE,
                DocumentType.CERTIFICATE_OF_ORIGIN,
            ]
        ),
        actor_id="EXP001",
    )

    # Upload an invalid Commercial Invoice (gross weight mismatch: 4000 vs 5000)
    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-101\nExporter Name: Chennai Tech\n"
            b"Consignee Name: Singapore Tech\nCargo Description: Electronic components\n"
            b"Gross Weight: 4000 kg\nTotal Value: 25000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )

    # Upload an uncertain note -> needs_review (potential_risk, not confirmed blocker)
    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="memo.txt",
        content_type="text/plain",
        data=b"Warehouse internal check note awaiting verification.",
        uploaded_by="EXP001",
        auto_process=True,
    )

    detector = BlockerDetector(data_loader=loader)
    res = detector.detect("SHP001")
    rules = {c.detection_rule_id: c for c in res.candidates}

    assert "DOC_SHIPMENT_MISMATCH" in rules
    assert rules["DOC_SHIPMENT_MISMATCH"].category == BlockerCategory.DOCUMENT_BLOCKER
    assert rules["DOC_SHIPMENT_MISMATCH"].risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER

    assert "DOC_NEEDS_REVIEW" in rules
    assert rules["DOC_NEEDS_REVIEW"].risk_nature == BlockerRiskNature.POTENTIAL_RISK

    assert "DOC_REQUIRED_MISSING" in rules
    assert rules["DOC_REQUIRED_MISSING"].category == BlockerCategory.CUSTOMS_BLOCKER
    assert "CERTIFICATE_OF_ORIGIN" in rules["DOC_REQUIRED_MISSING"].source_id


def test_task_overdue_clock_and_completed_tasks_excluded(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)
    collab = CollaborationService(data_loader=loader)

    fixed_now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    # 1) Overdue customs task (due 2026-12-08 < 2026-12-10)
    overdue = collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Submit customs declaration",
            created_by="EXP001",
            due_date=date(2026, 12, 8),
            priority="high",
            category="customs",
        ),
    )
    # 2) Completed past-due task -> MUST NOT be detected
    completed = collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Book truck pickup",
            created_by="EXP001",
            due_date=date(2026, 12, 5),
        ),
    )
    collab.update_task(
        "SHP001",
        completed.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.COMPLETED, updated_by="EXP001"),
    )

    # 3) Cancelled past-due task -> MUST NOT be detected
    cancelled = collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Obsolete sample pickup",
            created_by="EXP001",
            due_date=date(2026, 12, 4),
            priority="high",
        ),
    )
    collab.update_task(
        "SHP001",
        cancelled.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.CANCELLED, updated_by="EXP001"),
    )

    # 4) Future-due normal priority task -> MUST NOT be detected
    collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Confirm berth schedule",
            created_by="EXP001",
            due_date=date(2026, 12, 15),
        ),
    )

    # 5) Future-due high-priority pending task -> detected as POTENTIAL_RISK
    high_pri = collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Pre-clear hazardous battery datasheet",
            created_by="EXP001",
            due_date=date(2026, 12, 18),
            priority="high",
            category="customs",
        ),
    )

    detector = BlockerDetector(data_loader=loader, clock=lambda: fixed_now)
    res = detector.detect("SHP001")
    by_source = {c.source_id: c for c in res.candidates}
    assert set(by_source.keys()) == {overdue.task_id, high_pri.task_id}
    assert by_source[overdue.task_id].detection_rule_id == "TASK_OVERDUE"
    assert by_source[overdue.task_id].category == BlockerCategory.CUSTOMS_BLOCKER
    assert by_source[high_pri.task_id].detection_rule_id == "TASK_HIGH_PRIORITY_PENDING"
    assert by_source[high_pri.task_id].risk_nature == BlockerRiskNature.POTENTIAL_RISK


def test_collaborations_and_missing_shipment_info_detection(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    _seed_plan(
        loader,
        is_complete=False,
        missing_info=["package_count", "total_weight_kg"],
        ready_date=date(2026, 12, 5),
    )
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-REJ-1",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-FF-001",
            partner_name="Rejected Forwarder",
            partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
            requested_responsibility="Ocean freight",
            invited_by="EXP001",
            status=CollaborationStatus.REJECTED,
            created_at=now - timedelta(hours=5),
            updated_at=now - timedelta(hours=1),
        )
    )
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-STALE-1",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-CB-001",
            partner_name="Slow Customs Broker",
            partner_service_type=PartnerServiceType.ORIGIN_CUSTOMS_BROKER,
            requested_responsibility="Origin customs",
            invited_by="EXP001",
            status=CollaborationStatus.INVITED,
            created_at=now - timedelta(hours=72),
            updated_at=now - timedelta(hours=72),
        )
    )

    detector = BlockerDetector(
        data_loader=loader,
        config=BlockerDetectionConfig(pending_invitation_threshold_hours=48.0),
        clock=lambda: now,
    )
    res = detector.detect("SHP001")
    rules = {c.detection_rule_id: c for c in res.candidates}

    assert "COLLAB_INVITATION_REJECTED" in rules
    assert "COLLAB_INVITATION_OVERDUE" in rules
    assert "SHIPMENT_INFO_MISSING" in rules
    assert rules["SHIPMENT_INFO_MISSING"].category == BlockerCategory.SHIPMENT_INFORMATION_BLOCKER
    assert "SHIPMENT_READY_DATE_PASSED" in rules
    assert rules["SHIPMENT_READY_DATE_PASSED"].risk_nature == BlockerRiskNature.INFORMATIONAL_WARNING
