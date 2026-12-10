"""Deterministic evidence-backed blocker detection across documents, tasks, collaborations, and shipment plans."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.document_service import DocumentService
from app.document_validator import DocumentValidator
from app.schemas import (
    BlockerCandidate,
    BlockerCategory,
    BlockerDetectionResult,
    BlockerEvidence,
    BlockerRiskNature,
    CollaborationStatus,
    DocumentStatus,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentTaskRecord,
    TaskStatus,
    ValidationIssueType,
)


class BlockerDetectionConfig(BaseModel):
    """Configurable thresholds for deterministic blocker detection (never fabricates requirements)."""

    model_config = ConfigDict(extra="forbid")

    pending_invitation_threshold_hours: float = Field(default=48.0, ge=0.0, le=8760.0)
    stakeholder_response_threshold_hours: float = Field(default=48.0, ge=0.0, le=8760.0)
    imminent_ready_days_threshold: int = Field(default=3, ge=0, le=90)
    required_partner_roles: List[PartnerServiceType] = Field(default_factory=list)

    @classmethod
    def from_env(cls) -> "BlockerDetectionConfig":
        raw_roles = os.getenv("BLOCKER_REQUIRED_PARTNER_ROLES", "").strip()
        roles: List[PartnerServiceType] = []
        if raw_roles:
            for item in raw_roles.split(","):
                cleaned = item.strip()
                if cleaned:
                    try:
                        roles.append(PartnerServiceType(cleaned))
                    except ValueError:
                        continue

        def _safe_float(name: str, default: float) -> float:
            try:
                return float(os.getenv(name, str(default)))
            except (TypeError, ValueError):
                return default

        def _safe_int(name: str, default: int) -> int:
            try:
                return int(os.getenv(name, str(default)))
            except (TypeError, ValueError):
                return default

        return cls(
            pending_invitation_threshold_hours=_safe_float("BLOCKER_PENDING_INVITATION_HOURS", 48.0),
            stakeholder_response_threshold_hours=_safe_float("BLOCKER_STAKEHOLDER_THRESHOLD_HOURS", 48.0),
            imminent_ready_days_threshold=_safe_int("BLOCKER_IMMINENT_DAYS", 3),
            required_partner_roles=roles,
        )


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _infer_task_category_and_role(task: ShipmentTaskRecord) -> tuple[BlockerCategory, str]:
    blob = " ".join(
        part for part in (task.category or "", task.title, task.description or "") if part
    ).lower()
    if any(kw in blob for kw in ("customs", "clearance", "certificate of origin", "coo", "hs code", "duty")):
        return BlockerCategory.CUSTOMS_BLOCKER, "customs_broker"
    if any(kw in blob for kw in ("transport", "pickup", "truck", "haulage", "delivery", "dispatch")):
        return BlockerCategory.TRANSPORT_BLOCKER, "transporter"
    if any(kw in blob for kw in ("document", "invoice", "packing list", "bill of lading", "waybill")):
        return BlockerCategory.DOCUMENT_BLOCKER, "exporter"
    return BlockerCategory.STAKEHOLDER_BLOCKER, "stakeholder"


class BlockerDetector:
    """Inspects persisted documents, tasks, collaborations, and shipment plans for blockers."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        document_service: Optional[DocumentService] = None,
        collaboration_service: Optional[CollaborationService] = None,
        config: Optional[BlockerDetectionConfig] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.document_service = document_service
        self.collaboration_service = collaboration_service
        self.config = config or BlockerDetectionConfig.from_env()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def detect(self, shipment_id: str) -> BlockerDetectionResult:
        """Run all deterministic detection rules for shipment_id without modifying persisted state."""
        plan = self.data_loader.get_plan(shipment_id)
        if plan is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )

        now = _as_utc(self.clock())
        ready_date = plan.shipment_analysis.cargo_ready_date
        is_imminent = (
            ready_date is not None
            and (ready_date - now.date()).days <= self.config.imminent_ready_days_threshold
        )

        candidates: List[BlockerCandidate] = []
        warnings: List[str] = []

        self._detect_document_blockers(
            shipment_id=shipment_id,
            plan=plan,
            is_imminent=is_imminent,
            candidates=candidates,
        )
        self._detect_task_blockers(
            shipment_id=shipment_id,
            now=now,
            is_imminent=is_imminent,
            candidates=candidates,
        )
        self._detect_collaboration_blockers(
            shipment_id=shipment_id,
            plan=plan,
            now=now,
            is_imminent=is_imminent,
            candidates=candidates,
        )
        self._detect_shipment_info_blockers(
            plan=plan,
            now=now,
            is_imminent=is_imminent,
            candidates=candidates,
        )

        return BlockerDetectionResult(
            shipment_id=shipment_id,
            evaluated_at=now,
            candidates=candidates,
            warnings=warnings,
        )

    def _detect_document_blockers(
        self,
        *,
        shipment_id: str,
        plan: LogisticsPlanResponse,
        is_imminent: bool,
        candidates: List[BlockerCandidate],
    ) -> None:
        docs = self.data_loader.list_documents(shipment_id)
        for doc in docs:
            if doc.processing_status == DocumentStatus.QUARANTINED:
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=BlockerCategory.DOCUMENT_BLOCKER,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Quarantined document: {doc.original_filename}",
                        description=(
                            f"Document {doc.document_id} is quarantined and blocked from processing "
                            "or download pending security clearance."
                        ),
                        source_type="document",
                        source_id=doc.document_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="document",
                                source_id=doc.document_id,
                                field_or_status="processing_status",
                                observed_value=doc.processing_status.value,
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Remove quarantined file '{doc.original_filename}' and upload a clean verified document."
                        ),
                        detection_rule_id="DOC_QUARANTINED",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )
                continue

            if doc.processing_status == DocumentStatus.PROCESSING_FAILED:
                err_text = (doc.last_error or "").lower()
                is_system_err = any(
                    kw in err_text
                    for kw in ("storage", "resource", "timeout", "database", "permission", "internal")
                )
                category = (
                    BlockerCategory.SYSTEM_BLOCKER
                    if is_system_err
                    else BlockerCategory.DOCUMENT_BLOCKER
                )
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Document processing failed: {doc.original_filename}",
                        description=(
                            f"Document {doc.document_id} failed during automated extraction/validation."
                        ),
                        source_type="document",
                        source_id=doc.document_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="document",
                                source_id=doc.document_id,
                                field_or_status="processing_status",
                                observed_value=doc.processing_status.value,
                            )
                        ],
                        responsible_stakeholder_role="operations" if is_system_err else "exporter",
                        responsible_user_id=None if is_system_err else plan.exporter_id,
                        recommended_action=(
                            f"Inspect processing failure for {doc.document_id} and re-upload or retry processing."
                        ),
                        detection_rule_id="DOC_PROCESSING_FAILED",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )
                continue

            if doc.processing_status == DocumentStatus.VALIDATION_FAILED:
                val_errors = []
                try:
                    val_res = self.data_loader.get_document_validation(doc.document_id)
                    val_errors = list(val_res.errors)
                except RecordNotFoundError:
                    val_errors = []

                has_mismatch = any(
                    err.issue_type == ValidationIssueType.SHIPMENT_DATA_MISMATCH
                    for err in val_errors
                )
                rule_id = "DOC_SHIPMENT_MISMATCH" if has_mismatch else "DOC_VALIDATION_FAILED"
                mismatch_fields = [
                    err.field_name for err in val_errors if err.field_name
                ]
                evidence_items = [
                    BlockerEvidence(
                        source_type="document",
                        source_id=doc.document_id,
                        field_or_status="processing_status",
                        observed_value=doc.processing_status.value,
                    )
                ]
                for err in val_errors[:5]:
                    evidence_items.append(
                        BlockerEvidence(
                            source_type="document_validation",
                            source_id=doc.document_id,
                            field_or_status=err.field_name or err.issue_type.value,
                            observed_value=err.issue_type.value,
                            note=err.message[:250],
                        )
                    )

                field_hint = ", ".join(mismatch_fields[:3]) if mismatch_fields else "required fields"
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=BlockerCategory.DOCUMENT_BLOCKER,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=(
                            f"Document {doc.document_type.value} conflicts with shipment data"
                            if has_mismatch
                            else f"Document validation failed: {doc.document_type.value}"
                        ),
                        description=(
                            f"Document {doc.document_id} ({doc.document_type.value}) failed validation "
                            f"on {field_hint}."
                        ),
                        source_type="document",
                        source_id=doc.document_id,
                        evidence=evidence_items,
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Review and correct {field_hint} on {doc.document_type.value} ({doc.document_id}) or upload a corrected document."
                        ),
                        detection_rule_id=rule_id,
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )
                continue

            if doc.processing_status == DocumentStatus.REJECTED:
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=BlockerCategory.DOCUMENT_BLOCKER,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Document rejected: {doc.document_type.value}",
                        description=(
                            f"Document {doc.document_id} ({doc.original_filename}) was rejected "
                            "during review and must be replaced or corrected."
                        ),
                        source_type="document",
                        source_id=doc.document_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="document",
                                source_id=doc.document_id,
                                field_or_status="processing_status",
                                observed_value=doc.processing_status.value,
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Upload a corrected {doc.document_type.value} replacement for rejected document {doc.document_id}."
                        ),
                        detection_rule_id="DOC_REJECTED",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )
                continue

            if doc.processing_status == DocumentStatus.NEEDS_REVIEW:
                # Document requiring review is a potential risk / advisory item, NOT a confirmed delay
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=BlockerCategory.DOCUMENT_BLOCKER,
                        risk_nature=BlockerRiskNature.POTENTIAL_RISK,
                        title=f"Document requires human review: {doc.document_type.value}",
                        description=(
                            f"Document {doc.document_id} flagged for manual review (uncertain classification, "
                            "low confidence field, or OCR unavailable); not yet a confirmed shipment failure."
                        ),
                        source_type="document",
                        source_id=doc.document_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="document",
                                source_id=doc.document_id,
                                field_or_status="processing_status",
                                observed_value=doc.processing_status.value,
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Confirm or correct extracted fields for document {doc.document_id} via document review."
                        ),
                        detection_rule_id="DOC_NEEDS_REVIEW",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=False,
                    )
                )

        # Explicitly required missing documents ONLY when a shipment checklist exists
        requirements = self.data_loader.get_document_requirements(shipment_id)
        if requirements is not None:
            missing_types, _issues = DocumentValidator.evaluate_missing_documents(requirements, docs)
            for missing_type in missing_types:
                category = (
                    BlockerCategory.CUSTOMS_BLOCKER
                    if missing_type.value == "CERTIFICATE_OF_ORIGIN"
                    else BlockerCategory.DOCUMENT_BLOCKER
                )
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Required document missing: {missing_type.value}",
                        description=(
                            f"Document checklist for shipment {shipment_id} requires '{missing_type.value}', "
                            "which has not been uploaded in an active valid state."
                        ),
                        source_type="document_requirement",
                        source_id=f"{shipment_id}:{missing_type.value}",
                        evidence=[
                            BlockerEvidence(
                                source_type="document_requirement",
                                source_id=shipment_id,
                                field_or_status="missing_document_types",
                                observed_value=missing_type.value,
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Upload and validate required {missing_type.value} for shipment {shipment_id}."
                        ),
                        detection_rule_id="DOC_REQUIRED_MISSING",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )

    def _detect_task_blockers(
        self,
        *,
        shipment_id: str,
        now: datetime,
        is_imminent: bool,
        candidates: List[BlockerCandidate],
    ) -> None:
        current_date = now.date()
        tasks = self.data_loader.list_tasks(shipment_id=shipment_id)
        linked_blocker_task_ids = {
            tid
            for blk in self.data_loader.list_blockers(shipment_id=shipment_id)
            for tid in blk.linked_task_ids
        }
        for task in tasks:
            if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
                continue

            category, inferred_role = _infer_task_category_and_role(task)
            is_overdue = task.due_date is not None and task.due_date < current_date

            if task.status == TaskStatus.BLOCKED:
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Blocked task: {task.title}",
                        description=f"Task {task.task_id} is explicitly marked blocked.",
                        source_type="task",
                        source_id=task.task_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="task",
                                source_id=task.task_id,
                                field_or_status="status",
                                observed_value=task.status.value,
                            )
                        ],
                        responsible_stakeholder_role=inferred_role,
                        responsible_user_id=task.assigned_to,
                        recommended_action=f"Unblock and complete task '{task.title}' ({task.task_id}).",
                        detection_rule_id="TASK_BLOCKED",
                        is_imminent_milestone=is_imminent or task.priority == "critical",
                        is_required_workflow_step=True,
                    )
                )
                continue

            if task.status == TaskStatus.FAILED:
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=BlockerCategory.SYSTEM_BLOCKER
                        if task.category == "system"
                        else category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Failed task: {task.title}",
                        description=f"Task {task.task_id} ended in failed status.",
                        source_type="task",
                        source_id=task.task_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="task",
                                source_id=task.task_id,
                                field_or_status="status",
                                observed_value=task.status.value,
                            )
                        ],
                        responsible_stakeholder_role=inferred_role,
                        responsible_user_id=task.assigned_to,
                        recommended_action=f"Investigate failure and re-execute task '{task.title}' ({task.task_id}).",
                        detection_rule_id="TASK_FAILED",
                        is_imminent_milestone=is_imminent or task.priority == "critical",
                        is_required_workflow_step=True,
                    )
                )
                continue

            if is_overdue:
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Overdue task: {task.title}",
                        description=(
                            f"Task {task.task_id} had due date {task.due_date.isoformat()} "
                            f"and remains '{task.status.value}'."
                        ),
                        source_type="task",
                        source_id=task.task_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="task",
                                source_id=task.task_id,
                                field_or_status="due_date",
                                observed_value=task.due_date.isoformat(),
                                note=f"status={task.status.value}",
                            )
                        ],
                        responsible_stakeholder_role=inferred_role,
                        responsible_user_id=task.assigned_to,
                        recommended_action=f"Complete overdue task '{task.title}' ({task.task_id}) immediately.",
                        detection_rule_id="TASK_OVERDUE",
                        is_imminent_milestone=is_imminent or task.priority == "critical",
                        is_required_workflow_step=True,
                    )
                )
                continue

            if (
                task.priority in {"high", "critical"}
                and not (task.idempotency_key or "").startswith("blocker-task:")
                and task.task_id not in linked_blocker_task_ids
            ):
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.POTENTIAL_RISK,
                        title=f"High-priority incomplete task: {task.title}",
                        description=(
                            f"Task {task.task_id} has priority '{task.priority}' and status '{task.status.value}'."
                        ),
                        source_type="task",
                        source_id=task.task_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="task",
                                source_id=task.task_id,
                                field_or_status="priority",
                                observed_value=str(task.priority),
                                note=f"status={task.status.value}",
                            )
                        ],
                        responsible_stakeholder_role=inferred_role,
                        responsible_user_id=task.assigned_to,
                        recommended_action=f"Prioritize completion of '{task.title}' ({task.task_id}).",
                        detection_rule_id="TASK_HIGH_PRIORITY_PENDING",
                        is_imminent_milestone=False,
                        is_required_workflow_step=False,
                    )
                )

    def _detect_collaboration_blockers(
        self,
        *,
        shipment_id: str,
        plan: LogisticsPlanResponse,
        now: datetime,
        is_imminent: bool,
        candidates: List[BlockerCandidate],
    ) -> None:
        collabs = self.data_loader.list_collaborations(shipment_id=shipment_id)
        threshold = timedelta(hours=self.config.pending_invitation_threshold_hours)

        for collab in collabs:
            role_label = collab.partner_service_type.value
            if collab.status == CollaborationStatus.REJECTED:
                category = (
                    BlockerCategory.TRANSPORT_BLOCKER
                    if collab.partner_service_type == PartnerServiceType.TRANSPORTER
                    else (
                        BlockerCategory.CUSTOMS_BLOCKER
                        if "customs" in role_label
                        else BlockerCategory.LOGISTICS_BLOCKER
                    )
                )
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                        title=f"Partner rejected invitation: {collab.partner_name}",
                        description=(
                            f"Collaboration {collab.collaboration_id} ({role_label}) was rejected "
                            f"by partner {collab.partner_id}."
                        ),
                        source_type="collaboration",
                        source_id=collab.collaboration_id,
                        evidence=[
                            BlockerEvidence(
                                source_type="collaboration",
                                source_id=collab.collaboration_id,
                                field_or_status="status",
                                observed_value=collab.status.value,
                                note=f"partner_id={collab.partner_id}",
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Select and invite an alternative {role_label} partner for shipment {shipment_id}."
                        ),
                        detection_rule_id="COLLAB_INVITATION_REJECTED",
                        is_imminent_milestone=is_imminent,
                        is_required_workflow_step=True,
                    )
                )
                continue

            if collab.status == CollaborationStatus.INVITED:
                age = now - _as_utc(collab.created_at)
                if age >= threshold:
                    age_hours = round(age.total_seconds() / 3600.0, 1)
                    candidates.append(
                        BlockerCandidate(
                            shipment_id=shipment_id,
                            category=BlockerCategory.LOGISTICS_BLOCKER,
                            risk_nature=BlockerRiskNature.POTENTIAL_RISK,
                            title=f"Pending partner response exceeded threshold: {collab.partner_name}",
                            description=(
                                f"Invitation {collab.collaboration_id} ({role_label}) has remained "
                                f"'invited' for {age_hours}h (threshold: {self.config.pending_invitation_threshold_hours:g}h)."
                            ),
                            source_type="collaboration",
                            source_id=collab.collaboration_id,
                            evidence=[
                                BlockerEvidence(
                                    source_type="collaboration",
                                    source_id=collab.collaboration_id,
                                    field_or_status="created_at",
                                    observed_value=f"pending_{age_hours}h",
                                )
                            ],
                            responsible_stakeholder_role=role_label,
                            responsible_user_id=collab.partner_user_id,
                            recommended_action=(
                                f"Follow up with {collab.partner_name} ({collab.partner_id}) or invite a backup {role_label}."
                            ),
                            detection_rule_id="COLLAB_INVITATION_OVERDUE",
                            is_imminent_milestone=False,
                            is_required_workflow_step=False,
                        )
                    )

        # Only enforce required partner roles when explicitly configured in BlockerDetectionConfig
        accepted_roles = {
            c.partner_service_type for c in collabs if c.status == CollaborationStatus.ACCEPTED
        }
        for req_role in self.config.required_partner_roles:
            if req_role not in accepted_roles:
                category = (
                    BlockerCategory.TRANSPORT_BLOCKER
                    if req_role == PartnerServiceType.TRANSPORTER
                    else (
                        BlockerCategory.CUSTOMS_BLOCKER
                        if "customs" in req_role.value
                        else BlockerCategory.LOGISTICS_BLOCKER
                    )
                )
                candidates.append(
                    BlockerCandidate(
                        shipment_id=shipment_id,
                        category=category,
                        risk_nature=BlockerRiskNature.POTENTIAL_RISK,
                        title=f"Required logistics role unconfirmed: {req_role.value}",
                        description=(
                            f"Configured policy requires an accepted '{req_role.value}' collaboration "
                            f"for shipment {shipment_id}, but none is confirmed."
                        ),
                        source_type="collaboration_policy",
                        source_id=f"{shipment_id}:{req_role.value}",
                        evidence=[
                            BlockerEvidence(
                                source_type="collaboration_policy",
                                source_id=shipment_id,
                                field_or_status="required_partner_roles",
                                observed_value=req_role.value,
                            )
                        ],
                        responsible_stakeholder_role="exporter",
                        responsible_user_id=plan.exporter_id,
                        recommended_action=(
                            f"Invite and confirm a '{req_role.value}' partner for shipment {shipment_id}."
                        ),
                        detection_rule_id="COLLAB_REQUIRED_ROLE_MISSING",
                        is_imminent_milestone=False,
                        is_required_workflow_step=True,
                    )
                )

    def _detect_shipment_info_blockers(
        self,
        *,
        plan: LogisticsPlanResponse,
        now: datetime,
        is_imminent: bool,
        candidates: List[BlockerCandidate],
    ) -> None:
        analysis = plan.shipment_analysis
        if not analysis.is_complete_for_planning or analysis.missing_information:
            missing_list = ", ".join(analysis.missing_information) or "planning fields"
            candidates.append(
                BlockerCandidate(
                    shipment_id=plan.shipment_id,
                    category=BlockerCategory.SHIPMENT_INFORMATION_BLOCKER,
                    risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
                    title="Required shipment planning information missing",
                    description=(
                        f"Shipment {plan.shipment_id} is missing required planning fields: {missing_list}."
                    ),
                    source_type="shipment_plan",
                    source_id=plan.shipment_id,
                    evidence=[
                        BlockerEvidence(
                            source_type="shipment_plan",
                            source_id=plan.shipment_id,
                            field_or_status="missing_information",
                            observed_value=missing_list[:250],
                        )
                    ],
                    responsible_stakeholder_role="exporter",
                    responsible_user_id=plan.exporter_id,
                    recommended_action=f"Provide missing shipment fields ({missing_list}) and regenerate the plan.",
                    detection_rule_id="SHIPMENT_INFO_MISSING",
                    is_imminent_milestone=is_imminent,
                    is_required_workflow_step=True,
                )
            )
        elif plan.planning_status == PlanningStatus.NEEDS_CLARIFICATION:
            candidates.append(
                BlockerCandidate(
                    shipment_id=plan.shipment_id,
                    category=BlockerCategory.SHIPMENT_INFORMATION_BLOCKER,
                    risk_nature=BlockerRiskNature.POTENTIAL_RISK,
                    title="Shipment plan requires clarification",
                    description=(
                        f"Shipment {plan.shipment_id} has planning_status='needs_clarification'."
                    ),
                    source_type="shipment_plan",
                    source_id=plan.shipment_id,
                    evidence=[
                        BlockerEvidence(
                            source_type="shipment_plan",
                            source_id=plan.shipment_id,
                            field_or_status="planning_status",
                            observed_value=plan.planning_status.value,
                        )
                    ],
                    responsible_stakeholder_role="exporter",
                    responsible_user_id=plan.exporter_id,
                    recommended_action="Resolve open shipment clarification questions and update the plan.",
                    detection_rule_id="SHIPMENT_NEEDS_CLARIFICATION",
                    is_imminent_milestone=False,
                    is_required_workflow_step=False,
                )
            )

        if analysis.cargo_ready_date is not None and analysis.cargo_ready_date < now.date():
            candidates.append(
                BlockerCandidate(
                    shipment_id=plan.shipment_id,
                    category=BlockerCategory.SHIPMENT_INFORMATION_BLOCKER,
                    risk_nature=BlockerRiskNature.INFORMATIONAL_WARNING,
                    title="Cargo ready date is in the past",
                    description=(
                        f"Recorded cargo_ready_date ({analysis.cargo_ready_date.isoformat()}) "
                        f"is earlier than {now.date().isoformat()}."
                    ),
                    source_type="shipment_plan",
                    source_id=plan.shipment_id,
                    evidence=[
                        BlockerEvidence(
                            source_type="shipment_plan",
                            source_id=plan.shipment_id,
                            field_or_status="cargo_ready_date",
                            observed_value=analysis.cargo_ready_date.isoformat(),
                        )
                    ],
                    responsible_stakeholder_role="exporter",
                    responsible_user_id=plan.exporter_id,
                    recommended_action="Confirm updated cargo ready date with exporter and forwarder.",
                    detection_rule_id="SHIPMENT_READY_DATE_PASSED",
                    is_imminent_milestone=False,
                    is_required_workflow_step=False,
                )
            )
