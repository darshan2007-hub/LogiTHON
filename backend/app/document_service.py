"""Service layer for document uploads, retrieval, requirements checklists, and human review."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.document_agent import DocumentAgent, DocumentQuarantinedError
from app.document_storage import (
    DocumentStorageBackend,
    DocumentStorageConfig,
    DocumentValidationError,
    LocalFilesystemDocumentStorage,
    MalwareScanner,
    NoOpMalwareScanner,
    S3DocumentStorage,
    StorageAccessError,
    build_document_storage_from_env,
    validate_presign_metadata,
    validate_uploaded_file,
)
from app.document_validator import DocumentValidator
from app.event_service import EventService
from app.schemas import (
    ActivityAction,
    ActivityLogRecord,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    DocumentExtractionResult,
    DocumentListResponse,
    DocumentMetadata,
    DocumentProcessResponse,
    DocumentReviewHistoryRecord,
    DocumentReviewRequest,
    DocumentStatus,
    DocumentType,
    DocumentValidationResult,
    DocumentValidationStatus,
    DocumentVersionHistoryResponse,
    LogisticsPlanResponse,
    MalwareScanStatus,
    ShipmentDocumentRequirementsRecord,
    ShipmentDocumentRequirementsRequest,
)


class DocumentReviewStateError(ValueError):
    """Raised when a document review targets missing extraction data or unknown fields."""


class DocumentService:
    """High-level coordinator for Document Agent API operations and persistence."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        storage: Optional[DocumentStorageBackend] = None,
        storage_config: Optional[DocumentStorageConfig] = None,
        malware_scanner: Optional[MalwareScanner] = None,
        document_agent: Optional[DocumentAgent] = None,
        event_service: Optional[EventService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.storage_config = storage_config or DocumentStorageConfig.from_env()
        self.storage = storage or build_document_storage_from_env(self.storage_config)
        self.malware_scanner = malware_scanner or NoOpMalwareScanner()
        self.event_service = event_service or EventService(data_loader=self.data_loader)
        self.document_agent = document_agent or DocumentAgent(
            data_loader=self.data_loader,
            storage=self.storage,
            event_service=self.event_service,
        )
        self.validator = self.document_agent.validator

    def _require_shipment(self, shipment_id: str) -> LogisticsPlanResponse:
        plan = self.data_loader.get_plan(shipment_id)
        if plan is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )
        return plan

    def _log_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        action: ActivityAction,
        description: str,
        related_record_id: Optional[str] = None,
    ) -> ActivityLogRecord:
        event = ActivityLogRecord(
            activity_id=f"ACT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=description,
            related_record_id=related_record_id,
            timestamp=datetime.now(timezone.utc),
        )
        return self.data_loader.save_activity(event)

    def upload_document(
        self,
        *,
        shipment_id: str,
        filename: Optional[str],
        content_type: Optional[str],
        data: bytes,
        uploaded_by: str,
        auto_process: bool = False,
        replaces_document_id: Optional[str] = None,
    ) -> Tuple[DocumentMetadata, Optional[DocumentProcessResponse]]:
        """Validate, scan, store bytes securely, persist metadata, and emit DOCUMENT_UPLOADED."""
        self._require_shipment(shipment_id)
        prev_doc: Optional[DocumentMetadata] = None
        version_number = 1
        version_group_id: Optional[str] = None
        if replaces_document_id:
            prev_doc = self.data_loader.get_document(replaces_document_id)
            if prev_doc.shipment_id != shipment_id:
                raise DocumentValidationError(
                    f"Document '{replaces_document_id}' does not belong to shipment '{shipment_id}'."
                )
            version_group_id = prev_doc.version_group_id or prev_doc.document_id
            existing_versions = [
                d.version
                for d in self.data_loader.list_documents(shipment_id)
                if (d.version_group_id or d.document_id) == version_group_id
            ]
            version_number = max(existing_versions, default=prev_doc.version) + 1

        validated = validate_uploaded_file(
            filename=filename,
            content_type=content_type,
            data=data,
            shipment_id=shipment_id,
            config=self.storage_config,
        )

        scan_status, scan_detail = self.malware_scanner.scan(
            data,
            filename=validated.safe_original_filename,
            mime_type=validated.canonical_mime_type,
        )

        self.storage.save_bytes(validated.storage_key, data)
        try:
            now = datetime.now(timezone.utc)
            doc_id = f"DOC-{uuid.uuid4().hex[:12].upper()}"
            if not version_group_id:
                version_group_id = doc_id
            initial_status = (
                DocumentStatus.QUARANTINED
                if scan_status == MalwareScanStatus.QUARANTINED
                else DocumentStatus.UPLOADED
            )

            metadata = DocumentMetadata(
                document_id=doc_id,
                shipment_id=shipment_id,
                original_filename=validated.safe_original_filename,
                document_type=prev_doc.document_type if prev_doc else DocumentType.OTHER,
                file_format=validated.file_format,
                mime_type=validated.canonical_mime_type,
                file_size=validated.file_size,
                checksum_sha256=validated.checksum_sha256,
                upload_timestamp=now,
                uploaded_by=uploaded_by,
                processing_status=initial_status,
                malware_scan_status=scan_status,
                malware_scan_detail=scan_detail,
                review_required=(scan_status == MalwareScanStatus.QUARANTINED),
                version=version_number,
                version_group_id=version_group_id,
                previous_version_id=prev_doc.document_id if prev_doc else None,
                created_at=now,
                updated_at=now,
            )
            saved = self.data_loader.save_document(metadata, storage_key=validated.storage_key)

            self._log_activity(
                shipment_id=shipment_id,
                actor_id=uploaded_by,
                action=ActivityAction.DOCUMENT_UPLOADED,
                description=(
                    f"Uploaded document '{saved.original_filename}' ({saved.document_id}, "
                    f"status='{saved.processing_status.value}')."
                ),
                related_record_id=saved.document_id,
            )

            self.event_service.publish_event(
                AgentEventCreateRequest(
                    shipment_id=shipment_id,
                    event_type=AgentEventType.DOCUMENT_UPLOADED,
                    source_agent=AgentName.DOCUMENT_AGENT,
                    idempotency_key=f"doc:{saved.document_id}:uploaded",
                    payload=AgentEventPayload(
                        summary=f"Document {saved.document_id} uploaded for shipment {shipment_id}.",
                        data_source="system",
                        related_record_id=saved.document_id,
                        status=saved.processing_status.value,
                        details={
                            "document_id": saved.document_id,
                            "file_format": saved.file_format,
                            "malware_scan_status": saved.malware_scan_status.value,
                        },
                    ),
                ),
                authenticated_source_agent=AgentName.DOCUMENT_AGENT,
            )
        except Exception:
            try:
                self.storage.delete(validated.storage_key)
            except Exception:
                pass
            raise

        if auto_process and initial_status != DocumentStatus.QUARANTINED:
            process_res = self.document_agent.process_document(saved.document_id)
            return process_res.document, process_res

        return saved, None

    def list_shipment_documents(self, shipment_id: str) -> DocumentListResponse:
        self._require_shipment(shipment_id)
        docs = self.data_loader.list_documents(shipment_id)
        return DocumentListResponse(shipment_id=shipment_id, count=len(docs), documents=docs)

    def upload_corrected_version(
        self,
        *,
        document_id: str,
        filename: Optional[str],
        content_type: Optional[str],
        data: bytes,
        uploaded_by: str,
        auto_process: bool = True,
    ) -> Tuple[DocumentMetadata, Optional[DocumentProcessResponse]]:
        """Upload a corrected file creating a new version linked to document_id."""
        existing = self.data_loader.get_document(document_id)
        return self.upload_document(
            shipment_id=existing.shipment_id,
            filename=filename,
            content_type=content_type,
            data=data,
            uploaded_by=uploaded_by,
            auto_process=auto_process,
            replaces_document_id=document_id,
        )

    def get_version_history(self, document_id: str) -> DocumentVersionHistoryResponse:
        """Return all versions belonging to the logical document group (newest first)."""
        doc = self.data_loader.get_document(document_id)
        group_id = doc.version_group_id or doc.document_id
        all_docs = self.data_loader.list_documents(doc.shipment_id)
        versions = [
            d
            for d in all_docs
            if (d.version_group_id or d.document_id) == group_id or d.document_id == doc.document_id
        ]
        versions.sort(key=lambda d: (d.version, d.upload_timestamp), reverse=True)
        return DocumentVersionHistoryResponse(
            document_id=document_id,
            shipment_id=doc.shipment_id,
            versions=versions,
        )

    def get_document(self, document_id: str) -> DocumentMetadata:
        return self.data_loader.get_document(document_id)

    def get_extraction(self, document_id: str) -> DocumentExtractionResult:
        self.data_loader.get_document(document_id)
        return self.data_loader.get_document_extraction(document_id)

    def get_validation(self, document_id: str) -> DocumentValidationResult:
        self.data_loader.get_document(document_id)
        return self.data_loader.get_document_validation(document_id)

    def process_document(
        self, document_id: str, *, force_reprocess: bool = False
    ) -> DocumentProcessResponse:
        return self.document_agent.process_document(document_id, force_reprocess=force_reprocess)

    def download_document(self, document_id: str) -> Tuple[DocumentMetadata, bytes]:
        metadata = self.data_loader.get_document(document_id)
        if (
            metadata.processing_status == DocumentStatus.QUARANTINED
            or metadata.malware_scan_status == MalwareScanStatus.QUARANTINED
        ):
            raise DocumentQuarantinedError(
                f"Document '{document_id}' is quarantined and cannot be downloaded."
            )
        storage_key = self.data_loader.get_document_storage_key(document_id)
        raw_bytes = self.storage.read_bytes(storage_key)
        return metadata, raw_bytes

    def presign_upload(
        self,
        *,
        shipment_id: str,
        filename: str,
        content_type: str,
        file_size: int,
        replaces_document_id: Optional[str] = None,
    ) -> dict:
        """Validate metadata and return a short-lived S3 presigned PUT URL."""
        self._require_shipment(shipment_id)
        if replaces_document_id:
            prev_doc = self.data_loader.get_document(replaces_document_id)
            if prev_doc.shipment_id != shipment_id:
                raise DocumentValidationError(
                    f"Document '{replaces_document_id}' does not belong to shipment '{shipment_id}'."
                )
        if not isinstance(self.storage, S3DocumentStorage):
            raise StorageAccessError(
                "Presigned S3 upload URLs require DOCUMENT_STORAGE_BACKEND=s3."
            )
        validated = validate_presign_metadata(
            filename=filename,
            content_type=content_type,
            file_size=file_size,
            shipment_id=shipment_id,
            config=self.storage_config,
        )
        upload_url, ttl = self.storage.create_presigned_upload_url(
            validated.storage_key,
            content_type=validated.canonical_mime_type,
        )
        return {
            "upload_url": upload_url,
            "object_key": validated.storage_key,
            "method": "PUT",
            "headers": {
                "Content-Type": validated.canonical_mime_type,
                "x-amz-server-side-encryption": self.storage.sse_mode,
            },
            "expires_in_seconds": ttl,
            "canonical_mime_type": validated.canonical_mime_type,
            "safe_filename": validated.safe_original_filename,
        }

    def confirm_s3_upload(
        self,
        *,
        shipment_id: str,
        object_key: str,
        filename: str,
        content_type: str,
        file_size: int,
        document_type: DocumentType = DocumentType.OTHER,
        uploaded_by: str,
        auto_process: bool = True,
        replaces_document_id: Optional[str] = None,
    ) -> Tuple[DocumentMetadata, Optional[DocumentProcessResponse]]:
        """Verify S3 object exists and is valid, save PostgreSQL metadata, and emit event."""
        self._require_shipment(shipment_id)
        if not isinstance(self.storage, S3DocumentStorage):
            raise StorageAccessError(
                "Confirming S3 uploads requires DOCUMENT_STORAGE_BACKEND=s3."
            )

        safe_shipment = re.sub(r"[^A-Za-z0-9_-]+", "_", shipment_id.strip()) or "shipment"
        normalized_key = object_key.replace("\\", "/").lstrip("/")
        if not normalized_key.startswith(f"shipments/{safe_shipment}/"):
            raise DocumentValidationError("S3 object key does not belong to this shipment.")

        prev_doc: Optional[DocumentMetadata] = None
        version_number = 1
        version_group_id: Optional[str] = None
        if replaces_document_id:
            prev_doc = self.data_loader.get_document(replaces_document_id)
            if prev_doc.shipment_id != shipment_id:
                raise DocumentValidationError(
                    f"Document '{replaces_document_id}' does not belong to shipment '{shipment_id}'."
                )
            version_group_id = prev_doc.version_group_id or prev_doc.document_id
            existing_versions = [
                d.version
                for d in self.data_loader.list_documents(shipment_id)
                if (d.version_group_id or d.document_id) == version_group_id
            ]
            version_number = max(existing_versions, default=prev_doc.version) + 1

        # Verify S3 object actually exists before inspecting/registering
        head = self.storage.head_object(normalized_key)
        raw_bytes = self.storage.read_bytes(normalized_key)

        try:
            validated = validate_uploaded_file(
                filename=filename,
                content_type=content_type,
                data=raw_bytes,
                shipment_id=shipment_id,
                config=self.storage_config,
            )
            scan_status, scan_detail = self.malware_scanner.scan(
                raw_bytes,
                filename=validated.safe_original_filename,
                mime_type=validated.canonical_mime_type,
            )
        except Exception:
            try:
                self.storage.delete(normalized_key)
            except Exception:
                pass
            raise

        now = datetime.now(timezone.utc)
        doc_id = f"DOC-{uuid.uuid4().hex[:12].upper()}"
        if not version_group_id:
            version_group_id = doc_id
        initial_status = (
            DocumentStatus.QUARANTINED
            if scan_status == MalwareScanStatus.QUARANTINED
            else DocumentStatus.UPLOADED
        )
        effective_doc_type = (
            prev_doc.document_type
            if prev_doc is not None and document_type == DocumentType.OTHER
            else document_type
        )
        metadata = DocumentMetadata(
            document_id=doc_id,
            shipment_id=shipment_id,
            original_filename=validated.safe_original_filename,
            document_type=effective_doc_type,
            file_format=validated.file_format,
            mime_type=validated.canonical_mime_type,
            file_size=head.get("content_length") or validated.file_size,
            checksum_sha256=validated.checksum_sha256,
            upload_timestamp=now,
            uploaded_by=uploaded_by,
            processing_status=initial_status,
            malware_scan_status=scan_status,
            malware_scan_detail=scan_detail,
            review_required=(scan_status == MalwareScanStatus.QUARANTINED),
            version=version_number,
            version_group_id=version_group_id,
            previous_version_id=prev_doc.document_id if prev_doc else None,
            created_at=now,
            updated_at=now,
        )
        saved = self.data_loader.save_document(metadata, storage_key=normalized_key)

        self._log_activity(
            shipment_id=shipment_id,
            actor_id=uploaded_by,
            action=ActivityAction.DOCUMENT_UPLOADED,
            description=(
                f"Uploaded S3 document '{saved.original_filename}' ({saved.document_id}, "
                f"v{saved.version})."
            ),
            related_record_id=saved.document_id,
        )
        self.event_service.publish_event(
            AgentEventCreateRequest(
                shipment_id=shipment_id,
                event_type=AgentEventType.DOCUMENT_UPLOADED,
                source_agent=AgentName.DOCUMENT_AGENT,
                idempotency_key=f"doc:{saved.document_id}:uploaded",
                payload=AgentEventPayload(
                    summary=f"Document {saved.document_id} uploaded to S3 for shipment {shipment_id}.",
                    data_source="system",
                    related_record_id=saved.document_id,
                    status=saved.processing_status.value,
                    details={
                        "document_id": saved.document_id,
                        "file_format": saved.file_format,
                        "malware_scan_status": saved.malware_scan_status.value,
                        "storage_backend": "s3",
                    },
                ),
            ),
            authenticated_source_agent=AgentName.DOCUMENT_AGENT,
        )

        if auto_process and initial_status != DocumentStatus.QUARANTINED:
            process_res = self.document_agent.process_document(saved.document_id)
            return process_res.document, process_res

        return saved, None

    def get_presigned_download_url(self, document_id: str) -> Tuple[DocumentMetadata, str, int]:
        """Return a short-lived S3 presigned GET URL (or local API fallback path)."""
        metadata = self.data_loader.get_document(document_id)
        if (
            metadata.processing_status == DocumentStatus.QUARANTINED
            or metadata.malware_scan_status == MalwareScanStatus.QUARANTINED
        ):
            raise DocumentQuarantinedError(
                f"Document '{document_id}' is quarantined and cannot be downloaded."
            )
        storage_key = self.data_loader.get_document_storage_key(document_id)
        if isinstance(self.storage, S3DocumentStorage):
            url, ttl = self.storage.create_presigned_download_url(
                storage_key,
                filename=metadata.original_filename,
                content_type=metadata.mime_type,
            )
            return metadata, url, ttl
        return metadata, f"/api/v1/documents/{document_id}/download", 0

    def delete_document(self, document_id: str, *, actor_id: str) -> DocumentMetadata:
        """Delete document object from storage and remove metadata from database."""
        metadata = self.data_loader.get_document(document_id)
        storage_key = self.data_loader.get_document_storage_key(document_id)
        self.storage.delete(storage_key)
        self.data_loader.delete_document(document_id)
        self._log_activity(
            shipment_id=metadata.shipment_id,
            actor_id=actor_id,
            action=ActivityAction.DOCUMENT_UPLOADED,
            description=f"Deleted document '{metadata.original_filename}' ({document_id}).",
            related_record_id=document_id,
        )
        return metadata

    def configure_requirements(
        self,
        shipment_id: str,
        request: ShipmentDocumentRequirementsRequest,
        *,
        actor_id: str,
    ) -> ShipmentDocumentRequirementsRecord:
        self._require_shipment(shipment_id)
        existing = self.data_loader.get_document_requirements(shipment_id)
        now = datetime.now(timezone.utc)

        deduped_types = []
        for dt in request.required_document_types:
            if dt not in deduped_types:
                deduped_types.append(dt)

        docs = self.data_loader.list_documents(shipment_id)
        temp_record = ShipmentDocumentRequirementsRecord(
            shipment_id=shipment_id,
            required_document_types=deduped_types,
            missing_document_types=[],
            configured_by=actor_id,
            notes=request.notes,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        missing, _ = DocumentValidator.evaluate_missing_documents(temp_record, docs)
        saved = self.data_loader.save_document_requirements(
            temp_record.model_copy(update={"missing_document_types": missing})
        )

        self._log_activity(
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=ActivityAction.DOCUMENT_REQUIREMENTS_UPDATED,
            description=(
                f"Configured expected document checklist: {[dt.value for dt in deduped_types]}."
            ),
            related_record_id=shipment_id,
        )
        self.document_agent.check_missing_documents(shipment_id)
        return saved

    def get_requirements(self, shipment_id: str) -> ShipmentDocumentRequirementsRecord:
        self._require_shipment(shipment_id)
        record = self.data_loader.get_document_requirements(shipment_id)
        if record is None:
            raise RecordNotFoundError(
                f"No document checklist configured for shipment '{shipment_id}'."
            )
        docs = self.data_loader.list_documents(shipment_id)
        missing, _ = DocumentValidator.evaluate_missing_documents(record, docs)
        return record.model_copy(update={"missing_document_types": missing})

    def review_document(
        self,
        document_id: str,
        request: DocumentReviewRequest,
        *,
        reviewer_id: str,
    ) -> DocumentProcessResponse:
        """Apply human field confirmations/corrections, re-validate, and record audit trail."""
        doc = self.data_loader.get_document(document_id)
        if doc.processing_status == DocumentStatus.QUARANTINED:
            raise DocumentQuarantinedError(
                f"Document '{document_id}' is quarantined and cannot be reviewed."
            )
        if doc.processing_status == DocumentStatus.PROCESSING_FAILED:
            raise DocumentReviewStateError(
                f"Document '{document_id}' is in 'processing_failed' state and must succeed processing before review."
            )

        try:
            extraction = self.data_loader.get_document_extraction(document_id)
        except RecordNotFoundError as exc:
            raise DocumentReviewStateError(
                f"Document '{document_id}' must be processed before reviewing extracted fields."
            ) from exc

        updated_fields = dict(extraction.fields)
        for item in request.decisions:
            if item.field_name not in updated_fields:
                raise DocumentReviewStateError(
                    f"Unknown field '{item.field_name}' for document type '{doc.document_type.value}'."
                )
            ef = updated_fields[item.field_name]
            if item.action == "confirmed":
                updated_fields[item.field_name] = ef.model_copy(
                    update={
                        "confidence": 1.0 if ef.value is not None else ef.confidence,
                        "review_required": False,
                        "reviewed_by": reviewer_id,
                        "review_status": "confirmed",
                    }
                )
            else:
                updated_fields[item.field_name] = ef.model_copy(
                    update={
                        "original_extracted_value": (
                            ef.original_extracted_value
                            if ef.original_extracted_value is not None
                            else ef.value
                        ),
                        "value": item.corrected_value,
                        "confidence": 1.0,
                        "review_required": False,
                        "reviewed_by": reviewer_id,
                        "review_status": "corrected",
                    }
                )

        now = datetime.now(timezone.utc)
        saved_extraction = self.data_loader.save_document_extraction(
            extraction.model_copy(update={"fields": updated_fields})
        )

        shipment_plan = self.data_loader.get_plan(doc.shipment_id)
        # Preserve classification uncertainty unless all unconfirmed/low-confidence flags were resolved
        review_meta = doc
        if request.overall_approval == "approved" and doc.document_type.value != "OTHER":
            review_meta = doc.model_copy(update={"review_required": False})
        validation = self.validator.validate(
            metadata=review_meta,
            extraction=saved_extraction,
            shipment_plan=shipment_plan,
        )

        if request.overall_approval == "rejected":
            final_doc_status = DocumentStatus.REJECTED
            validation = validation.model_copy(
                update={"passed": False, "validation_status": DocumentValidationStatus.FAILED}
            )
        elif (
            request.overall_approval == "approved"
            and validation.passed
            and doc.document_type.value != "OTHER"
        ):
            final_doc_status = DocumentStatus.VALIDATION_PASSED
            validation = validation.model_copy(
                update={
                    "validation_status": DocumentValidationStatus.PASSED,
                    "review_required": False,
                }
            )
        elif validation.validation_status == DocumentValidationStatus.FAILED:
            final_doc_status = DocumentStatus.VALIDATION_FAILED
        elif validation.review_required or validation.validation_status == DocumentValidationStatus.NEEDS_REVIEW:
            final_doc_status = DocumentStatus.NEEDS_REVIEW
        else:
            final_doc_status = DocumentStatus.VALIDATION_PASSED

        saved_validation = self.data_loader.save_document_validation(validation)
        saved_doc = self.data_loader.save_document(
            doc.model_copy(
                update={
                    "processing_status": final_doc_status,
                    "validation_status": saved_validation.validation_status,
                    "review_required": saved_validation.review_required,
                    "updated_at": now,
                }
            )
        )

        review_record = DocumentReviewHistoryRecord(
            review_id=f"REV-{uuid.uuid4().hex[:12].upper()}",
            document_id=document_id,
            shipment_id=saved_doc.shipment_id,
            reviewed_by=reviewer_id,
            decisions=list(request.decisions),
            overall_approval=request.overall_approval,
            review_note=request.review_note,
            reviewed_at=now,
        )
        self.data_loader.save_document_review(review_record)

        changed_names = [d.field_name for d in request.decisions]
        self._log_activity(
            shipment_id=saved_doc.shipment_id,
            actor_id=reviewer_id,
            action=ActivityAction.DOCUMENT_REVIEWED,
            description=(
                f"Reviewed document {document_id} (fields={changed_names}, "
                f"approval={request.overall_approval}, status='{final_doc_status.value}')."
            ),
            related_record_id=review_record.review_id,
        )

        return DocumentProcessResponse(
            document=saved_doc,
            extraction=saved_extraction,
            validation=saved_validation,
        )
