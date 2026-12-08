"""Transparent, evidence-based severity classification for detected shipment blockers."""

from __future__ import annotations

from typing import Dict, Tuple

from app.schemas import (
    BlockerCandidate,
    BlockerRiskNature,
    BlockerSeverity,
)

# Default rule -> (base_severity, default_risk_nature)
DEFAULT_RULE_SEVERITY_MAP: Dict[str, Tuple[BlockerSeverity, BlockerRiskNature]] = {
    "DOC_QUARANTINED": (BlockerSeverity.CRITICAL, BlockerRiskNature.CONFIRMED_BLOCKER),
    "DOC_REQUIRED_MISSING": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "DOC_VALIDATION_FAILED": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "DOC_SHIPMENT_MISMATCH": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "DOC_PROCESSING_FAILED": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "DOC_NEEDS_REVIEW": (BlockerSeverity.LOW, BlockerRiskNature.POTENTIAL_RISK),
    "TASK_BLOCKED": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "TASK_FAILED": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "TASK_OVERDUE": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "TASK_HIGH_PRIORITY_PENDING": (BlockerSeverity.LOW, BlockerRiskNature.POTENTIAL_RISK),
    "COLLAB_INVITATION_REJECTED": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "COLLAB_INVITATION_OVERDUE": (BlockerSeverity.MEDIUM, BlockerRiskNature.POTENTIAL_RISK),
    "COLLAB_REQUIRED_ROLE_MISSING": (BlockerSeverity.MEDIUM, BlockerRiskNature.POTENTIAL_RISK),
    "SHIPMENT_INFO_MISSING": (BlockerSeverity.HIGH, BlockerRiskNature.CONFIRMED_BLOCKER),
    "SHIPMENT_NEEDS_CLARIFICATION": (BlockerSeverity.MEDIUM, BlockerRiskNature.POTENTIAL_RISK),
    "SHIPMENT_READY_DATE_PASSED": (BlockerSeverity.INFO, BlockerRiskNature.INFORMATIONAL_WARNING),
}


class BlockerClassifier:
    """Deterministic classifier assigning BlockerSeverity and BlockerRiskNature from evidence."""

    def __init__(
        self,
        *,
        rule_map: Dict[str, Tuple[BlockerSeverity, BlockerRiskNature]] | None = None,
    ) -> None:
        self.rule_map = dict(rule_map or DEFAULT_RULE_SEVERITY_MAP)

    def classify(self, candidate: BlockerCandidate) -> BlockerCandidate:
        """Return candidate annotated with transparent severity and risk_nature (never CRITICAL via LLM)."""
        base_severity, default_risk = self.rule_map.get(
            candidate.detection_rule_id,
            (BlockerSeverity.MEDIUM, candidate.risk_nature),
        )
        risk_nature = candidate.risk_nature or default_risk

        severity = base_severity
        # Escalate confirmed blockers to CRITICAL only when deterministic imminent-milestone evidence exists
        if (
            risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER
            and candidate.is_imminent_milestone
            and candidate.is_required_workflow_step
            and severity == BlockerSeverity.HIGH
        ):
            severity = BlockerSeverity.CRITICAL

        return candidate.model_copy(
            update={
                "severity": severity,
                "risk_nature": risk_nature,
            }
        )
