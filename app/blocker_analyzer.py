"""Evidence-grounded blocker impact explanation and resolution recommendation analyzer."""

from __future__ import annotations

import json
import os
import re
from typing import FrozenSet, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import (
    BlockerCandidate,
    BlockerCategory,
    BlockerResolutionRecommendation,
    BlockerRiskNature,
)

ALLOWED_STAKEHOLDER_ROLES: FrozenSet[str] = frozenset(
    {
        "exporter",
        "freight_forwarder",
        "customs_broker",
        "origin_customs_broker",
        "destination_customs_broker",
        "transporter",
        "operations",
        "stakeholder",
    }
)


class _LLMBlockerAdvice(BaseModel):
    """Strict schema validated on optional LLM blocker recommendations."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=5, max_length=600)
    why_it_matters: str = Field(..., min_length=5, max_length=800)
    recommended_steps: List[str] = Field(..., min_length=1, max_length=6)
    suggested_stakeholder_role: Optional[str] = Field(default=None, max_length=128)


class BlockerAnalyzer:
    """Produces deterministic or evidence-validated LLM resolution guidance for detected blockers."""

    def __init__(self, *, llm_enabled: Optional[bool] = None) -> None:
        if llm_enabled is None:
            self.llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        else:
            self.llm_enabled = llm_enabled

    def _deterministic_recommendation(
        self, candidate: BlockerCandidate
    ) -> BlockerResolutionRecommendation:
        rule_id = candidate.detection_rule_id
        role = candidate.responsible_stakeholder_role or "exporter"

        if rule_id == "DOC_SHIPMENT_MISMATCH":
            why = (
                "Mismatch between trade documents and shipment planning totals frequently triggers "
                "customs holds, manifest amendments, or carrier rejection at gate-in."
            )
            steps = [
                f"Inspect validation error evidence on {candidate.source_id}.",
                "Confirm actual shipment weights/package counts and upload corrected document or submit field review.",
                "Re-run document validation to clear the mismatch.",
            ]
            task_title = f"Resolve data mismatch on {candidate.source_id}"
        elif rule_id == "DOC_VALIDATION_FAILED":
            why = (
                "Required trade document fields failed validation checks, preventing compliant downstream "
                "customs filing or carrier booking."
            )
            steps = [
                f"Review missing or invalid fields reported for {candidate.source_id}.",
                "Correct values through document review or upload an updated document version.",
            ]
            task_title = f"Fix validation errors in {candidate.source_id}"
        elif rule_id == "DOC_REQUIRED_MISSING":
            missing_doc = (
                candidate.evidence[0].observed_value
                if candidate.evidence and candidate.evidence[0].observed_value
                else candidate.source_id
            )
            why = (
                f"Configured shipment checklist explicitly requires '{missing_doc}' before export "
                "dispatch or customs release can proceed."
            )
            steps = [
                f"Obtain and upload the required '{missing_doc}' document for shipment {candidate.shipment_id}.",
                "Run document processing to verify classification and validation.",
            ]
            task_title = f"Upload missing {missing_doc}"
        elif rule_id == "DOC_QUARANTINED":
            why = "File failed security checks and cannot be parsed or shared with shipping partners."
            steps = [
                "Do not distribute the quarantined file.",
                "Obtain a clean source copy from the originator and re-upload.",
            ]
            task_title = f"Replace quarantined document {candidate.source_id}"
        elif rule_id == "DOC_NEEDS_REVIEW":
            why = (
                "Automated extraction encountered low-confidence fields, OCR unavailability, or uncertain "
                "classification; human verification reduces downstream filing errors."
            )
            steps = [
                f"Inspect extracted fields on {candidate.source_id}.",
                "Confirm or correct uncertain values via the document review endpoint.",
            ]
            task_title = f"Review extracted fields for {candidate.source_id}"
        elif rule_id in {"TASK_OVERDUE", "TASK_BLOCKED", "TASK_FAILED"}:
            why = (
                "Delayed or blocked operational tasks threaten readiness milestones and downstream partner handoffs."
            )
            steps = [
                f"Contact assigned stakeholder ({candidate.responsible_user_id or role}) regarding task {candidate.source_id}.",
                "Update task status, clear blocking dependencies, or reassign ownership.",
            ]
            task_title = f"Follow up on {candidate.source_id}"
        elif rule_id == "COLLAB_INVITATION_REJECTED":
            why = (
                "An invited logistics partner declined participation, leaving that service leg unstaffed."
            )
            steps = [
                "Review recommended partners from the logistics plan.",
                "Invite a replacement partner and confirm acceptance.",
            ]
            task_title = f"Invite replacement partner for {candidate.source_id}"
        elif rule_id in {"COLLAB_INVITATION_OVERDUE", "COLLAB_REQUIRED_ROLE_MISSING"}:
            why = (
                "Unconfirmed partner participation may delay rate confirmation, pickup scheduling, or customs clearance."
            )
            steps = [
                "Follow up on pending partner invitation or confirm stakeholder assignment.",
                "Select an alternate recommended partner if no timely response is received.",
            ]
            task_title = f"Confirm partner collaboration ({candidate.source_id})"
        elif candidate.category == BlockerCategory.SHIPMENT_INFORMATION_BLOCKER:
            why = (
                "Incomplete shipment parameters prevent reliable carrier quoting, load planning, and compliance prep."
            )
            steps = [
                "Confirm missing shipment dimensions, weight, or readiness details with the exporter.",
                "Regenerate shipment analysis and logistics recommendations.",
            ]
            task_title = f"Complete shipment details for {candidate.shipment_id}"
        else:
            why = (
                "Detected workflow issue may prevent timely customs, document, or logistics execution if left unresolved."
            )
            steps = [
                candidate.recommended_action,
                "Verify resolution and update blocker status accordingly.",
            ]
            task_title = f"Resolve blocker on {candidate.source_id}"

        return BlockerResolutionRecommendation(
            summary=candidate.recommended_action,
            why_it_matters=why,
            recommended_steps=steps,
            suggested_stakeholder_role=role,
            risk_nature=candidate.risk_nature,
            generated_by="deterministic",
            suggested_task_title=task_title[:200],
            suggested_task_description=candidate.description[:600],
        )

    @staticmethod
    def _validate_llm_advice(
        advice: _LLMBlockerAdvice,
        candidate: BlockerCandidate,
    ) -> Optional[BlockerResolutionRecommendation]:
        # Validate stakeholder role against known roles
        suggested_role = (advice.suggested_stakeholder_role or "").strip().lower() or None
        if suggested_role is not None and suggested_role not in ALLOWED_STAKEHOLDER_ROLES:
            return None

        # Require LLM summary/why to stay grounded in actual candidate tokens or evidence IDs
        anchor_tokens = {
            tok
            for text in (
                candidate.shipment_id,
                candidate.source_id,
                candidate.detection_rule_id,
                candidate.category.value,
                *(ev.source_id for ev in candidate.evidence),
                *(ev.observed_value or "" for ev in candidate.evidence),
                *(ev.field_or_status for ev in candidate.evidence),
            )
            for tok in re.findall(r"[a-zA-Z0-9_-]{3,}", text.lower())
        }
        llm_blob = f"{advice.summary} {advice.why_it_matters} {' '.join(advice.recommended_steps)}".lower()
        llm_tokens = set(re.findall(r"[a-zA-Z0-9_-]{3,}", llm_blob))
        if not (anchor_tokens & llm_tokens):
            return None

        return BlockerResolutionRecommendation(
            summary=advice.summary,
            why_it_matters=advice.why_it_matters,
            recommended_steps=[step.strip() for step in advice.recommended_steps if step.strip()],
            suggested_stakeholder_role=suggested_role or candidate.responsible_stakeholder_role,
            risk_nature=candidate.risk_nature,
            generated_by="llm_assisted",
            suggested_task_title=None,
            suggested_task_description=candidate.description[:600],
        )

    def _request_llm_advice(self, candidate: BlockerCandidate) -> Optional[_LLMBlockerAdvice]:
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            from openai import OpenAI  # type: ignore import-not-found
        except ImportError:
            return None

        sanitized_evidence = [
            {
                "source_type": ev.source_type,
                "source_id": ev.source_id,
                "field_or_status": ev.field_or_status,
                "observed_value": ev.observed_value,
            }
            for ev in candidate.evidence
        ]
        try:
            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            )
            response = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                max_tokens=350,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You analyze ONLY an already-detected logistics blocker. Never invent new blockers, "
                            "never claim unverified facts, and never resolve/dismiss/escalate blockers. "
                            "Return valid JSON: {\"summary\": str, \"why_it_matters\": str, "
                            "\"recommended_steps\": [str], \"suggested_stakeholder_role\": str|null}."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "shipment_id": candidate.shipment_id,
                                "category": candidate.category.value,
                                "severity": candidate.severity.value if candidate.severity else None,
                                "risk_nature": candidate.risk_nature.value,
                                "detection_rule_id": candidate.detection_rule_id,
                                "title": candidate.title,
                                "evidence": sanitized_evidence,
                            }
                        ),
                    },
                ],
            )
            raw = (response.choices[0].message.content or "").strip()
            return _LLMBlockerAdvice(**json.loads(raw))
        except Exception:
            return None

    def analyze_candidate(self, candidate: BlockerCandidate) -> BlockerResolutionRecommendation:
        """Return an evidence-grounded recommendation for an already-detected BlockerCandidate."""
        deterministic = self._deterministic_recommendation(candidate)
        if not self.llm_enabled:
            return deterministic

        llm_raw = self._request_llm_advice(candidate)
        if llm_raw is None:
            return deterministic

        validated = self._validate_llm_advice(llm_raw, candidate)
        if validated is None:
            return deterministic

        return validated.model_copy(
            update={
                "suggested_task_title": deterministic.suggested_task_title,
                "suggested_task_description": deterministic.suggested_task_description,
            }
        )
