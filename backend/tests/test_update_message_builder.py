"""Tests for update templates, role-specific wording, missing fields, and guarded LLM polish."""

from __future__ import annotations

import pytest

from app.schemas import (
    AgentEvent,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    StakeholderRole,
    UpdateCategory,
    UpdateSeverity,
)
from app.update_message_builder import (
    UpdateMessageBuilder,
    _LLMUpdatePolish,
    sanitize_update_text,
)
from app.update_templates import EVENT_TEMPLATE_SPECS, render_event_update_template


def _make_event(
    event_type: AgentEventType,
    *,
    source_agent: AgentName = AgentName.DOCUMENT_AGENT,
    summary: str = "Event triggered",
    status: str | None = None,
    details: dict | None = None,
) -> AgentEvent:
    return AgentEvent(
        event_id=f"EVT-{event_type.value[:8]}",
        shipment_id="SHP001",
        event_type=event_type,
        source_agent=source_agent,
        correlation_id="COR-TEST-01",
        idempotency_key=f"key-{event_type.value}",
        payload=AgentEventPayload(
            summary=summary,
            data_source="system",
            status=status,
            details=details or {},
        ),
    )


@pytest.mark.parametrize(
    ("event_type", "expected_category"),
    [
        (AgentEventType.PLAN_GENERATED, UpdateCategory.PLANNING),
        (AgentEventType.DOCUMENT_VALIDATION_PASSED, UpdateCategory.DOCUMENT),
        (AgentEventType.BLOCKER_DETECTED, UpdateCategory.BLOCKER),
        (AgentEventType.PARTNER_ACCEPTED, UpdateCategory.COLLABORATION),
        (AgentEventType.TASK_COMPLETED, UpdateCategory.TASK),
        (AgentEventType.SHIPMENT_STATUS_CHANGED, UpdateCategory.SHIPMENT_STATUS),
        (AgentEventType.STAKEHOLDER_UPDATE_REQUIRED, UpdateCategory.UPDATE_REQUEST),
    ],
)
def test_deterministic_templates_cover_all_event_categories(
    event_type: AgentEventType, expected_category: UpdateCategory
) -> None:
    builder = UpdateMessageBuilder(llm_enabled=False)
    evt = _make_event(event_type, details={"document_type": "COMMERCIAL_INVOICE"})
    built = builder.build(evt)

    assert built.category == expected_category
    assert built.generated_by == "deterministic"
    assert "SHP001" in built.message
    assert len(built.stakeholder_messages) >= 1


def test_stakeholder_specific_messages_and_missing_fields_honesty() -> None:
    builder = UpdateMessageBuilder(llm_enabled=False)

    # Validation passed -> specific tailored exporter, forwarder, and importer copy
    doc_pass = _make_event(
        AgentEventType.DOCUMENT_VALIDATION_PASSED,
        details={"document_type": "COMMERCIAL_INVOICE", "document_id": "DOC-1"},
    )
    built_pass = builder.build(doc_pass)
    assert (
        built_pass.stakeholder_messages["exporter"]
        == "Your shipment SHP001's commercial invoice has been validated successfully."
    )
    assert "shipment workspace" in built_pass.stakeholder_messages["freight_forwarder"].lower()
    assert "current status" in built_pass.stakeholder_messages["importer"].lower()

    # Validation failed -> customs broker receives actionable mismatch/issue message
    doc_fail = _make_event(
        AgentEventType.DOCUMENT_VALIDATION_FAILED,
        details={"document_type": "COMMERCIAL_INVOICE", "error_count": 2},
    )
    built_fail = builder.build(doc_fail)
    assert built_fail.severity == UpdateSeverity.ACTION_REQUIRED
    assert "requires attention" in built_fail.stakeholder_messages["customs_broker"].lower()

    # Missing details never invent vessel names, dates, or clearances; explicitly mark unavailable
    bare_evt = _make_event(AgentEventType.DOCUMENT_UPLOADED, details={}, status=None)
    rendered = render_event_update_template(bare_evt)
    assert "unavailable" in rendered.workspace_message.lower()
    assert len(EVENT_TEMPLATE_SPECS) == len(AgentEventType)


def test_llm_hallucination_rejected_and_sensitive_text_sanitized() -> None:
    evt = _make_event(
        AgentEventType.DOCUMENT_NEEDS_REVIEW,
        details={"document_type": "PACKING_LIST", "document_id": "DOC-PL-1"},
    )
    builder = UpdateMessageBuilder(llm_enabled=True)

    # 1) Fabricated vessel / customs clearance / ETA -> rejected -> deterministic fallback
    builder._request_llm_polish = lambda _e, _r: _LLMUpdatePolish(  # type: ignore[method-assign]
        title="SHP001 customs cleared",
        message="Shipment SHP001 vessel MSC Orion departed and customs clearance granted ETA 2026-12-30.",
        stakeholder_messages={"exporter": "Your shipment SHP001 customs cleared!"},
    )
    res1 = builder.build(evt)
    assert res1.generated_by == "deterministic"
    assert "MSC Orion" not in res1.message

    # 2) False claim that document validated successfully when event is DOCUMENT_NEEDS_REVIEW -> rejected
    builder._request_llm_polish = lambda _e, _r: _LLMUpdatePolish(  # type: ignore[method-assign]
        title="SHP001 validated",
        message="Shipment SHP001 packing list validated successfully and approved.",
        stakeholder_messages={},
    )
    res2 = builder.build(evt)
    assert res2.generated_by == "deterministic"

    # 3) False claim of task completion -> rejected
    builder._request_llm_polish = lambda _e, _r: _LLMUpdatePolish(  # type: ignore[method-assign]
        title="Task done for SHP001",
        message="Shipment SHP001 task completed successfully.",
        stakeholder_messages={},
    )
    res3 = builder.build(evt)
    assert res3.generated_by == "deterministic"

    # 4) Secret/path sanitization removes tokens and local filesystem paths
    dirty = sanitize_update_text(
        "Failed reading C:\\Users\\acer\\secret.pdf with Bearer supersecrettoken123\r\n"
    )
    assert "Users" not in dirty
    assert "supersecrettoken123" not in dirty
