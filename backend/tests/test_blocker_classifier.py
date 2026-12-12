"""Tests for deterministic BlockerClassifier severity and risk-nature assignment."""

from __future__ import annotations

from app.blocker_classifier import BlockerClassifier
from app.schemas import BlockerCandidate, BlockerCategory, BlockerRiskNature, BlockerSeverity


def test_severity_classification_rules_and_imminent_escalation() -> None:
    classifier = BlockerClassifier()

    # Non-imminent validation failure -> HIGH
    candidate = BlockerCandidate(
        shipment_id="SHP001",
        category=BlockerCategory.DOCUMENT_BLOCKER,
        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
        title="Invoice failed validation",
        description="Missing total value",
        source_type="document",
        source_id="DOC-1",
        recommended_action="Fix invoice",
        detection_rule_id="DOC_VALIDATION_FAILED",
        is_imminent_milestone=False,
        is_required_workflow_step=True,
    )
    classified = classifier.classify(candidate)
    assert classified.severity == BlockerSeverity.HIGH
    assert classified.risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER

    # Imminent milestone + required step -> CRITICAL
    imminent = classifier.classify(candidate.model_copy(update={"is_imminent_milestone": True}))
    assert imminent.severity == BlockerSeverity.CRITICAL

    # Needs review -> LOW potential_risk (not treated as confirmed blocker)
    review_cand = classifier.classify(
        BlockerCandidate(
            shipment_id="SHP001",
            category=BlockerCategory.DOCUMENT_BLOCKER,
            risk_nature=BlockerRiskNature.POTENTIAL_RISK,
            title="Document needs review",
            description="Low confidence OCR field",
            source_type="document",
            source_id="DOC-2",
            recommended_action="Review field",
            detection_rule_id="DOC_NEEDS_REVIEW",
            is_imminent_milestone=True,
            is_required_workflow_step=False,
        )
    )
    assert review_cand.severity == BlockerSeverity.LOW
    assert review_cand.risk_nature == BlockerRiskNature.POTENTIAL_RISK

    # Pending partner beyond threshold -> MEDIUM
    pending_collab = classifier.classify(
        BlockerCandidate(
            shipment_id="SHP001",
            category=BlockerCategory.LOGISTICS_BLOCKER,
            risk_nature=BlockerRiskNature.POTENTIAL_RISK,
            title="Pending invitation",
            description="Pending >48h",
            source_type="collaboration",
            source_id="COL-1",
            recommended_action="Follow up",
            detection_rule_id="COLLAB_INVITATION_OVERDUE",
        )
    )
    assert pending_collab.severity == BlockerSeverity.MEDIUM

    # Advisory date warning -> INFO; deterministic rule ignores any pre-injected CRITICAL label when rule isn't critical
    advisory_info = classifier.classify(
        BlockerCandidate(
            shipment_id="SHP001",
            category=BlockerCategory.SHIPMENT_INFORMATION_BLOCKER,
            severity=BlockerSeverity.CRITICAL,
            risk_nature=BlockerRiskNature.INFORMATIONAL_WARNING,
            title="Cargo ready date passed",
            description="Ready date in past",
            source_type="shipment_plan",
            source_id="SHP001",
            recommended_action="Confirm ready date",
            detection_rule_id="SHIPMENT_READY_DATE_PASSED",
        )
    )
    assert advisory_info.severity == BlockerSeverity.INFO
    assert advisory_info.risk_nature == BlockerRiskNature.INFORMATIONAL_WARNING
