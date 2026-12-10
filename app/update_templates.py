"""Deterministic templates mapping verified AgentEventType payloads to stakeholder updates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from app.schemas import (
    AgentEvent,
    AgentEventType,
    EventScalarOrList,
    StakeholderRole,
    UpdateCategory,
    UpdateSeverity,
)


@dataclass(frozen=True)
class EventTemplateSpec:
    """Deterministic routing and urgency rules for a single AgentEventType."""

    category: UpdateCategory
    severity: UpdateSeverity
    stakeholder_roles: Tuple[StakeholderRole, ...]
    base_title: str


EVENT_TEMPLATE_SPECS: Dict[AgentEventType, EventTemplateSpec] = {
    # Planning events
    AgentEventType.SHIPMENT_CREATED: EventTemplateSpec(
        category=UpdateCategory.PLANNING,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER,),
        base_title="Shipment record created",
    ),
    AgentEventType.SHIPMENT_ANALYZED: EventTemplateSpec(
        category=UpdateCategory.PLANNING,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER,),
        base_title="Shipment analysis completed",
    ),
    AgentEventType.PLAN_GENERATED: EventTemplateSpec(
        category=UpdateCategory.PLANNING,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Shipment planning completed",
    ),
    # Document events
    AgentEventType.DOCUMENT_UPLOADED: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.FREIGHT_FORWARDER),
        base_title="Shipment document uploaded",
    ),
    AgentEventType.DOCUMENT_MISSING: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
        ),
        base_title="Required shipment document missing",
    ),
    AgentEventType.DOCUMENT_VALIDATION_FAILED: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
        ),
        base_title="Document validation failed or mismatch detected",
    ),
    AgentEventType.DOCUMENT_VALIDATION_PASSED: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Document validation passed",
    ),
    AgentEventType.DOCUMENT_NEEDS_REVIEW: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.WARNING,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.CUSTOMS_BROKER),
        base_title="Document requires human review",
    ),
    AgentEventType.DOCUMENT_PROCESSING_FAILED: EventTemplateSpec(
        category=UpdateCategory.DOCUMENT,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(StakeholderRole.EXPORTER,),
        base_title="Document processing failed",
    ),
    # Blocker events
    AgentEventType.BLOCKER_DETECTED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
            StakeholderRole.TRANSPORTER,
        ),
        base_title="Shipment blocker detected",
    ),
    AgentEventType.BLOCKER_UPDATED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.WARNING,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.FREIGHT_FORWARDER),
        base_title="Shipment blocker updated",
    ),
    AgentEventType.BLOCKER_ACKNOWLEDGED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.FREIGHT_FORWARDER),
        base_title="Shipment blocker acknowledged",
    ),
    AgentEventType.BLOCKER_RESOLVED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Shipment blocker resolved",
    ),
    AgentEventType.BLOCKER_DISMISSED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER,),
        base_title="Shipment blocker dismissed",
    ),
    AgentEventType.BLOCKER_ESCALATED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.CRITICAL,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
        ),
        base_title="Shipment blocker escalated",
    ),
    AgentEventType.BLOCKER_REOPENED: EventTemplateSpec(
        category=UpdateCategory.BLOCKER,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
        ),
        base_title="Shipment blocker reopened",
    ),
    # Collaboration events
    AgentEventType.PARTNER_INVITED: EventTemplateSpec(
        category=UpdateCategory.COLLABORATION,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
            StakeholderRole.TRANSPORTER,
        ),
        base_title="Partner collaboration invitation sent",
    ),
    AgentEventType.PARTNER_ACCEPTED: EventTemplateSpec(
        category=UpdateCategory.COLLABORATION,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Collaboration invitation accepted",
    ),
    AgentEventType.PARTNER_REJECTED: EventTemplateSpec(
        category=UpdateCategory.COLLABORATION,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(StakeholderRole.EXPORTER,),
        base_title="Collaboration invitation rejected",
    ),
    # Task events
    AgentEventType.TASK_CREATED: EventTemplateSpec(
        category=UpdateCategory.TASK,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.FREIGHT_FORWARDER),
        base_title="Shipment task created",
    ),
    AgentEventType.TASK_UPDATED: EventTemplateSpec(
        category=UpdateCategory.TASK,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(StakeholderRole.EXPORTER, StakeholderRole.FREIGHT_FORWARDER),
        base_title="Shipment task updated",
    ),
    AgentEventType.TASK_COMPLETED: EventTemplateSpec(
        category=UpdateCategory.TASK,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Shipment task completed",
    ),
    # Shipment status & explicit update requests
    AgentEventType.SHIPMENT_STATUS_CHANGED: EventTemplateSpec(
        category=UpdateCategory.SHIPMENT_STATUS,
        severity=UpdateSeverity.INFO,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.SHIPPING_LINE,
            StakeholderRole.IMPORTER,
        ),
        base_title="Shipment status updated",
    ),
    AgentEventType.STAKEHOLDER_UPDATE_REQUIRED: EventTemplateSpec(
        category=UpdateCategory.UPDATE_REQUEST,
        severity=UpdateSeverity.ACTION_REQUIRED,
        stakeholder_roles=(
            StakeholderRole.EXPORTER,
            StakeholderRole.FREIGHT_FORWARDER,
            StakeholderRole.CUSTOMS_BROKER,
            StakeholderRole.TRANSPORTER,
            StakeholderRole.IMPORTER,
        ),
        base_title="Stakeholder update requested",
    ),
}

_SAFE_METADATA_KEYS = (
    "document_id",
    "document_type",
    "missing_document_type",
    "blocker_id",
    "category",
    "severity",
    "source_type",
    "source_id",
    "task_id",
    "collaboration_id",
    "partner_id",
    "partner_role",
    "partner_service_type",
    "recommended_mode",
    "error_count",
    "warning_count",
    "review_required",
)


def _human_doc_type(raw_doc_type: object) -> str:
    if isinstance(raw_doc_type, str) and raw_doc_type.strip():
        return raw_doc_type.strip().replace("_", " ").lower()
    return "document (type unavailable)"


def _human_str(val: object, fallback: str = "unavailable") -> str:
    if isinstance(val, str) and val.strip():
        return val.strip()
    return fallback


def _extract_safe_metadata(event: AgentEvent) -> Dict[str, EventScalarOrList]:
    details = event.payload.details or {}
    meta: Dict[str, EventScalarOrList] = {
        "event_type": event.event_type.value,
        "source_agent": event.source_agent.value,
        "data_source": event.payload.data_source,
    }
    if event.payload.related_record_id:
        meta["related_record_id"] = event.payload.related_record_id
    if event.payload.status:
        meta["event_status"] = event.payload.status
    for key in _SAFE_METADATA_KEYS:
        if key in details and details[key] is not None:
            meta[key] = details[key]
    return meta


@dataclass(frozen=True)
class RenderedTemplate:
    """Deterministic update fields rendered before optional LLM readability polish."""

    category: UpdateCategory
    severity: UpdateSeverity
    stakeholder_roles: Tuple[StakeholderRole, ...]
    title: str
    workspace_message: str
    role_messages: Dict[StakeholderRole, str]
    metadata: Dict[str, EventScalarOrList]


def render_event_update_template(event: AgentEvent) -> RenderedTemplate:
    """Deterministically build sanitized messages from verified AgentEvent payload facts."""
    spec = EVENT_TEMPLATE_SPECS[event.event_type]
    shp = event.shipment_id
    details = event.payload.details or {}
    status_text = _human_str(event.payload.status, fallback="status unavailable")
    meta = _extract_safe_metadata(event)

    severity = spec.severity
    raw_blocker_sev = str(details.get("severity", "")).strip().upper()
    if event.event_type in {AgentEventType.BLOCKER_DETECTED, AgentEventType.BLOCKER_REOPENED}:
        if raw_blocker_sev == "CRITICAL":
            severity = UpdateSeverity.CRITICAL
        elif raw_blocker_sev in {"HIGH", "MEDIUM"}:
            severity = UpdateSeverity.ACTION_REQUIRED
        elif raw_blocker_sev == "LOW":
            severity = UpdateSeverity.WARNING
        elif raw_blocker_sev == "INFO":
            severity = UpdateSeverity.INFO

    et = event.event_type
    doc_label = _human_doc_type(details.get("document_type") or details.get("missing_document_type"))
    doc_ref = _human_str(details.get("document_id") or event.payload.related_record_id, "document ref unavailable")

    role_msgs: Dict[StakeholderRole, str] = {}

    if et in {AgentEventType.SHIPMENT_CREATED, AgentEventType.SHIPMENT_ANALYZED, AgentEventType.PLAN_GENERATED}:
        mode = _human_str(details.get("recommended_mode"), fallback="mode unavailable")
        workspace_msg = (
            f"Shipment {shp}: {spec.base_title.lower()} (mode: {mode}, status: {status_text})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Your shipment {shp} has a planning update: {spec.base_title.lower()} (mode: {mode})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} planning recommendations are ready for workspace review (mode: {mode})."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Planning information has been updated (status: {status_text})."
        )

    elif et == AgentEventType.DOCUMENT_UPLOADED:
        workspace_msg = (
            f"Shipment {shp}: a document ({doc_ref}) was uploaded with status '{status_text}'."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Document {doc_ref} has been uploaded to your shipment {shp} workspace (status: {status_text})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} has a newly uploaded document ({doc_ref}) available for review."
        )

    elif et == AgentEventType.DOCUMENT_VALIDATION_PASSED:
        workspace_msg = (
            f"Shipment {shp}'s {doc_label} ({doc_ref}) passed automated validation checks."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Your shipment {shp}'s {doc_label} has been validated successfully."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} has a document validation update. Please review the shipment workspace."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Please review its current status."
        )

    elif et == AgentEventType.DOCUMENT_VALIDATION_FAILED:
        err_count = details.get("error_count", "unspecified")
        workspace_msg = (
            f"Shipment {shp}'s {doc_label} ({doc_ref}) failed validation checks (errors: {err_count})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Your shipment {shp}'s {doc_label} failed validation (errors: {err_count}). Please review and correct it."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} has a document validation failure ({doc_label}) requiring exporter review."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} has a document mismatch or validation issue on {doc_label} that requires attention."
        )

    elif et == AgentEventType.DOCUMENT_MISSING:
        workspace_msg = (
            f"Shipment {shp}: configured checklist indicates required document '{doc_label}' is missing."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Action required for shipment {shp}: required {doc_label} is missing from the shipment checklist."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} is missing a checklist-required {doc_label}."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} is missing a required {doc_label} ahead of customs preparation."
        )

    elif et in {AgentEventType.DOCUMENT_NEEDS_REVIEW, AgentEventType.DOCUMENT_PROCESSING_FAILED}:
        workspace_msg = (
            f"Shipment {shp}: {doc_label} ({doc_ref}) requires attention (status: {status_text})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Your shipment {shp}'s {doc_label} ({doc_ref}) requires review or re-processing (status: {status_text})."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} has a document pending human verification ({doc_label})."
        )

    elif et in {
        AgentEventType.BLOCKER_DETECTED,
        AgentEventType.BLOCKER_UPDATED,
        AgentEventType.BLOCKER_ACKNOWLEDGED,
        AgentEventType.BLOCKER_RESOLVED,
        AgentEventType.BLOCKER_DISMISSED,
        AgentEventType.BLOCKER_ESCALATED,
        AgentEventType.BLOCKER_REOPENED,
    }:
        blk_id = _human_str(details.get("blocker_id") or event.payload.related_record_id, "blocker ref unavailable")
        blk_cat = _human_str(details.get("category"), "category unavailable")
        workspace_msg = (
            f"Shipment {shp}: blocker {blk_id} ({blk_cat}) status is '{status_text}' (severity: {raw_blocker_sev or severity.value})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Update on shipment {shp}: {spec.base_title.lower()} ({blk_id}, category: {blk_cat}, status: {status_text})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} blocker notification ({blk_id}): {spec.base_title.lower()} (status: {status_text})."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} blocker alert ({blk_id}, {blk_cat}) may impact customs or document readiness."
        )
        role_msgs[StakeholderRole.TRANSPORTER] = (
            f"Shipment {shp} blocker alert ({blk_id}) may affect transport or pickup scheduling."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Please review its current blocker status."
        )

    elif et in {
        AgentEventType.PARTNER_INVITED,
        AgentEventType.PARTNER_ACCEPTED,
        AgentEventType.PARTNER_REJECTED,
    }:
        partner_role = _human_str(
            details.get("partner_role") or details.get("partner_service_type"),
            fallback="partner role unavailable",
        )
        workspace_msg = (
            f"Shipment {shp}: {spec.base_title.lower()} (role: {partner_role}, status: {status_text})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Your shipment {shp} has a partner collaboration update: {spec.base_title.lower()} ({partner_role})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} collaboration status updated: {spec.base_title.lower()}."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} collaboration workspace updated: {spec.base_title.lower()}."
        )
        role_msgs[StakeholderRole.TRANSPORTER] = (
            f"Shipment {shp} collaboration workspace updated: {spec.base_title.lower()}."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Please review its collaboration status."
        )

    elif et in {
        AgentEventType.TASK_CREATED,
        AgentEventType.TASK_UPDATED,
        AgentEventType.TASK_COMPLETED,
    }:
        task_ref = _human_str(details.get("task_id") or event.payload.related_record_id, "task ref unavailable")
        workspace_msg = (
            f"Shipment {shp}: task {task_ref} update — {spec.base_title.lower()} (status: {status_text})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Task {task_ref} on shipment {shp}: {spec.base_title.lower()} (status: {status_text})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} task update ({task_ref}): {spec.base_title.lower()}."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Please review its current status."
        )

    else:
        # SHIPMENT_STATUS_CHANGED / STAKEHOLDER_UPDATE_REQUIRED
        workspace_msg = (
            f"Shipment {shp}: {spec.base_title.lower()} (current status: {status_text})."
        )
        role_msgs[StakeholderRole.EXPORTER] = (
            f"Shipment {shp}: {spec.base_title.lower()} (status: {status_text})."
        )
        role_msgs[StakeholderRole.FREIGHT_FORWARDER] = (
            f"Shipment {shp} status update available (status: {status_text})."
        )
        role_msgs[StakeholderRole.CUSTOMS_BROKER] = (
            f"Shipment {shp} status update requires workspace review (status: {status_text})."
        )
        role_msgs[StakeholderRole.SHIPPING_LINE] = (
            f"Shipment {shp} status update: {status_text}."
        )
        role_msgs[StakeholderRole.TRANSPORTER] = (
            f"Shipment {shp} status update: {status_text}."
        )
        role_msgs[StakeholderRole.IMPORTER] = (
            f"An update is available for shipment {shp}. Current workspace status: {status_text}."
        )

    # Ensure every target stakeholder role has a safe fallback message
    filtered_roles = {}
    for role in spec.stakeholder_roles:
        filtered_roles[role] = role_msgs.get(
            role, f"An update is available for shipment {shp} ({spec.base_title.lower()})."
        )

    return RenderedTemplate(
        category=spec.category,
        severity=severity,
        stakeholder_roles=spec.stakeholder_roles,
        title=f"{spec.base_title} ({shp})",
        workspace_message=workspace_msg,
        role_messages=filtered_roles,
        metadata=meta,
    )
