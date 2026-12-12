"""Tests for Stage 7 Document Agent event publishing, privacy, idempotency & missing-doc rules."""

from __future__ import annotations

import json
from pathlib import Path

from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.schemas import (
    AgentEventType,
    AgentName,
    DocumentFieldReviewItem,
    DocumentReviewRequest,
    DocumentStatus,
    DocumentType,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentDocumentRequirementsRequest,
)


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str = "SHP001") -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Demo sea shipment",
                package_count=100,
                total_weight_kg=5000.0,
            ),
        )
    )


def test_no_false_missing_document_events_without_explicit_checklist(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)
    svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    meta, proc = svc.upload_document(
        shipment_id="SHP001",
        filename="invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\n"
            b"Invoice Number: INV-EVT-1\n"
            b"Exporter Name: Chennai Exports\n"
            b"Exporter Address: CONFIDENTIAL PRIVATE STREET 42\n"
            b"Consignee Name: Singapore Tech\n"
            b"Consignee Address: SECRET WAREHOUSE 9\n"
            b"Cargo Description: Electronic components\n"
            b"Gross Weight: 5000 kg\n"
            b"Total Value: 25000\n"
            b"Currency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    assert proc is not None

    events = loader.list_events(shipment_id="SHP001")
    event_types = [e.event_type for e in events]
    assert AgentEventType.DOCUMENT_UPLOADED in event_types
    assert AgentEventType.DOCUMENT_VALIDATION_PASSED in event_types
    assert AgentEventType.DOCUMENT_MISSING not in event_types

    # Verify events come from DOCUMENT_AGENT, create independent deliveries, and leak NO sensitive text/paths
    storage_key = loader.get_document_storage_key(meta.document_id)
    for evt in events:
        assert evt.source_agent == AgentName.DOCUMENT_AGENT
        serialized = json.dumps(evt.model_dump(mode="json"))
        assert "CONFIDENTIAL PRIVATE STREET 42" not in serialized
        assert "SECRET WAREHOUSE 9" not in serialized
        assert storage_key not in serialized
        assert str(tmp_path) not in serialized
        deliveries = loader.list_deliveries_for_event(evt.event_id)
        assert len(deliveries) == 4
        assert all(d.recipient_agent != AgentName.DOCUMENT_AGENT for d in deliveries)


def test_explicit_checklist_publishes_document_missing_idempotently_and_needs_review(
    tmp_path: Path,
) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)
    svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    # Explicit checklist triggers DOCUMENT_MISSING for missing types
    svc.configure_requirements(
        "SHP001",
        ShipmentDocumentRequirementsRequest(
            required_document_types=[DocumentType.COMMERCIAL_INVOICE, DocumentType.PACKING_LIST]
        ),
        actor_id="EXP001",
    )
    # Re-evaluating again must NOT create duplicate DOCUMENT_MISSING events
    svc.document_agent.check_missing_documents("SHP001")

    missing_events = loader.list_events(
        shipment_id="SHP001", event_type=AgentEventType.DOCUMENT_MISSING
    )
    assert len(missing_events) == 2

    # Upload an uncertain document -> DOCUMENT_NEEDS_REVIEW
    svc.upload_document(
        shipment_id="SHP001",
        filename="notes.txt",
        content_type="text/plain",
        data=b"Miscellaneous export note without trade headers.",
        uploaded_by="EXP001",
        auto_process=True,
    )
    review_events = loader.list_events(
        shipment_id="SHP001", event_type=AgentEventType.DOCUMENT_NEEDS_REVIEW
    )
    assert len(review_events) == 1


def test_retry_force_reprocess_sqlite_persistence_and_error_path_redaction(tmp_path: Path) -> None:
    """Stage 7.1 audit: verify non-duplicate retries, SQLite reload of reviews, and path redaction."""
    db_url = f"sqlite:///{(tmp_path / 'stage71.db').as_posix()}"
    loader1 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader1)
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    svc1 = DocumentService(
        data_loader=loader1,
        storage=storage,
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )

    meta, proc = svc1.upload_document(
        shipment_id="SHP001",
        filename="packing.txt",
        content_type="text/plain",
        data=(
            b"PACKING LIST\nPacking List Number: PL-71\n"
            b"Cargo Description: Electronic components\nPackage Count: 95\nGross Weight: 5000 kg\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    assert proc is not None and meta.processing_status == DocumentStatus.VALIDATION_FAILED
    events_before = len(loader1.list_events(shipment_id="SHP001"))

    # Standard retry and unchanged force_reprocess MUST NOT publish duplicate logical events
    retry_res = svc1.process_document(meta.document_id, force_reprocess=False)
    assert retry_res.published_event_ids == []
    force_res = svc1.process_document(meta.document_id, force_reprocess=True)
    assert len(loader1.list_events(shipment_id="SHP001")) == events_before
    assert len(force_res.published_event_ids) == 1

    # Human review correction persisted, then verified across a clean SQLite loader restart
    svc1.review_document(
        meta.document_id,
        DocumentReviewRequest(
            decisions=[
                DocumentFieldReviewItem(
                    field_name="package_count",
                    action="corrected",
                    corrected_value=100,
                )
            ],
            overall_approval="approved",
            review_note="Verified carton count against tally sheet.",
        ),
        reviewer_id="EXP001",
    )

    loader2 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    reloaded_doc = loader2.get_document(meta.document_id)
    assert reloaded_doc.processing_status == DocumentStatus.VALIDATION_PASSED
    reloaded_reviews = loader2.list_document_reviews(meta.document_id)
    assert len(reloaded_reviews) == 1
    assert reloaded_reviews[0].review_note == "Verified carton count against tally sheet."

    # Simulate missing stored binary with path in exception -> path redacted in metadata.last_error
    storage.delete(loader2.get_document_storage_key(meta.document_id))
    svc2 = DocumentService(data_loader=loader2, storage=storage)
    failed = svc2.process_document(meta.document_id, force_reprocess=True)
    assert failed.document.processing_status == DocumentStatus.PROCESSING_FAILED
    assert failed.document.last_error is not None
    assert str(tmp_path) not in failed.document.last_error
