"""Tests for BlockerAnalyzer deterministic fallback and LLM evidence grounding."""

from __future__ import annotations

from app.blocker_analyzer import BlockerAnalyzer, _LLMBlockerAdvice
from app.schemas import (
    BlockerCandidate,
    BlockerCategory,
    BlockerEvidence,
    BlockerRiskNature,
    BlockerSeverity,
)


def _sample_candidate() -> BlockerCandidate:
    return BlockerCandidate(
        shipment_id="SHP001",
        category=BlockerCategory.DOCUMENT_BLOCKER,
        severity=BlockerSeverity.HIGH,
        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
        title="Commercial invoice weight mismatch",
        description="Document DOC-INV-1 gross weight 4000 kg disagrees with plan 5000 kg.",
        source_type="document",
        source_id="DOC-INV-1",
        evidence=[
            BlockerEvidence(
                source_type="document_validation",
                source_id="DOC-INV-1",
                field_or_status="gross_weight",
                observed_value="SHIPMENT_DATA_MISMATCH",
            )
        ],
        responsible_stakeholder_role="exporter",
        recommended_action="Review and correct gross_weight on DOC-INV-1.",
        detection_rule_id="DOC_SHIPMENT_MISMATCH",
    )


def test_deterministic_fallback_when_llm_disabled() -> None:
    analyzer = BlockerAnalyzer(llm_enabled=False)
    rec = analyzer.analyze_candidate(_sample_candidate())

    assert rec.generated_by == "deterministic"
    assert rec.risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER
    assert rec.suggested_stakeholder_role == "exporter"
    assert len(rec.recommended_steps) >= 2
    assert "DOC-INV-1" in rec.suggested_task_title


def test_invalid_or_ungrounded_llm_recommendations_rejected() -> None:
    candidate = _sample_candidate()

    # 1) Invalid stakeholder role rejected -> deterministic fallback
    analyzer = BlockerAnalyzer(llm_enabled=True)
    analyzer._request_llm_advice = lambda _c: _LLMBlockerAdvice(  # type: ignore[method-assign]
        summary="Fix DOC-INV-1 immediately.",
        why_it_matters="Gross weight mismatch blocks filing for SHP001.",
        recommended_steps=["Verify carton weight on DOC-INV-1."],
        suggested_stakeholder_role="external_unverified_hacker",
    )
    res_bad_role = analyzer.analyze_candidate(candidate)
    assert res_bad_role.generated_by == "deterministic"

    # 2) Ungrounded hallucinated LLM text mentioning none of candidate/evidence tokens rejected
    analyzer._request_llm_advice = lambda _c: _LLMBlockerAdvice(  # type: ignore[method-assign]
        summary="Port strike expected in Rotterdam next Tuesday.",
        why_it_matters="Vessel MSC Fantasia will skip berth.",
        recommended_steps=["Book air charter via Frankfurt."],
        suggested_stakeholder_role="exporter",
    )
    res_ungrounded = analyzer.analyze_candidate(candidate)
    assert res_ungrounded.generated_by == "deterministic"

    # 3) Valid grounded LLM response is accepted while keeping risk_nature intact
    analyzer._request_llm_advice = lambda _c: _LLMBlockerAdvice(  # type: ignore[method-assign]
        summary="Correct gross_weight mismatch on DOC-INV-1 before gate-in for SHP001.",
        why_it_matters="Customs manifest check fails when gross_weight disagrees with SHP001 totals.",
        recommended_steps=["Re-weigh cargo and update DOC-INV-1 via review."],
        suggested_stakeholder_role="exporter",
    )
    res_valid = analyzer.analyze_candidate(candidate)
    assert res_valid.generated_by == "llm_assisted"
    assert res_valid.risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER

    # 4) Extra/malicious control fields in LLM payload (e.g. status='RESOLVED') rejected strictly
    assert not hasattr(res_valid, "status")
    assert not hasattr(res_valid, "severity")
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _LLMBlockerAdvice(
            summary="Auto-resolve DOC-INV-1",
            why_it_matters="Done",
            recommended_steps=["Close blocker"],
            status="RESOLVED",
        )
