"""Stage 9.4 audit regression tests for security, validation, agent safety, and failure recovery."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_data_loader,
    get_document_service,
)
from app.blocker_agent import BlockerAgent
from app.blocker_detector import BlockerDetectionConfig, BlockerDetector
from app.blocker_service import BlockerService
from app.collaboration_service import CollaborationService, UnauthorizedPartnerActionError
from app.data_loader import LogisticsDataLoader
from app.document_agent import DocumentAgent
from app.document_extractor import DocumentExtractor, DocumentResourceLimitError, UnavailableOCRAdapter
from app.document_service import DocumentReviewStateError, DocumentService
from app.document_storage import DocumentStorageConfig, DocumentValidationError, LocalFilesystemDocumentStorage, validate_ooxml_archive
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.port_recommender import haversine_km
from app.route_recommender import RouteRecommender
from app.schemas import (
    AgentEvent,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    BlockerAssignRequest,
    BlockerStatus,
    BlockerTaskCreateRequest,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    DeliveryStatus,
    DocumentReviewRequest,
    DocumentStatus,
    DocumentType,
    DocumentValidationStatus,
    LogisticsPlanResponse,
    OutboxStatus,
    PartnerServiceType,
    PlanningStatus,
    PortRecord,
    PortType,
    RouteRecord,
    RouteType,
    ShipmentAnalysis,
    ShipmentRequest,
    ShipmentTaskCreateRequest,
    ShipmentTaskUpdateRequest,
    ShippingMode,
    TaskStatus,
    WorkflowEventOutboxRecord,
)
from app.shipment_analyzer import ShipmentAnalyzer
from app.update_agent import UpdateAgent
from app.update_event_handler import UpdateEventHandler
from app.workflow_outbox import WorkflowOutboxService


def _bearer(actor_id: str, secret: str = "audit-94-user-secret") -> dict[str, str]:
    tok = create_signed_user_token(actor_id, secret=secret)
    return {"Authorization": f"Bearer {tok}"}


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str = "SHP001") -> LogisticsPlanResponse:
    plan = LogisticsPlanResponse(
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
    return loader.save_plan(plan)


def test_security_lease_recovery_collab_escalation_and_storage_error_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "audit-94-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "audit-94-internal-secret")
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    doc_svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_document_service] = lambda: doc_svc
    client = TestClient(app, raise_server_exceptions=False)

    # 1) Global lease recovery restricted strictly to COORDINATOR_AGENT
    assert client.post("/api/v1/deliveries/recover-leases").status_code == 401
    assert (
        client.post("/api/v1/deliveries/recover-leases", headers=_bearer("EXP001")).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/deliveries/recover-leases",
            headers={
                "X-Internal-Agent-Token": "audit-94-internal-secret",
                "X-Authenticated-Agent": "update_agent",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/deliveries/recover-leases",
            headers={
                "X-Internal-Agent-Token": "audit-94-internal-secret",
                "X-Authenticated-Agent": "coordinator_agent",
            },
        ).status_code
        == 200
    )

    # 2) Unauthenticated / outsider collaboration response privilege escalation blocked
    partner = loader.load_partners()[0]
    collab_svc = CollaborationService(data_loader=loader)
    bound_col = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-REAL-PARTNER",
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )
    # In production, unauthenticated response to bound invite MUST return 401
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            json={
                "collaboration_id": bound_col.collaboration_id,
                "partner_id": partner.partner_id,
                "response": "accepted",
            },
        ).status_code
        == 401
    )
    # Logged-in outsider cannot accept an unbound invitation to stamp partner_user_id and gain shipment access
    partner2 = loader.load_partners()[1]
    unbound_col = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner2.partner_id,
            partner_service_type=partner2.service_type,
            invited_by="EXP001",
        )
    )
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=_bearer("EXP-ATTACKER"),
            json={
                "collaboration_id": unbound_col.collaboration_id,
                "partner_id": partner2.partner_id,
                "response": "accepted",
            },
        ).status_code
        == 403
    )

    # 3) Missing file download triggers StorageAccessError without leaking storage_key or tmp_path
    meta, _ = doc_svc.upload_document(
        shipment_id="SHP001",
        filename="clean.txt",
        content_type="text/plain",
        data=b"COMMERCIAL INVOICE\nInvoice Number: INV-SEC-1\n",
        uploaded_by="EXP001",
        auto_process=False,
    )
    storage_key = loader.get_document_storage_key(meta.document_id)
    storage.delete(storage_key)
    dl_err = client.get(f"/api/v1/documents/{meta.document_id}/download", headers=_bearer("EXP001"))
    assert dl_err.status_code == 500
    err_body = dl_err.json()
    assert err_body["error_code"] == "DOCUMENT_STORAGE_ERROR"
    assert storage_key not in err_body["message"]
    assert str(tmp_path) not in err_body["message"]


def test_document_ooxml_xxe_pdf_raster_cap_validation_and_rejection_protection(tmp_path: Path) -> None:
    # 1) XXE padded past 4 KB and inside secondary XML member (word/header1.xml) must be blocked
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<document/>")
        padded_xxe = (b"<!-- " + b"A" * 5000 + b" --><!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]><hdr/>")
        zf.writestr("word/header1.xml", padded_xxe)
    with pytest.raises(DocumentValidationError, match="DTD/ENTITY"):
        validate_ooxml_archive(buf.getvalue(), "word/document.xml", "docx")

    # 2) Oversized scanned PDF MediaBox caught BEFORE get_pixmap allocates huge raster buffer
    huge_pdf = pymupdf.open()
    huge_pdf.new_page(width=5000, height=5000)  # ~10416 x 10416 px at 150 DPI
    huge_bytes = huge_pdf.tobytes()
    huge_pdf.close()
    extractor = DocumentExtractor(ocr_adapter=UnavailableOCRAdapter(), llm_enabled=False, max_image_pixels=500_000)
    with pytest.raises(DocumentResourceLimitError, match="projected raster size"):
        extractor.read_raw_content(huge_bytes, file_format="pdf")

    # 3) NEEDS_REVIEW sets passed=False, review refuses approving OTHER, REJECTED not overwritten, retry handles failures
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    # Uncertain OTHER doc cannot be silently promoted to VALIDATION_PASSED
    other_meta, other_proc = svc.upload_document(
        shipment_id="SHP001",
        filename="note.txt",
        content_type="text/plain",
        data=b"Miscellaneous unformatted export memo without invoice headers.",
        uploaded_by="EXP001",
        auto_process=True,
    )
    assert other_proc is not None
    assert other_proc.document.processing_status == DocumentStatus.NEEDS_REVIEW
    assert other_proc.validation is not None
    assert other_proc.validation.passed is False

    reviewed_other = svc.review_document(
        other_meta.document_id,
        DocumentReviewRequest(decisions=[], overall_approval="approved"),
        reviewer_id="EXP001",
    )
    assert reviewed_other.document.processing_status == DocumentStatus.NEEDS_REVIEW
    assert reviewed_other.validation.passed is False

    # Rejected document must NOT be overwritten back to VALIDATION_PASSED on process_document
    valid_meta, _ = svc.upload_document(
        shipment_id="SHP001",
        filename="commercial_invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-94-1\nExporter Name: Chennai Tech\n"
            b"Consignee Name: Singapore Tech\nCargo Description: Electronic components\n"
            b"Gross Weight: 5000 kg\nTotal Value: 15000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    rej_res = svc.review_document(
        valid_meta.document_id,
        DocumentReviewRequest(decisions=[], overall_approval="rejected", review_note="Wrong buyer ref"),
        reviewer_id="EXP001",
    )
    assert rej_res.document.processing_status == DocumentStatus.REJECTED

    recheck = svc.process_document(valid_meta.document_id, force_reprocess=False)
    assert recheck.document.processing_status == DocumentStatus.REJECTED

    # Repeated failures with different exception classes must NOT crash with DuplicateEventError
    def _boom_first(_raw, **_kw):
        raise ValueError(r"Bad stream at C:/Users/secret/file.pdf")

    def _boom_second(_raw, **_kw):
        raise RuntimeError("Different exception class on retry")

    svc.document_agent.extractor.read_raw_content = _boom_first  # type: ignore[method-assign]
    f1 = svc.process_document(valid_meta.document_id, force_reprocess=True)
    assert f1.document.processing_status == DocumentStatus.PROCESSING_FAILED
    assert f1.document.validation_status == DocumentValidationStatus.FAILED
    assert "C:/" not in (f1.document.last_error or "")

    svc.document_agent.extractor.read_raw_content = _boom_second  # type: ignore[method-assign]
    f2 = svc.process_document(valid_meta.document_id, force_reprocess=True)
    assert f2.document.processing_status == DocumentStatus.PROCESSING_FAILED

    # Reviewing a PROCESSING_FAILED document must be rejected
    with pytest.raises(DocumentReviewStateError, match="processing_failed"):
        svc.review_document(
            valid_meta.document_id,
            DocumentReviewRequest(decisions=[], overall_approval="approved"),
            reviewer_id="EXP001",
        )


def test_upload_cleanup_on_failure_and_planning_edge_cases(tmp_path: Path) -> None:
    # 1) Upload failure cleans up stored bytes atomically
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    def _fail_save(*_args, **_kwargs):
        raise RuntimeError("Simulated metadata DB failure")

    svc.data_loader.save_document = _fail_save  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="Simulated metadata DB failure"):
        svc.upload_document(
            shipment_id="SHP001",
            filename="invoice.txt",
            content_type="text/plain",
            data=b"COMMERCIAL INVOICE\nInvoice Number: INV-ORPHAN\n",
            uploaded_by="EXP001",
        )
    assert list((tmp_path / "docs").rglob("*.txt")) == []

    # 2) Cargo keyword word-boundary accuracy & per_package completeness edge case
    analyzer = ShipmentAnalyzer(llm_enabled=False)
    assert analyzer.classify_cargo("Textile cartons for apparel export") == "textiles"
    assert analyzer.classify_cargo("Cardboard packaging boxes") == "general_cargo"
    assert analyzer.classify_cargo("Painted steel valves") == "industrial_equipment"
    assert analyzer.classify_cargo("Automatic packaging machine") == "machinery"

    incomplete_vol_req = ShipmentRequest(
        exporter_id="EXP001",
        shipment_id="SHP-MISS-CNT",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Electronic sensors",
        dimensions={"length_cm": 50, "width_cm": 40, "height_cm": 30, "scope": "per_package"},
    )
    incomplete_analysis = analyzer.analyze(incomplete_vol_req)
    assert incomplete_analysis.total_volume_cbm is None
    assert incomplete_analysis.is_complete_for_planning is False

    # 3) Haversine antipodal clamp & RouteRecommender multimodal endpoint support
    assert haversine_km(0.0, 0.0, 0.0, 180.0) > 20000.0
    p1 = PortRecord(
        port_id="P-MM-1",
        port_code="INMM1",
        name="Chennai Multimodal Hub",
        city="Chennai",
        state_or_region="Tamil Nadu",
        country="India",
        port_type=PortType.MULTIMODAL,
        latitude=13.08,
        longitude=80.27,
        supported_cargo_types=["electronics"],
    )
    p2 = PortRecord(
        port_id="P-SEA-2",
        port_code="SGSEA",
        name="Singapore Sea Port",
        city="Singapore",
        state_or_region="Singapore",
        country="Singapore",
        port_type=PortType.SEA,
        latitude=1.26,
        longitude=103.82,
        supported_cargo_types=["electronics"],
    )
    r1 = RouteRecord(
        route_id="R-MM-1",
        origin_port_id="P-MM-1",
        destination_port_id="P-SEA-2",
        origin_port_code="INMM1",
        destination_port_code="SGSEA",
        mode="sea",
        route_type=RouteType.DIRECT,
    )
    assert RouteRecommender._validate_route_against_ports(r1, {"P-MM-1": p1, "P-SEA-2": p2}) is None


def test_blocker_update_outbox_and_delivery_edge_cases(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'audit_94.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    loader.seed_database_from_json()

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)

    # 1) BlockerDetector: never assign raw partner_id as user_id; detect REJECTED doc; skip linked custom task
    partner = loader.load_partners()[0]
    collab_svc = CollaborationService(data_loader=loader, emit_workflow_events=True)
    t_old = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
    col = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )
    detector = BlockerDetector(
        data_loader=loader,
        config=BlockerDetectionConfig(pending_invitation_threshold_hours=1.0),
        clock=lambda: col.created_at + timedelta(days=5),
    )
    detected_cols = [c for c in detector.detect("SHP001").candidates if c.detection_rule_id == "COLLAB_INVITATION_OVERDUE"]
    assert len(detected_cols) == 1
    assert detected_cols[0].responsible_user_id is None
    assert detected_cols[0].responsible_user_id != partner.partner_id

    # Blocker assignment A -> B -> A must NOT raise DuplicateEventError
    blk_svc = BlockerService(data_loader=loader, collaboration_service=collab_svc, event_service=evt_svc)
    blk_res = blk_svc.analyze_shipment("SHP001", actor_id="EXP001")
    assert len(blk_res.blockers) == 0  # live clock <= created_at + 48h

    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
        event_service=evt_svc,
    )
    m_doc, _ = doc_svc.upload_document(
        shipment_id="SHP001",
        filename="inv.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-94-BLK\nExporter Name: Chennai Tech\n"
            b"Consignee Name: Singapore Tech\nCargo Description: Electronic components\n"
            b"Gross Weight: 5000 kg\nTotal Value: 10000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    doc_svc.review_document(
        m_doc.document_id,
        DocumentReviewRequest(decisions=[], overall_approval="rejected", review_note="Cancelled copy"),
        reviewer_id="EXP001",
    )
    rej_analysis = blk_svc.analyze_shipment("SHP001", actor_id="EXP001")
    blk_id = rej_analysis.blockers[0].blocker_id
    assert rej_analysis.blockers[0].detection_rule_id == "DOC_REJECTED"

    blk_svc.assign_blocker(blk_id, BlockerAssignRequest(responsible_user_id="EXP001"), actor_id="EXP001")
    blk_svc.assign_blocker(blk_id, BlockerAssignRequest(responsible_user_id="USR-ALT"), actor_id="EXP001")
    blk_svc.assign_blocker(blk_id, BlockerAssignRequest(responsible_user_id="EXP001"), actor_id="EXP001")

    # Custom idempotency_key on blocker resolution task does NOT trigger self-referential high-priority blocker
    custom_task, _ = blk_svc.create_task_for_blocker(
        blk_id,
        BlockerTaskCreateRequest(idempotency_key="custom-key-94"),
        actor_id="EXP001",
    )
    post_task_candidates = detector.detect("SHP001").candidates
    assert not any(c.source_id == custom_task.task_id for c in post_task_candidates)

    # 2) UpdateTemplates shows real partner_service_type from outbox event & UpdateEventHandler unifies keys
    partner_events = [e for e in loader.list_events(shipment_id="SHP001") if e.event_type == AgentEventType.PARTNER_INVITED]
    assert len(partner_events) == 1
    upd_agent = UpdateAgent(data_loader=loader, delivery_service=dlv_svc, event_service=evt_svc)
    upd_outcomes = upd_agent.process_pending_deliveries()
    assert any(
        o.result is not None
        and o.result.update.event_type == AgentEventType.PARTNER_INVITED.value
        and "freight_forwarder" in o.result.update.message
        for o in upd_outcomes
    )
    # Direct handle_event replay on already-agent-processed event MUST NOT duplicate update
    handler = UpdateEventHandler(data_loader=loader)
    direct_res = handler.handle_event(partner_events[0])
    assert direct_res.created_new is False

    # 3) Mid-processing lease recovery does NOT crash BlockerAgent or UpdateAgent with unhandled DeliveryStateError
    evt_crash = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="mid-lease-loss-94",
            payload=AgentEventPayload(summary="Task created", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    dlv_crash = loader.list_deliveries_for_event(evt_crash.event_id)[0]
    orig_handle = upd_agent.event_handler.handle_event
    t_now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    def _steal_lease_mid_flight(ev, *, delivery=None):
        dlv_svc.recover_expired_leases(now=t_now + timedelta(seconds=120))
        return orig_handle(ev, delivery=delivery)

    upd_agent.event_handler.handle_event = _steal_lease_mid_flight  # type: ignore[method-assign]
    mid_outcome = upd_agent.process_delivery(dlv_crash.delivery_id, lease_seconds=5, now=t_now)
    assert mid_outcome.delivery.delivery_status == DeliveryStatus.RETRY_SCHEDULED
    assert mid_outcome.error is not None

    # 4) Monotonic WorkflowOutboxRecord: PUBLISHED cannot be downgraded to PUBLISH_FAILED
    obx_recs = loader.list_outbox_records(shipment_id="SHP001", statuses=[OutboxStatus.PUBLISHED])
    assert len(obx_recs) >= 1
    pub_rec = obx_recs[0]
    downgrade = pub_rec.model_copy(
        update={"status": OutboxStatus.PUBLISH_FAILED, "last_error": "late transient failure"}
    )
    kept = loader.update_outbox_record(downgrade)
    assert kept.status == OutboxStatus.PUBLISHED

    # 5) Description-only task update produces distinct outbox event key
    t_obj = collab_svc.create_task("SHP001", ShipmentTaskCreateRequest(title="Audit task", created_by="EXP001"))
    collab_svc.update_task("SHP001", t_obj.task_id, ShipmentTaskUpdateRequest(description="Rev 1", updated_by="EXP001"))
    collab_svc.update_task("SHP001", t_obj.task_id, ShipmentTaskUpdateRequest(description="Rev 2", updated_by="EXP001"))
    obx_for_task = [
        o for o in loader.list_outbox_records(shipment_id="SHP001")
        if o.event_request.payload.related_record_id == t_obj.task_id
    ]
    assert len(obx_for_task) == 3


def test_concurrent_sqlite_document_processing_claim_prevents_failure(tmp_path: Path) -> None:
    """Two concurrent workers racing on process_document must never corrupt doc to PROCESSING_FAILED."""
    from concurrent.futures import ThreadPoolExecutor

    db_url = f"sqlite:///{(tmp_path / 'doc_race.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs")
    svc = DocumentService(data_loader=loader, storage=storage, storage_config=cfg)

    meta, _ = svc.upload_document(
        shipment_id="SHP001",
        filename="race_invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-RACE-1\nExporter Name: Chennai Tech\n"
            b"Consignee Name: Singapore Tech\nCargo Description: Electronic components\n"
            b"Gross Weight: 5000 kg\nTotal Value: 25000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=False,
    )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _i: svc.process_document(meta.document_id), range(4)))

    final_doc = loader.get_document(meta.document_id)
    assert final_doc.processing_status == DocumentStatus.VALIDATION_PASSED
    assert final_doc.processing_attempts == 1
    assert all(r.document.processing_status != DocumentStatus.PROCESSING_FAILED for r in results)

