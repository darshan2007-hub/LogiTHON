"""Tests for app.document_validator rules, shipment mismatches, and explicit checklists."""

from __future__ import annotations

from datetime import datetime, timezone

from app.document_validator import DocumentValidator
from app.schemas import (
    DocumentExtractionResult,
    DocumentMetadata,
    DocumentStatus,
    DocumentType,
    DocumentValidationStatus,
    ExtractedField,
    ExtractionStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentDocumentRequirementsRecord,
    ValidationIssueType,
)


def _sample_plan() -> LogisticsPlanResponse:
    return LogisticsPlanResponse(
        shipment_id="SHP001",
        exporter_id="EXP001",
        planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
        shipment_analysis=ShipmentAnalysis(
            cargo_type="Electronic components",
            cargo_category="electronics",
            recommended_mode="sea",
            mode_recommendation_reason="Sea mode selected",
            package_count=100,
            total_weight_kg=5000.0,
        ),
    )


def _sample_metadata(doc_type: DocumentType = DocumentType.COMMERCIAL_INVOICE) -> DocumentMetadata:
    return DocumentMetadata(
        document_id="DOC-1",
        shipment_id="SHP001",
        original_filename="invoice.pdf",
        document_type=doc_type,
        file_format="pdf",
        mime_type="application/pdf",
        file_size=1200,
        checksum_sha256="a" * 64,
        uploaded_by="EXP001",
        processing_status=DocumentStatus.EXTRACTED,
    )


def test_valid_commercial_invoice_passes_validation() -> None:
    validator = DocumentValidator()
    extraction = DocumentExtractionResult(
        document_id="DOC-1",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        extraction_status=ExtractionStatus.COMPLETED,
        fields={
            "invoice_number": ExtractedField(
                field_name="invoice_number", value="INV-1", confidence=0.95, source_reference="page=1"
            ),
            "invoice_date": ExtractedField(
                field_name="invoice_date", value="2026-12-10", confidence=0.95, source_reference="page=1"
            ),
            "exporter_name": ExtractedField(
                field_name="exporter_name", value="Chennai Exports", confidence=0.95, source_reference="page=1"
            ),
            "consignee_name": ExtractedField(
                field_name="consignee_name", value="Singapore Tech", confidence=0.95, source_reference="page=1"
            ),
            "cargo_description": ExtractedField(
                field_name="cargo_description", value="Electronic components", confidence=0.95, source_reference="page=1"
            ),
            "gross_weight": ExtractedField(
                field_name="gross_weight", value=5000.0, confidence=0.95, source_reference="page=1"
            ),
            "total_value": ExtractedField(
                field_name="total_value", value=25000.0, confidence=0.95, source_reference="page=1"
            ),
            "currency": ExtractedField(
                field_name="currency", value="USD", confidence=0.95, source_reference="page=1"
            ),
        },
    )
    res = validator.validate(
        metadata=_sample_metadata(),
        extraction=extraction,
        shipment_plan=_sample_plan(),
    )
    assert res.passed is True
    assert res.validation_status == DocumentValidationStatus.PASSED
    assert res.errors == []
    assert "legal or customs" in res.compliance_disclaimer.lower()


def test_detects_shipment_mismatch_missing_field_invalid_format_and_low_confidence() -> None:
    validator = DocumentValidator()
    extraction = DocumentExtractionResult(
        document_id="DOC-1",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        extraction_status=ExtractionStatus.COMPLETED,
        fields={
            "invoice_number": ExtractedField(field_name="invoice_number", value=None, confidence=0.0),
            "invoice_date": ExtractedField(
                field_name="invoice_date", value="not-a-date", confidence=0.9, source_reference="line=1"
            ),
            "exporter_name": ExtractedField(
                field_name="exporter_name", value="Chennai Exports", confidence=0.55, source_reference="ocr:page=1"
            ),
            "consignee_name": ExtractedField(
                field_name="consignee_name", value="Singapore Tech", confidence=0.9, source_reference="line=2"
            ),
            "cargo_description": ExtractedField(
                field_name="cargo_description", value="Frozen mangoes", confidence=0.9, source_reference="line=3"
            ),
            "gross_weight": ExtractedField(
                field_name="gross_weight", value=1200.0, confidence=0.9, source_reference="line=4"
            ),
            "total_value": ExtractedField(
                field_name="total_value", value=-50.0, confidence=0.9, source_reference="line=5"
            ),
            "currency": ExtractedField(
                field_name="currency", value="DOLLAR", confidence=0.9, source_reference="line=6"
            ),
        },
    )

    res = validator.validate(
        metadata=_sample_metadata(),
        extraction=extraction,
        shipment_plan=_sample_plan(),
    )
    assert res.passed is False
    assert res.validation_status == DocumentValidationStatus.FAILED
    error_types = {e.issue_type for e in res.errors}
    warning_types = {w.issue_type for w in res.warnings}
    assert ValidationIssueType.MISSING_REQUIRED_FIELD in error_types
    assert ValidationIssueType.INVALID_FORMAT in error_types
    assert ValidationIssueType.SHIPMENT_DATA_MISMATCH in error_types
    assert ValidationIssueType.LOW_EXTRACTION_CONFIDENCE in warning_types
    assert res.review_required is True


def test_explicit_checklist_only_reports_missing_when_configured() -> None:
    validator = DocumentValidator()
    # No checklist configured -> never assumes missing documents
    missing_none, issues_none = validator.evaluate_missing_documents(None, [_sample_metadata()])
    assert missing_none == []
    assert issues_none == []

    # Explicit checklist requires COMMERCIAL_INVOICE + PACKING_LIST; only invoice uploaded
    req = ShipmentDocumentRequirementsRecord(
        shipment_id="SHP001",
        required_document_types=[DocumentType.COMMERCIAL_INVOICE, DocumentType.PACKING_LIST],
        configured_by="EXP001",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    missing, issues = validator.evaluate_missing_documents(req, [_sample_metadata()])
    assert missing == [DocumentType.PACKING_LIST]
    assert issues[0].issue_type == ValidationIssueType.POLICY_REQUIREMENT_MISSING
