"""Deterministic shipment coordination planner producing explainable, bounded decisions."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, FrozenSet, List, Literal, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import (
    AgentEvent,
    AgentEventType,
    AgentName,
    BlockerCategory,
    BlockerRecord,
    BlockerRiskNature,
    BlockerSeverity,
    BlockerStatus,
    CollaborationRecord,
    CollaborationStatus,
    CoordinationPhase,
    CoordinationPlanEvaluation,
    DocumentMetadata,
    DocumentStatus,
    DocumentType,
    DocumentValidationResult,
    EventDelivery,
    LogisticsPlanResponse,
    OutboxStatus,
    PlanningStatus,
    ShipmentCoordinationDecision,
    ShipmentCoordinationState,
    ShipmentDocumentRequirementsRecord,
    ShipmentTaskRecord,
    TaskStatus,
    ValidationIssueType,
    WorkflowEventOutboxRecord,
)

ACTIVE_BLOCKER_STATUSES: FrozenSet[BlockerStatus] = frozenset(
    {
        BlockerStatus.OPEN,
        BlockerStatus.ACKNOWLEDGED,
        BlockerStatus.IN_PROGRESS,
        BlockerStatus.REOPENED,
        BlockerStatus.ESCALATED,
    }
)

BLOCKER_LIFECYCLE_EVENTS: FrozenSet[AgentEventType] = frozenset(
    {
        AgentEventType.BLOCKER_DETECTED,
        AgentEventType.BLOCKER_UPDATED,
        AgentEventType.BLOCKER_ACKNOWLEDGED,
        AgentEventType.BLOCKER_RESOLVED,
        AgentEventType.BLOCKER_DISMISSED,
        AgentEventType.BLOCKER_ESCALATED,
        AgentEventType.BLOCKER_REOPENED,
    }
)

_PRIORITY_ORDER: Dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
}

_FORBIDDEN_EXECUTION_CLAIMS: Tuple[str, ...] = (
    "customs cleared",
    "booking confirmed",
    "shipment completed",
    "shipment delivered",
    "physically delivered",
    "vessel departed",
    "vessel arrived",
)


class _LLMDecisionExplanation(BaseModel):
    """Strict schema validated when LLM_ENABLED polishes a decision explanation."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=5, max_length=600)


