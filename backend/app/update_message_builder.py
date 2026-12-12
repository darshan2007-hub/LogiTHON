"""Message builder combining deterministic templates, strict sanitization, and guarded LLM polish."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import (
    AgentEvent,
    AgentEventType,
    EventScalarOrList,
    StakeholderRole,
    UpdateCategory,
    UpdateSeverity,
)
from app.update_templates import RenderedTemplate, render_event_update_template

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")
_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/(?:home|var|etc|tmp|Users)/)[^\s'\"]+")
_SECRET_RE = re.compile(
    r"(?i)(bearer\s+[a-z0-9._-]+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+)"
)
_FABRICATED_MILESTONE_RE = re.compile(
    r"(?i)\b(customs clear(?:ed|ance granted)|vessel\s+[a-z0-9-]+|departed|arrived at|delivered to|etd\s*[:=]|eta\s*[:=])\b"
)


class _LLMUpdatePolish(BaseModel):
    """Strict structured output validated on optional LLM readability rewriting."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=250)
    message: str = Field(..., min_length=5, max_length=1200)
    stakeholder_messages: Dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class BuiltUpdateMessages:
    """Validated, sanitized messages ready for persistence and notification preparation."""

    category: UpdateCategory
    severity: UpdateSeverity
    stakeholder_roles: List[StakeholderRole]
    title: str
    message: str
    stakeholder_messages: Dict[str, str]
    metadata: Dict[str, EventScalarOrList]
    generated_by: str


def sanitize_update_text(text: str) -> str:
    """Strip control characters, secrets, and filesystem paths from user-facing update copy."""
    cleaned = _CONTROL_CHAR_RE.sub(" ", text or "")
    cleaned = _ABS_PATH_RE.sub("[redacted-path]", cleaned)
    cleaned = _SECRET_RE.sub("[REDACTED]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class UpdateMessageBuilder:
    """Renders verified event updates cleanly with deterministic rules first and guarded optional LLM."""

    def __init__(self, *, llm_enabled: Optional[bool] = None) -> None:
        if llm_enabled is None:
            self.llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        else:
            self.llm_enabled = llm_enabled

    @staticmethod
    def _validate_llm_polish(
        polish: _LLMUpdatePolish,
        *,
        event: AgentEvent,
        rendered: RenderedTemplate,
    ) -> Optional[Dict[str, object]]:
        shp = event.shipment_id.lower()
        clean_title = sanitize_update_text(polish.title)
        clean_msg = sanitize_update_text(polish.message)
        if not clean_title or not clean_msg or shp not in clean_msg.lower():
            return None

        source_blob = f"{event.payload.summary} {rendered.workspace_message}".lower()

        # Reject fabricated shipment milestones, cleared customs, ETAs, or vessel claims not in source facts
        all_texts = [clean_title, clean_msg, *polish.stakeholder_messages.values()]
        for candidate_txt in all_texts:
            match = _FABRICATED_MILESTONE_RE.search(candidate_txt)
            if match and match.group(0).lower() not in source_blob:
                return None
            # Reject claiming task completion unless the event actually is TASK_COMPLETED
            if (
                event.event_type != AgentEventType.TASK_COMPLETED
                and re.search(r"(?i)\btask\s+(?:is\s+)?completed\b", candidate_txt)
            ):
                return None
            # Reject claiming document validation passed when it failed or needs review
            if (
                event.event_type
                in {
                    AgentEventType.DOCUMENT_VALIDATION_FAILED,
                    AgentEventType.DOCUMENT_NEEDS_REVIEW,
                    AgentEventType.DOCUMENT_MISSING,
                    AgentEventType.DOCUMENT_PROCESSING_FAILED,
                }
                and re.search(
                    r"(?i)\b(validated successfully|validation passed|approved)\b", candidate_txt
                )
            ):
                return None

        allowed_role_keys = {r.value for r in rendered.stakeholder_roles}
        sanitized_role_msgs: Dict[str, str] = {}
        for role in rendered.stakeholder_roles:
            candidate_role_msg = polish.stakeholder_messages.get(role.value)
            if candidate_role_msg:
                cleaned = sanitize_update_text(candidate_role_msg)
                if shp in cleaned.lower():
                    sanitized_role_msgs[role.value] = cleaned
                    continue
            sanitized_role_msgs[role.value] = sanitize_update_text(
                rendered.role_messages[role]
            )

        # Reject if LLM tried adding unrecognized stakeholder roles
        if not set(polish.stakeholder_messages.keys()).issubset(allowed_role_keys):
            return None

        return {
            "title": clean_title[:250],
            "message": clean_msg[:1200],
            "stakeholder_messages": sanitized_role_msgs,
        }

    def _request_llm_polish(
        self, event: AgentEvent, rendered: RenderedTemplate
    ) -> Optional[_LLMUpdatePolish]:
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            from openai import OpenAI  # type: ignore import-not-found
        except ImportError:
            return None

        try:
            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            )
            response = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                max_tokens=400,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Rewrite logistics shipment updates ONLY for readability using the provided verified facts. "
                            "Never invent vessel names, dates, customs clearance, approvals, or task completions. "
                            "Keep shipment_id in messages. Return valid JSON: "
                            "{\"title\": str, \"message\": str, \"stakeholder_messages\": {role: str}}."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "shipment_id": event.shipment_id,
                                "event_type": event.event_type.value,
                                "severity": rendered.severity.value,
                                "deterministic_title": rendered.title,
                                "deterministic_message": rendered.workspace_message,
                                "roles": [r.value for r in rendered.stakeholder_roles],
                                "metadata": rendered.metadata,
                            }
                        ),
                    },
                ],
            )
            raw = (response.choices[0].message.content or "").strip()
            return _LLMUpdatePolish(**json.loads(raw))
        except Exception:
            return None

    def build(self, event: AgentEvent) -> BuiltUpdateMessages:
        """Build deterministic sanitized messages, applying optional validated LLM polish."""
        rendered = render_event_update_template(event)
        base_title = sanitize_update_text(rendered.title)
        base_message = sanitize_update_text(rendered.workspace_message)
        base_role_msgs = {
            role.value: sanitize_update_text(msg) for role, msg in rendered.role_messages.items()
        }

        if self.llm_enabled:
            llm_raw = self._request_llm_polish(event, rendered)
            if llm_raw is not None:
                validated = self._validate_llm_polish(
                    llm_raw, event=event, rendered=rendered
                )
                if validated is not None:
                    return BuiltUpdateMessages(
                        category=rendered.category,
                        severity=rendered.severity,
                        stakeholder_roles=list(rendered.stakeholder_roles),
                        title=str(validated["title"]),
                        message=str(validated["message"]),
                        stakeholder_messages=dict(validated["stakeholder_messages"]),  # type: ignore[arg-type]
                        metadata=rendered.metadata,
                        generated_by="llm_assisted",
                    )

        return BuiltUpdateMessages(
            category=rendered.category,
            severity=rendered.severity,
            stakeholder_roles=list(rendered.stakeholder_roles),
            title=base_title,
            message=base_message,
            stakeholder_messages=base_role_msgs,
            metadata=rendered.metadata,
            generated_by="deterministic",
        )
