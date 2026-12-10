"""Rule-based and shipment-cross-check validator for extracted trade documents."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.schemas import (
    DocumentExtractionResult,
    DocumentMetadata,
    DocumentStatus,
    DocumentType,
    DocumentValidationResult,
    DocumentValidationStatus,
    ExtractionStatus,
    LogisticsPlanResponse,
    ShipmentDocumentRequirementsRecord,
    ValidationIssue,
    ValidationIssueType,
)

REQUIRED_FIELDS_BY_DOC_TYPE: Dict[DocumentType, Tuple[str, ...]] = {
    DocumentType.COMMERCIAL_INVOICE: (
        "invoice_number",
        "exporter_name",
        "consignee_name",
        "cargo_description",
        "total_value",
        "currency",
    ),
    DocumentType.PACKING_LIST: (
        "packing_list_number",
        "cargo_description",
        "package_count",
        "gross_weight",
    ),
    DocumentType.SHIPPING_INSTRUCTIONS: (
        "shipper",
        "consignee",
        "port_of_loading",
        "port_of_discharge",
        "cargo_description",
    ),
    DocumentType.CERTIFICATE_OF_ORIGIN: (
        "certificate_number",
        "exporter_name",
        "country_of_origin",
        "goods_description",
        "issuing_authority",
    ),
    DocumentType.BILL_OF_LADING: (
        "bill_of_lading_number",
        "shipper",
        "consignee",
        "port_of_loading",
        "port_of_discharge",
        "cargo_description",
    ),
    DocumentType.OTHER: (),
}

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def _try_parse_float(value: object) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", value)
        if m:
            try:
                return float(m.group(0).replace(",", ""))
            except ValueError:
                return None
    return None


def _try_parse_int(value: object) -> Optional[int]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    num = _try_parse_float(value)
    if num is not None and num.is_integer():
        return int(num)
    return None


def _try_parse_date(value: object) -> Optional[date]:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _token_overlap(a: str, b: str) -> bool:
    tokens_a = {t for t in re.findall(r"[a-z0-9]{3,}", a.lower())}
    tokens_b = {t for t in re.findall(r"[a-z0-9]{3,}", b.lower())}
    if not tokens_a or not tokens_b:
        return True
    return bool(tokens_a & tokens_b)


class DocumentValidator:
    """Validates extracted fields against document rules, shipment plans, and checklists."""

    def __init__(self, *, weight_tolerance_ratio: float = 0.05) -> None:
        self.weight_tolerance_ratio = weight_tolerance_ratio

    def validate(
        self,
        *,
        metadata: DocumentMetadata,
        extraction: DocumentExtractionResult,
        shipment_plan: Optional[LogisticsPlanResponse] = None,
    ) -> DocumentValidationResult:
        """Run structural, confidence, and shipment cross-check validation."""
        errors: List[ValidationIssue] = []
        warnings: List[ValidationIssue] = []
        evidence: Dict[str, str] = {}
        review_required = metadata.review_required

        for fname, ef in extraction.fields.items():
            if ef.source_reference:
                evidence[fname] = ef.source_reference
            if ef.value is not None and (ef.review_required or ef.confidence < 0.70):
                review_required = True
                warnings.append(
                    ValidationIssue(
                        issue_type=ValidationIssueType.LOW_EXTRACTION_CONFIDENCE,
                        field_name=fname,
                        severity="warning",
                        message=(
                            f"Extracted field '{fname}' has low confidence ({ef.confidence:.2f}) "
                            "and requires human review."
                        ),
                        evidence=ef.source_reference,
                    )
                )

        if extraction.extraction_status == ExtractionStatus.OCR_UNAVAILABLE:
            review_required = True
            warnings.append(
                ValidationIssue(
                    issue_type=ValidationIssueType.MANUAL_REVIEW_REQUIRED,
                    severity="warning",
                    message="OCR engine is unavailable for scanned/image content; manual review required.",
                )
            )

        if metadata.document_type == DocumentType.OTHER:
            review_required = True
            warnings.append(
                ValidationIssue(
                    issue_type=ValidationIssueType.MANUAL_REVIEW_REQUIRED,
                    severity="warning",
                    message=(
                        "Document type is classified as OTHER/uncertain; manual classification and review required."
                    ),
                )
            )

        # 1) Required field checks per document type
        required_fields = REQUIRED_FIELDS_BY_DOC_TYPE.get(metadata.document_type, ())
        for req_field in required_fields:
            ef = extraction.fields.get(req_field)
            if ef is None or ef.value is None or (isinstance(ef.value, str) and not ef.value.strip()):
                errors.append(
                    ValidationIssue(
                        issue_type=ValidationIssueType.MISSING_REQUIRED_FIELD,
                        field_name=req_field,
                        severity="error",
                        message=f"Required field '{req_field}' is missing for {metadata.document_type.value}.",
                    )
                )

        # 2) Format & numeric checks
        if "invoice_date" in extraction.fields:
            inv_date_ef = extraction.fields["invoice_date"]
            if inv_date_ef.value is not None and _try_parse_date(inv_date_ef.value) is None:
                errors.append(
                    ValidationIssue(
                        issue_type=ValidationIssueType.INVALID_FORMAT,
                        field_name="invoice_date",
                        severity="error",
                        message=f"Invalid invoice_date format: '{inv_date_ef.value}'.",
                        evidence=inv_date_ef.source_reference,
                    )
                )

        if "currency" in extraction.fields:
            curr_ef = extraction.fields["currency"]
            if curr_ef.value is not None and not _CURRENCY_RE.match(str(curr_ef.value).strip().upper()):
                errors.append(
                    ValidationIssue(
                        issue_type=ValidationIssueType.INVALID_FORMAT,
                        field_name="currency",
                        severity="error",
                        message=f"Invalid currency code '{curr_ef.value}'; expected 3-letter ISO code.",
                        evidence=curr_ef.source_reference,
                    )
                )

        for num_field in ("total_value", "gross_weight", "net_weight", "total_volume_cbm", "quantity"):
            if num_field in extraction.fields:
                ef = extraction.fields[num_field]
                if ef.value is not None:
                    val = _try_parse_float(ef.value)
                    if val is None or val <= 0:
                        errors.append(
                            ValidationIssue(
                                issue_type=ValidationIssueType.INVALID_FORMAT,
                                field_name=num_field,
                                severity="error",
                                message=f"Field '{num_field}' must be a positive number; got '{ef.value}'.",
                                evidence=ef.source_reference,
                            )
                        )

        if "package_count" in extraction.fields:
            pkg_ef = extraction.fields["package_count"]
            if pkg_ef.value is not None:
                pkg_val = _try_parse_int(pkg_ef.value)
                if pkg_val is None or pkg_val <= 0:
                    errors.append(
                        ValidationIssue(
                            issue_type=ValidationIssueType.INVALID_FORMAT,
                            field_name="package_count",
                            severity="error",
                            message=f"Field 'package_count' must be a positive integer; got '{pkg_ef.value}'.",
                            evidence=pkg_ef.source_reference,
                        )
                    )

        # 3) Shipment cross-checks when LogisticsPlanResponse is available
        if shipment_plan is not None:
            analysis = shipment_plan.shipment_analysis

            if "gross_weight" in extraction.fields and analysis.total_weight_kg is not None:
                gw_ef = extraction.fields["gross_weight"]
                if gw_ef.value is not None:
                    doc_gw = _try_parse_float(gw_ef.value)
                    if doc_gw is not None and doc_gw > 0:
                        diff = abs(doc_gw - analysis.total_weight_kg)
                        allowed_diff = max(1.0, analysis.total_weight_kg * self.weight_tolerance_ratio)
                        if diff > allowed_diff:
                            errors.append(
                                ValidationIssue(
                                    issue_type=ValidationIssueType.SHIPMENT_DATA_MISMATCH,
                                    field_name="gross_weight",
                                    severity="error",
                                    message=(
                                        f"Document gross_weight ({doc_gw:g} kg) does not match shipment "
                                        f"total_weight_kg ({analysis.total_weight_kg:g} kg)."
                                    ),
                                    evidence=gw_ef.source_reference,
                                )
                            )

            if "package_count" in extraction.fields and analysis.package_count is not None:
                pc_ef = extraction.fields["package_count"]
                if pc_ef.value is not None:
                    doc_pc = _try_parse_int(pc_ef.value)
                    if doc_pc is not None and doc_pc != analysis.package_count:
                        errors.append(
                            ValidationIssue(
                                issue_type=ValidationIssueType.SHIPMENT_DATA_MISMATCH,
                                field_name="package_count",
                                severity="error",
                                message=(
                                    f"Document package_count ({doc_pc}) does not match shipment "
                                    f"package_count ({analysis.package_count})."
                                ),
                                evidence=pc_ef.source_reference,
                            )
                        )

            desc_field_name = (
                "goods_description"
                if "goods_description" in extraction.fields
                else "cargo_description"
            )
            if desc_field_name in extraction.fields and analysis.cargo_type:
                desc_ef = extraction.fields[desc_field_name]
                if desc_ef.value is not None and not _token_overlap(
                    str(desc_ef.value), analysis.cargo_type
                ):
                    warnings.append(
                        ValidationIssue(
                            issue_type=ValidationIssueType.SHIPMENT_DATA_MISMATCH,
                            field_name=desc_field_name,
                            severity="warning",
                            message=(
                                f"Document {desc_field_name} ('{desc_ef.value}') differs from shipment "
                                f"product_description ('{analysis.cargo_type}'); manual review recommended."
                            ),
                            evidence=desc_ef.source_reference,
                        )
                    )
                    review_required = True

        if errors:
            validation_status = DocumentValidationStatus.FAILED
            passed = False
        elif review_required or warnings:
            validation_status = DocumentValidationStatus.NEEDS_REVIEW
            passed = False
        else:
            validation_status = DocumentValidationStatus.PASSED
            passed = True

        return DocumentValidationResult(
            document_id=metadata.document_id,
            shipment_id=metadata.shipment_id,
            document_type=metadata.document_type,
            passed=passed,
            validation_status=validation_status,
            errors=errors,
            warnings=warnings,
            review_required=review_required,
            field_evidence=evidence,
            validated_at=datetime.now(timezone.utc),
        )

    @staticmethod
    def evaluate_missing_documents(
        requirements: Optional[ShipmentDocumentRequirementsRecord],
        documents: Iterable[DocumentMetadata],
    ) -> Tuple[List[DocumentType], List[ValidationIssue]]:
        """Evaluate missing documents ONLY when an explicit checklist policy exists."""
        if requirements is None:
            return [], []

        present_types = {
            doc.document_type
            for doc in documents
            if doc.processing_status
            not in {DocumentStatus.REJECTED, DocumentStatus.QUARANTINED, DocumentStatus.PROCESSING_FAILED}
        }
        missing = [
            req_type for req_type in requirements.required_document_types if req_type not in present_types
        ]
        issues = [
            ValidationIssue(
                issue_type=ValidationIssueType.POLICY_REQUIREMENT_MISSING,
                severity="error",
                message=(
                    f"Required document '{doc_type.value}' from shipment checklist is missing."
                ),
            )
            for doc_type in missing
        ]
        return missing, issues