@dataclass
class ShipmentCoordinationContext:
    """Single-shipment context assembled strictly from persisted records."""

    shipment_id: str
    plan: Optional[LogisticsPlanResponse] = None
    documents: List[DocumentMetadata] = field(default_factory=list)
    document_validations: Dict[str, DocumentValidationResult] = field(default_factory=dict)
    requirements: Optional[ShipmentDocumentRequirementsRecord] = None
    missing_document_types: List[DocumentType] = field(default_factory=list)
    blockers: List[BlockerRecord] = field(default_factory=list)
    collaborations: List[CollaborationRecord] = field(default_factory=list)
    tasks: List[ShipmentTaskRecord] = field(default_factory=list)
    outbox_records: List[WorkflowEventOutboxRecord] = field(default_factory=list)
    pending_deliveries: Dict[str, List[EventDelivery]] = field(default_factory=dict)
    previous_state: Optional[ShipmentCoordinationState] = None
    now: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class CoordinatorPlanner:
    """Determines coordination phase and bounded agent delegation decisions for a shipment."""

    def __init__(
        self,
        *,
        llm_enabled: Optional[bool] = None,
        max_decisions: int = 15,
    ) -> None:
        if llm_enabled is None:
            self.llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        else:
            self.llm_enabled = llm_enabled
        self.max_decisions = max(1, min(50, int(max_decisions)))

    @staticmethod
    def _filter_shipment_scoped(context: ShipmentCoordinationContext) -> Tuple[
        List[DocumentMetadata],
        List[BlockerRecord],
        List[CollaborationRecord],
        List[ShipmentTaskRecord],
        List[WorkflowEventOutboxRecord],
        Dict[str, List[EventDelivery]],
        List[str],
    ]:
        """Verify strictly that no foreign shipment records enter coordination logic."""
        sid = context.shipment_id
        warnings: List[str] = []

        docs = [d for d in context.documents if d.shipment_id == sid]
        if len(docs) != len(context.documents):
            warnings.append("Ignored cross-shipment document records outside shipment scope.")

        blockers = [b for b in context.blockers if b.shipment_id == sid]
        if len(blockers) != len(context.blockers):
            warnings.append("Ignored cross-shipment blocker records outside shipment scope.")

        collabs = [c for c in context.collaborations if c.shipment_id == sid]
        if len(collabs) != len(context.collaborations):
            warnings.append("Ignored cross-shipment collaboration records outside shipment scope.")

        tasks = [t for t in context.tasks if t.shipment_id == sid]
        if len(tasks) != len(context.tasks):
            warnings.append("Ignored cross-shipment task records outside shipment scope.")

        outbox = [o for o in context.outbox_records if o.shipment_id == sid]
        if len(outbox) != len(context.outbox_records):
            warnings.append("Ignored cross-shipment outbox records outside shipment scope.")

        filtered_dlvs: Dict[str, List[EventDelivery]] = {}
        for agent_key, dlvs in context.pending_deliveries.items():
            scoped = [d for d in dlvs if d.shipment_id == sid]
            if len(scoped) != len(dlvs):
                warnings.append(
                    f"Ignored cross-shipment pending deliveries for '{agent_key}'."
                )
            filtered_dlvs[agent_key] = scoped

        return docs, blockers, collabs, tasks, outbox, filtered_dlvs, warnings

    @staticmethod
    def _has_conflicting_info(
        plan: Optional[LogisticsPlanResponse],
        docs: Sequence[DocumentMetadata],
        validations: Dict[str, DocumentValidationResult],
        blockers: Sequence[BlockerRecord],
    ) -> Tuple[bool, List[str]]:
        evidence: List[str] = []
        if plan is not None and plan.shipment_id:
            for doc in docs:
                val = validations.get(doc.document_id)
                if val is None:
                    continue
                for err in val.errors:
                    if err.issue_type == ValidationIssueType.SHIPMENT_DATA_MISMATCH:
                        evidence.append(
                            f"doc_mismatch:{doc.document_id}(field={err.field_name or 'unknown'})"
                        )
        for blk in blockers:
            if (
                blk.status in ACTIVE_BLOCKER_STATUSES
                and blk.category == BlockerCategory.SHIPMENT_INFORMATION_BLOCKER
            ):
                evidence.append(f"blocker:{blk.blocker_id}(category={blk.category.value})")
        return (len(evidence) > 0), evidence

    def _maybe_polish_reason(
        self, decision: ShipmentCoordinationDecision, deterministic_reason: str
    ) -> Tuple[str, Literal["deterministic", "llm_explained"]]:
        """Optionally refine explanation prose while strictly forbidding hallucinated execution claims."""
        if not self.llm_enabled:
            return deterministic_reason, "deterministic"
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            return deterministic_reason, "deterministic"
        try:
            from openai import OpenAI  # type: ignore import-not-found
        except ImportError:
            return deterministic_reason, "deterministic"

        try:
            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            )
            resp = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                max_tokens=160,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Return JSON {\"reason\": \"...\"} concisely explaining the logistics coordination "
                            "decision using ONLY facts present in the input JSON. Never claim booking confirmation, "
                            "customs clearance, vessel departure, or shipment completion."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "responsible_agent": decision.responsible_agent.value,
                                "action_taken": decision.action_taken,
                                "priority": decision.priority,
                                "deterministic_reason": deterministic_reason,
                                "evidence": decision.evidence,
                            }
                        ),
                    },
                ],
            )
            raw = (resp.choices[0].message.content or "").strip()
            parsed = _LLMDecisionExplanation.model_validate_json(raw)
            lowered = parsed.reason.lower()
            det_lower = deterministic_reason.lower()
            for bad in _FORBIDDEN_EXECUTION_CLAIMS:
                if bad in lowered and bad not in det_lower:
                    return deterministic_reason, "deterministic"
            # Reject ungrounded identifiers containing digits not in deterministic input
            det_tokens = set(re.findall(r"[A-Z]{2,}-\w+|\d+", deterministic_reason + " ".join(decision.evidence)))
            llm_tokens = set(re.findall(r"[A-Z]{2,}-\w+", parsed.reason))
            if not llm_tokens.issubset(det_tokens):
                return deterministic_reason, "deterministic"
            return parsed.reason, "llm_explained"
        except Exception:
            return deterministic_reason, "deterministic"

    def evaluate(
        self,
        context: ShipmentCoordinationContext,
        *,
        event: Optional[AgentEvent] = None,
    ) -> CoordinationPlanEvaluation:
        """Inspect shipment state and produce bounded, explainable coordination decisions."""
        sid = context.shipment_id
        current_date = context.now.astimezone(timezone.utc).date()
        docs, blockers, collabs, tasks, outbox, dlvs_by_agent, warnings = (
            self._filter_shipment_scoped(context)
        )

        # Strict shipment boundary guard for incoming event
        if event is not None and event.shipment_id != sid:
            return CoordinationPlanEvaluation(
                shipment_id=sid,
                recommended_phase=(
                    context.previous_state.coordination_phase
                    if context.previous_state is not None
                    else CoordinationPhase.INITIALIZED
                ),
                decisions=[
                    ShipmentCoordinationDecision(
                        event_id=event.event_id,
                        shipment_id=sid,
                        event_type=event.event_type.value,
                        responsible_agent=AgentName.COORDINATOR_AGENT,
                        action_taken="skip_cross_shipment_event",
                        priority="info",
                        reason=(
                            f"Rejected event '{event.event_id}' because event.shipment_id "
                            f"'{event.shipment_id}' does not match target '{sid}'."
                        ),
                        evidence=[f"event:{event.event_id}(shipment_id={event.shipment_id})"],
                        skipped_reason="Cross-shipment event mismatch",
                    )
                ],
                warnings=["Cross-shipment event rejected to preserve shipment isolation."],
                evaluated_at=context.now,
            )

        # Partition persisted state counters deterministically
        active_blockers = [b for b in blockers if b.status in ACTIVE_BLOCKER_STATUSES]
        critical_blockers = [
            b
            for b in active_blockers
            if b.severity in {BlockerSeverity.CRITICAL, BlockerSeverity.HIGH}
            or b.risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER
        ]
        uploaded_docs = [d for d in docs if d.processing_status == DocumentStatus.UPLOADED]
        failed_docs = [
            d
            for d in docs
            if d.processing_status
            in {
                DocumentStatus.VALIDATION_FAILED,
                DocumentStatus.PROCESSING_FAILED,
                DocumentStatus.QUARANTINED,
                DocumentStatus.REJECTED,
            }
        ]
        review_docs = [d for d in docs if d.processing_status == DocumentStatus.NEEDS_REVIEW]
        doc_issues_count = len(failed_docs) + len(review_docs) + len(context.missing_document_types)

        accepted_collabs = [c for c in collabs if c.status == CollaborationStatus.ACCEPTED]
        invited_collabs = [c for c in collabs if c.status == CollaborationStatus.INVITED]
        rejected_collabs = [c for c in collabs if c.status == CollaborationStatus.REJECTED]
        accepted_roles = {c.partner_service_type for c in accepted_collabs}
        unreplaced_rejected = [
            c for c in rejected_collabs if c.partner_service_type not in accepted_roles
        ]

        non_terminal_tasks = [
            t for t in tasks if t.status not in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}
        ]
        completed_tasks = [t for t in tasks if t.status == TaskStatus.COMPLETED]
        overdue_tasks = [
            t
            for t in non_terminal_tasks
            if t.due_date is not None and t.due_date < current_date
        ]
        blocked_or_failed_tasks = [
            t for t in non_terminal_tasks if t.status in {TaskStatus.BLOCKED, TaskStatus.FAILED}
        ]

        failed_outbox = [o for o in outbox if o.status == OutboxStatus.PUBLISH_FAILED]
        pending_counts = {agent: len(items) for agent, items in dlvs_by_agent.items()}

        has_incomplete_plan = (
            context.plan is None
            or context.plan.planning_status
            in {PlanningStatus.NEEDS_CLARIFICATION, PlanningStatus.NO_VIABLE_OPTIONS}
            or not context.plan.shipment_analysis.is_complete_for_planning
        )
        has_conflict, conflict_evidence = self._has_conflicting_info(
            context.plan, docs, context.document_validations, blockers
        )

        # Determine internal multi-agent coordination phase (NEVER physical shipment execution status)
        if context.plan is None:
            phase = CoordinationPhase.INITIALIZED
        elif (
            critical_blockers
            or failed_docs
            or overdue_tasks
            or blocked_or_failed_tasks
            or failed_outbox
            or has_incomplete_plan
            or has_conflict
        ):
            phase = CoordinationPhase.ATTENTION_REQUIRED
        elif (
            uploaded_docs
            or review_docs
            or context.missing_document_types
            or invited_collabs
            or unreplaced_rejected
            or non_terminal_tasks
            or any(count > 0 for count in pending_counts.values())
        ):
            phase = CoordinationPhase.AWAITING_ACTION
        elif not docs and not collabs and not tasks and not blockers:
            phase = CoordinationPhase.PLANNING_READY
        else:
            phase = CoordinationPhase.COORDINATION_ACTIVE

        decisions: List[ShipmentCoordinationDecision] = []
        seen_keys: Set[Tuple[str, str, Tuple[str, ...]]] = set()
        evt_id = event.event_id if event is not None else f"EVAL-{sid}"
        evt_type = event.event_type.value if event is not None else "CONTEXT_EVALUATION"

        def _add_decision(
            *,
            responsible_agent: AgentName,
            action_taken: str,
            priority: Literal["critical", "high", "medium", "low", "info"],
            reason: str,
            evidence: List[str],
            triggered_steps: Optional[List[str]] = None,
            skipped_reason: Optional[str] = None,
        ) -> None:
            dedup_sig = (
                responsible_agent.value,
                action_taken,
                tuple(sorted(evidence)),
            )
            if dedup_sig in seen_keys:
                return
            seen_keys.add(dedup_sig)
            draft = ShipmentCoordinationDecision(
                event_id=evt_id,
                shipment_id=sid,
                event_type=evt_type,
                responsible_agent=responsible_agent,
                action_taken=action_taken,
                priority=priority,
                reason=reason,
                evidence=evidence,
                recommended_phase=phase,
                triggered_steps=triggered_steps or [],
                skipped_reason=skipped_reason,
            )
            polished_reason, origin = self._maybe_polish_reason(draft, reason)
            decisions.append(
                draft.model_copy(
                    update={"reason": polished_reason, "decision_origin": origin}
                )
            )

        # Self-loop guard: never re-route Coordinator-originated events back into cycles
        if event is not None and event.source_agent == AgentName.COORDINATOR_AGENT:
            _add_decision(
                responsible_agent=AgentName.COORDINATOR_AGENT,
                action_taken="skip_circular_coordinator_event",
                priority="info",
                reason=(
                    f"Event '{event.event_id}' originated from coordinator_agent; skipping to prevent loops."
                ),
                evidence=[f"event:{event.event_id}(source=coordinator_agent)"],
                skipped_reason="Circular self-triggered Coordinator event ignored",
            )
            return CoordinationPlanEvaluation(
                shipment_id=sid,
                recommended_phase=phase,
                decisions=decisions,
                open_blocker_count=len(active_blockers),
                critical_blocker_count=len(critical_blockers),
                document_issue_count=doc_issues_count,
                unprocessed_document_ids=[d.document_id for d in uploaded_docs],
                missing_document_types=[dt.value for dt in context.missing_document_types],
                accepted_partner_count=len(accepted_collabs),
                invited_partner_count=len(invited_collabs),
                rejected_partner_count=len(rejected_collabs),
                open_task_count=len(non_terminal_tasks),
                overdue_task_count=len(overdue_tasks),
                completed_task_count=len(completed_tasks),
                failed_outbox_count=len(failed_outbox),
                has_incomplete_planning_info=has_incomplete_plan,
                has_conflicting_info=has_conflict,
                pending_delivery_counts=pending_counts,
                warnings=warnings,
                evaluated_at=context.now,
            )

        # 1. Incomplete or conflicting shipment information -> Logistics Planning Agent
        if context.plan is None:
            _add_decision(
                responsible_agent=AgentName.LOGISTICS_PLANNING_AGENT,
                action_taken="generate_initial_shipment_plan",
                priority="high",
                reason=f"No logistics plan exists for shipment '{sid}'; planning is required.",
                evidence=[f"plan:{sid}(status=missing)"],
                triggered_steps=[f"planning_agent:generate_plan:{sid}"],
            )
        elif has_incomplete_plan:
            missing_f = list(context.plan.shipment_analysis.missing_information)
            _add_decision(
                responsible_agent=AgentName.LOGISTICS_PLANNING_AGENT,
                action_taken="request_shipment_clarification",
                priority="high",
                reason=(
                    f"Logistics plan for '{sid}' has status '{context.plan.planning_status.value}' "
                    f"with incomplete planning details ({missing_f or ['port/route gaps']})."
                ),
                evidence=[
                    f"plan:{sid}(status={context.plan.planning_status.value}, "
                    f"missing_information={','.join(missing_f) if missing_f else 'none'})"
                ],
                triggered_steps=[f"planning_agent:clarify:{sid}"],
            )

        if has_conflict:
            _add_decision(
                responsible_agent=AgentName.BLOCKER_AGENT,
                action_taken="reconcile_conflicting_shipment_information",
                priority="critical",
                reason=(
                    f"Conflicting shipment data detected for '{sid}'; blocker and exporter review required."
                ),
                evidence=conflict_evidence,
                triggered_steps=[f"blocker_agent:analyze:{sid}"],
            )

        # 2. Unprocessed uploaded documents -> Document Agent (strictly shipment-scoped & status-checked)
        for doc in uploaded_docs:
            _add_decision(
                responsible_agent=AgentName.DOCUMENT_AGENT,
                action_taken="process_uploaded_document",
                priority="medium",
                reason=(
                    f"Document '{doc.document_id}' ({doc.original_filename}) is in 'uploaded' status "
                    f"and ready for classification, extraction, and validation."
                ),
                evidence=[
                    f"document:{doc.document_id}(shipment={doc.shipment_id},status={doc.processing_status.value})"
                ],
                triggered_steps=[f"document_agent:process_document:{doc.document_id}"],
            )

        # 3. Configured missing document checklist -> Document Agent check + Blocker escalation
        if context.missing_document_types:
            missing_names = [dt.value for dt in context.missing_document_types]
            _add_decision(
                responsible_agent=AgentName.DOCUMENT_AGENT,
                action_taken="flag_missing_required_documents",
                priority="high",
                reason=(
                    f"Configured checklist for shipment '{sid}' is missing required documents: "
                    f"{', '.join(missing_names)}."
                ),
                evidence=[f"requirements:{sid}(missing={','.join(missing_names)})"],
                triggered_steps=[f"document_agent:check_missing:{sid}"],
            )

        # 4. Failed / Needs-review documents -> Document & Blocker guidance
        if failed_docs:
            _add_decision(
                responsible_agent=AgentName.DOCUMENT_AGENT,
                action_taken="resolve_failed_or_quarantined_documents",
                priority="critical"
                if any(
                    d.processing_status in {DocumentStatus.QUARANTINED, DocumentStatus.PROCESSING_FAILED}
                    for d in failed_docs
                )
                else "high",
                reason=(
                    f"{len(failed_docs)} document(s) for shipment '{sid}' failed validation, processing, "
                    "or security screening and require correction or re-upload."
                ),
                evidence=[
                    f"document:{d.document_id}(status={d.processing_status.value})"
                    for d in failed_docs
                ],
            )
        if review_docs:
            _add_decision(
                responsible_agent=AgentName.DOCUMENT_AGENT,
                action_taken="complete_human_document_review",
                priority="medium",
                reason=(
                    f"{len(review_docs)} document(s) for shipment '{sid}' require human field review."
                ),
                evidence=[
                    f"document:{d.document_id}(status={d.processing_status.value})"
                    for d in review_docs
                ],
            )

        # 5. Blocker Agent delegation (strictly guarded against circular BLOCKER_* self-triggers)
        is_blocker_origin_event = event is not None and (
            event.source_agent == AgentName.BLOCKER_AGENT
            or event.event_type in BLOCKER_LIFECYCLE_EVENTS
        )
        blocker_pending = dlvs_by_agent.get(AgentName.BLOCKER_AGENT.value, [])
        if is_blocker_origin_event:
            if event is not None:
                _add_decision(
                    responsible_agent=AgentName.COORDINATOR_AGENT,
                    action_taken="record_blocker_lifecycle_without_loop",
                    priority="info",
                    reason=(
                        f"Blocker lifecycle event '{event.event_type.value}' recorded; "
                        "not re-triggering blocker_agent to prevent circular analysis."
                    ),
                    evidence=[f"event:{event.event_id}(type={event.event_type.value})"],
                    skipped_reason="Blocker lifecycle events never re-trigger BlockerAgent",
                )
        elif (
            blocker_pending
            or failed_docs
            or overdue_tasks
            or blocked_or_failed_tasks
            or context.missing_document_types
            or unreplaced_rejected
            or invited_collabs
            or has_incomplete_plan
        ):
            blk_ev: List[str] = []
            blk_ev.extend(
                f"blocker_delivery:{d.delivery_id}(event={d.event_id})" for d in blocker_pending[:5]
            )
            blk_ev.extend(
                f"overdue_task:{t.task_id}(due={t.due_date.isoformat()})" for t in overdue_tasks[:5] if t.due_date
            )
            blk_ev.extend(
                f"blocked_task:{t.task_id}(status={t.status.value})" for t in blocked_or_failed_tasks[:5]
            )
            blk_ev.extend(
                f"rejected_collab:{c.collaboration_id}(role={c.partner_service_type.value})"
                for c in unreplaced_rejected[:5]
            )
            blk_ev.extend(
                f"invited_collab:{c.collaboration_id}(role={c.partner_service_type.value})"
                for c in invited_collabs[:5]
            )
            if not blk_ev:
                blk_ev = [f"shipment:{sid}(blocker_check_required)"]

            if any(b.severity == BlockerSeverity.CRITICAL for b in critical_blockers) or failed_docs:
                blk_prio: Literal["critical", "high", "medium", "low", "info"] = "critical"
            elif overdue_tasks or blocked_or_failed_tasks or unreplaced_rejected or context.missing_document_types:
                blk_prio = "high"
            else:
                blk_prio = "medium"

            _add_decision(
                responsible_agent=AgentName.BLOCKER_AGENT,
                action_taken=(
                    "process_blocker_deliveries" if blocker_pending else "evaluate_shipment_blockers"
                ),
                priority=blk_prio,
                reason=(
                    f"Delegate blocker evaluation to blocker_agent for shipment '{sid}' based on "
                    f"active operational risk signals."
                ),
                evidence=blk_ev,
                triggered_steps=[f"blocker_agent:process_pending_deliveries:{sid}"],
            )

        # Open confirmed/critical blockers already persisted -> surface explicit attention decision
        if critical_blockers:
            _add_decision(
                responsible_agent=AgentName.UPDATE_AGENT,
                action_taken="escalate_active_blocker_notifications",
                priority=(
                    "critical"
                    if any(b.severity == BlockerSeverity.CRITICAL for b in critical_blockers)
                    else "high"
                ),
                reason=(
                    f"Shipment '{sid}' has {len(critical_blockers)} active high/critical or confirmed "
                    "blocker(s); ensure stakeholder notifications are delivered."
                ),
                evidence=[
                    f"blocker:{b.blocker_id}(severity={b.severity.value},status={b.status.value})"
                    for b in critical_blockers[:5]
                ],
                triggered_steps=[f"update_agent:process_pending_deliveries:{sid}"],
            )

        # 6. Pending Update Agent deliveries or update-worthy events -> Update Agent
        update_pending = dlvs_by_agent.get(AgentName.UPDATE_AGENT.value, [])
        if update_pending or (event is not None and event.source_agent != AgentName.UPDATE_AGENT):
            upd_ev = [
                f"update_delivery:{d.delivery_id}(event={d.event_id})" for d in update_pending[:5]
            ]
            if event is not None and not upd_ev:
                upd_ev = [f"event:{event.event_id}(type={event.event_type.value})"]
            _add_decision(
                responsible_agent=AgentName.UPDATE_AGENT,
                action_taken="process_stakeholder_updates",
                priority="high" if (critical_blockers or failed_docs or overdue_tasks) else "medium",
                reason=(
                    f"Delegate stakeholder update generation and in-app notification delivery for "
                    f"shipment '{sid}' to update_agent."
                ),
                evidence=upd_ev,
                triggered_steps=[f"update_agent:process_pending_deliveries:{sid}"],
            )

        # 7. Failed transactional workflow outbox items -> Coordinator outbox retry
        if failed_outbox:
            _add_decision(
                responsible_agent=AgentName.COORDINATOR_AGENT,
                action_taken="retry_failed_workflow_outbox",
                priority="high",
                reason=(
                    f"{len(failed_outbox)} workflow event outbox record(s) failed publication for "
                    f"shipment '{sid}' and require idempotent retry."
                ),
                evidence=[
                    f"outbox:{o.outbox_id}(status={o.status.value})" for o in failed_outbox[:5]
                ],
                triggered_steps=[f"coordinator_service:retry_failed_outbox:{sid}"],
            )

        # 8. Overdue / active non-terminal tasks summary decision when no blocker event pending
        if non_terminal_tasks and not overdue_tasks and not blocked_or_failed_tasks:
            _add_decision(
                responsible_agent=AgentName.COORDINATOR_AGENT,
                action_taken="monitor_open_tasks_and_collaborations",
                priority="low",
                reason=(
                    f"Monitoring {len(non_terminal_tasks)} active task(s) and "
                    f"{len(accepted_collabs)} accepted partner(s) for shipment '{sid}'."
                ),
                evidence=[f"task:{t.task_id}(status={t.status.value})" for t in non_terminal_tasks[:5]],
            )

        # Sort deterministically by priority and bound output size
        decisions.sort(key=lambda d: (_PRIORITY_ORDER.get(d.priority, 99), d.action_taken))
        if len(decisions) > self.max_decisions:
            warnings.append(
                f"Decisions bounded to {self.max_decisions} items (truncated {len(decisions) - self.max_decisions})."
            )
            decisions = decisions[: self.max_decisions]

        return CoordinationPlanEvaluation(
            shipment_id=sid,
            recommended_phase=phase,
            decisions=decisions,
            open_blocker_count=len(active_blockers),
            critical_blocker_count=len(critical_blockers),
            document_issue_count=doc_issues_count,
            unprocessed_document_ids=[d.document_id for d in uploaded_docs],
            missing_document_types=[dt.value for dt in context.missing_document_types],
            accepted_partner_count=len(accepted_collabs),
            invited_partner_count=len(invited_collabs),
            rejected_partner_count=len(rejected_collabs),
            open_task_count=len(non_terminal_tasks),
            overdue_task_count=len(overdue_tasks),
            completed_task_count=len(completed_tasks),
            failed_outbox_count=len(failed_outbox),
            has_incomplete_planning_info=has_incomplete_plan,
            has_conflicting_info=has_conflict,
            pending_delivery_counts=pending_counts,
            warnings=warnings,
            evaluated_at=context.now,
        )
