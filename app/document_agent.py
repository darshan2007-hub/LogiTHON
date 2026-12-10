"""Document Agent orchestrating classification, extraction, validation, and event publishing."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Optional

from app.data_loader import LogisticsDataLoader
from app.document_classifier import DocumentClassifier
from app.document_extractor import DocumentExtractionError, DocumentExtractor
from app.document_storage import (
    DocumentStorageBackend,
    LocalFilesystemDocumentStorage,
    StorageAccessError,
)
from app.document_validator import DocumentValidator
from app.event_service import DuplicateEventError, EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    DocumentClassificationResult,
    DocumentExtractionResult,
    DocumentMetadata,
    DocumentProcessResponse,
    DocumentStatus,
    DocumentType,
    DocumentValidationResult,
    DocumentValidationStatus,
    ExtractionStatus,
    MalwareScanStatus,
)


_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\s'\"]+")


def _sanitize_error_message(exc: Exception) -> str:
    """Return a concise, path-redacted error summary safe to persist in DocumentMetadata.last_error."""
    raw = _ABS_PATH_RE.sub("<redacted-path>", str(exc).strip())
    return raw[:500] or f"{type(exc).__name__}: Document processing failed."


class DocumentQuarantinedError(PermissionError):
    """Raised when attempting to process or download a quarantined document."""


class DocumentAgent:
    """Orchestrates document classification, extraction, validation, and safe event emission."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        storage: Optional[DocumentStorageBackend] = None,
        classifier: Optional[DocumentClassifier] = None,
        extractor: Optional[DocumentExtractor] = None,
        validator: Optional[DocumentValidator] = None,
        event_service: Optional[EventService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.storage = storage or LocalFilesystemDocumentStorage()
        self.classifier = classifier or DocumentClassifier()
        self.extractor = extractor or DocumentExtractor()
        self.validator = validator or DocumentValidator()
        self.event_service = event_service or EventService(data_loader=self.data_loader)

    def _publish_document_event(
        self,
        *,
        shipment_id: str,
        event_type: AgentEventType,
        idempotency_key: str,
        summary: str,
        document_id: Optional[str] = None,
        document_type: Optional[DocumentType] = None,
        status_value: Optional[str] = None,
        details: Optional[dict] = None,
        target_agent: Optional[AgentName] = None,
    ) -> Optional[str]:
        """Publish a sanitized Document Agent event without raw text, addresses, or paths."""
        safe_details = dict(details or {})
        if document_id is not None:
            safe_details.setdefault("document_id", document_id)
        if document_type is not None:
            safe_details.setdefault("document_type", document_type.value)

        event = self.event_service.publish_event(
            AgentEventCreateRequest(
                shipment_id=shipment_id,
                event_type=event_type,
                source_agent=AgentName.DOCUMENT_AGENT,
                target_agent=target_agent,
                idempotency_key=idempotency_key,
                payload=AgentEventPayload(
                    summary=summary,
                    data_source="system",
                    related_record_id=document_id or shipment_id,
                    status=status_value,
                    details=safe_details,
                ),
            ),
            authenticated_source_agent=AgentName.DOCUMENT_AGENT,
        )
        return event.event_id

    def check_missing_documents(self, shipment_id: str) -> List[DocumentType]:
        """Publish DOCUMENT_MISSING ONLY when an explicit checklist exists for shipment_id."""
        requirements = self.data_loader.get_document_requirements(shipment_id)
        if requirements is None:
            return []

        docs = self.data_loader.list_documents(shipment_id)
        missing, _issues = self.validator.evaluate_missing_documents(requirements, docs)
        for missing_type in missing:
            self._publish_document_event(
                shipment_id=shipment_id,
                event_type=AgentEventType.DOCUMENT_MISSING,
                idempotency_key=f"doc-missing:{shipment_id}:{missing_type.value}",
                summary=f"Required document '{missing_type.value}' is missing for shipment {shipment_id}.",
                document_type=missing_type,
                status_value="missing",
                details={"missing_document_type": missing_type.value},
            )
        return missing

    def process_document(
        self,
        document_id: str,
        *,
        force_reprocess: bool = False,
    ) -> DocumentProcessResponse:
        """Run classify -> extract -> validate -> persist -> publish event for document_id."""
        doc = self.data_loader.get_document(document_id)
        if (
            doc.processing_status == DocumentStatus.QUARANTINED
            or doc.malware_scan_status == MalwareScanStatus.QUARANTINED
        ):
            raise DocumentQuarantinedError(
                f"Document '{document_id}' is quarantined and cannot be processed."
            )

        terminal_processed = {
            DocumentStatus.VALIDATION_PASSED,
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.VALIDATION_FAILED,
            DocumentStatus.REJECTED,
        }
        if doc.processing_status in terminal_processed and not force_reprocess:
            existing_ext: Optional[DocumentExtractionResult] = None
            existing_val: Optional[DocumentValidationResult] = None
            try:
                existing_ext = self.data_loader.get_document_extraction(document_id)
            except Exception:
                pass
            try:
                existing_val = self.data_loader.get_document_validation(document_id)
            except Exception:
                pass
            return DocumentProcessResponse(
                document=doc,
                extraction=existing_ext,
                validation=existing_val,
                published_event_ids=[],
                warnings=["Returned previously completed document processing result (idempotent)."],
            )

        now = datetime.now(timezone.utc)
        processing_doc, claimed_new = self.data_loader.claim_document_for_processing(
            document_id,
            force_reprocess=force_reprocess,
            now=now,
        )
        if not claimed_new:
            existing_ext2: Optional[DocumentExtractionResult] = None
            existing_val2: Optional[DocumentValidationResult] = None
            try:
                existing_ext2 = self.data_loader.get_document_extraction(document_id)
            except Exception:
                pass
            try:
                existing_val2 = self.data_loader.get_document_validation(document_id)
            except Exception:
                pass
            return DocumentProcessResponse(
                document=processing_doc,
                extraction=existing_ext2,
                validation=existing_val2,
                published_event_ids=[],
                warnings=["Returned concurrent/existing document processing state (idempotent claim)."],
            )

        published_event_ids: List[str] = []
        try:
            storage_key = self.data_loader.get_document_storage_key(document_id)
            raw_bytes = self.storage.read_bytes(storage_key)
            raw_content = self.extractor.read_raw_content(
                raw_bytes, file_format=processing_doc.file_format
            )

            classification: DocumentClassificationResult = self.classifier.classify(
                filename=processing_doc.original_filename,
                extracted_text=raw_content.full_text,
            )

            classified_doc = processing_doc.model_copy(
                update={
                    "document_type": classification.document_type,
                    "custom_document_type_label": classification.custom_document_type_label,
                    "classification_confidence": classification.confidence,
                    "classification_method": classification.classification_method,
                    "review_required": classification.review_required,
                    "updated_at": datetime.now(timezone.utc),
                }
            )

            extraction = self.extractor.extract_fields(
                document_id=document_id,
                shipment_id=classified_doc.shipment_id,
                document_type=classification.document_type,
                raw_content=raw_content,
            )
            self.data_loader.save_document_extraction(extraction)

            shipment_plan = self.data_loader.get_plan(classified_doc.shipment_id)
            validation = self.validator.validate(
                metadata=classified_doc,
                extraction=extraction,
                shipment_plan=shipment_plan,
            )
            self.data_loader.save_document_validation(validation)

            if validation.validation_status == DocumentValidationStatus.FAILED:
                final_status = DocumentStatus.VALIDATION_FAILED
                outcome_event = AgentEventType.DOCUMENT_VALIDATION_FAILED
            elif (
                validation.review_required
                or validation.validation_status == DocumentValidationStatus.NEEDS_REVIEW
                or classification.review_required
            ):
                final_status = DocumentStatus.NEEDS_REVIEW
                outcome_event = AgentEventType.DOCUMENT_NEEDS_REVIEW
            else:
                final_status = DocumentStatus.VALIDATION_PASSED
                outcome_event = AgentEventType.DOCUMENT_VALIDATION_PASSED

            final_doc = classified_doc.model_copy(
                update={
                    "processing_status": final_status,
                    "extraction_status": extraction.extraction_status,
                    "validation_status": validation.validation_status,
                    "review_required": validation.review_required or classification.review_required,
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            saved_doc = self.data_loader.save_document(final_doc)

            outcome_key = f"doc:{document_id}:outcome:{outcome_event.value}"
            try:
                evt_id = self._publish_document_event(
                    shipment_id=saved_doc.shipment_id,
                    event_type=outcome_event,
                    idempotency_key=outcome_key,
                    summary=(
                        f"Document {document_id} ({saved_doc.document_type.value}) finished with "
                        f"status='{final_status.value}' (errors={len(validation.errors)}, "
                        f"warnings={len(validation.warnings)})."
                    ),
                    document_id=document_id,
                    document_type=saved_doc.document_type,
                    status_value=final_status.value,
                    details={
                        "validation_passed": validation.passed,
                        "error_count": len(validation.errors),
                        "warning_count": len(validation.warnings),
                        "review_required": saved_doc.review_required,
                    },
                )
            except DuplicateEventError:
                if not force_reprocess:
                    raise
                evt_id = self._publish_document_event(
                    shipment_id=saved_doc.shipment_id,
                    event_type=outcome_event,
                    idempotency_key=f"{outcome_key}:attempt:{saved_doc.processing_attempts}",
                    summary=(
                        f"Document {document_id} ({saved_doc.document_type.value}) reprocessed with "
                        f"status='{final_status.value}' (errors={len(validation.errors)}, "
                        f"warnings={len(validation.warnings)})."
                    ),
                    document_id=document_id,
                    document_type=saved_doc.document_type,
                    status_value=final_status.value,
                    details={
                        "validation_passed": validation.passed,
                        "error_count": len(validation.errors),
                        "warning_count": len(validation.warnings),
                        "review_required": saved_doc.review_required,
                    },
                )
            if evt_id:
                published_event_ids.append(evt_id)

            # Re-evaluate explicit checklist if configured for this shipment
            self.check_missing_documents(saved_doc.shipment_id)

            return DocumentProcessResponse(
                document=saved_doc,
                classification=classification,
                extraction=extraction,
                validation=validation,
                published_event_ids=published_event_ids,
                warnings=list(extraction.warnings),
            )

        except (DocumentExtractionError, StorageAccessError, Exception) as exc:
            safe_error = _sanitize_error_message(exc)
            failed_doc = processing_doc.model_copy(
                update={
                    "processing_status": DocumentStatus.PROCESSING_FAILED,
                    "extraction_status": ExtractionStatus.FAILED,
                    "validation_status": DocumentValidationStatus.FAILED,
                    "review_required": True,
                    "last_error": safe_error,
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            saved_failed = self.data_loader.save_document(failed_doc)
            try:
                evt_id = self._publish_document_event(
                    shipment_id=saved_failed.shipment_id,
                    event_type=AgentEventType.DOCUMENT_PROCESSING_FAILED,
                    idempotency_key=f"doc:{document_id}:outcome:DOCUMENT_PROCESSING_FAILED",
                    summary=f"Document {document_id} processing failed safely.",
                    document_id=document_id,
                    document_type=saved_failed.document_type,
                    status_value=DocumentStatus.PROCESSING_FAILED.value,
                    details={"failure_reason": type(exc).__name__},
                )
            except DuplicateEventError:
                evt_id = self._publish_document_event(
                    shipment_id=saved_failed.shipment_id,
                    event_type=AgentEventType.DOCUMENT_PROCESSING_FAILED,
                    idempotency_key=f"doc:{document_id}:outcome:DOCUMENT_PROCESSING_FAILED:attempt:{saved_failed.processing_attempts}",
                    summary=f"Document {document_id} reprocessing failed safely.",
                    document_id=document_id,
                    document_type=saved_failed.document_type,
                    status_value=DocumentStatus.PROCESSING_FAILED.value,
                    details={"failure_reason": type(exc).__name__},
                )
            if evt_id:
                published_event_ids.append(evt_id)

            return DocumentProcessResponse(
                document=saved_failed,
                published_event_ids=published_event_ids,
                warnings=[safe_error],
            )
