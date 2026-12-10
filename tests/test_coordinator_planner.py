"""Stage 9.3b tests for deterministic CoordinatorPlanner decisions, safety, and isolation."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from app.coordinator_planner import CoordinatorPlanner, ShipmentCoordinationContext
from app.schemas import (
    AgentEvent,
    AgentEventPayload,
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
    DocumentMetadata,
    DocumentStatus,
    DocumentType,
    DocumentValidationResult,
    DocumentValidationStatus,
    EventDelivery,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentDocumentRequirementsRecord,
    ShipmentTaskRecord,
    TaskStatus,
    ValidationIssue,
    ValidationIssueType,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def _plan(
    shipment_id: str = "SHP001",
    *,
    status: PlanningStatus = PlanningStatus.RECOMMENDATIONS_GENERATED,
    complete: bool = True,
    missing_fields: list[str] | None = None,
) -> LogisticsPlanResponse:
    return LogisticsPlanResponse(
        shipment_id=shipment_id,
        exporter_id="EXP001",
        planning_status=status,
        shipment_analysis=ShipmentAnalysis(
            cargo_type="Electronic components",
            cargo_category="electronics",
            recommended_mode="sea",
            mode_recommendation_reason="Sea LCL",
            package_count=100,
            total_weight_kg=5000.0,
            is_complete_for_planning=complete,
            missing_information=missing_fields or [],
        ),
    )


def test_coordination_phase_progression_never_changes_physical_shipment_status() -> None:
    planner = CoordinatorPlanner(llm_enabled=False)

    # 1) Missing plan -> INITIALIZED + delegate plan generation
    eval_init = planner.evaluate(ShipmentCoordinationContext(shipment_id="SHP001", now=NOW))
    assert eval_init.recommended_phase == CoordinationPhase.INITIALIZED
    assert eval_init.decisions[0].responsible_agent == AgentName.LOGISTICS_PLANNING_AGENT
    assert eval_init.decisions[0].action_taken == "generate_initial_shipment_plan"

    # 2) Valid plan alone -> PLANNING_READY
    eval_ready = planner.evaluate(
        ShipmentCoordinationContext(shipment_id="SHP001", plan=_plan(), now=NOW)
    )
    assert eval_ready.recommended_phase == CoordinationPhase.PLANNING_READY
    assert eval_ready.decisions == []

    # 3) Completed task & validated doc -> COORDINATION_ACTIVE (NEVER completed/cleared/delivered)
    plan = _plan()
    done_task = ShipmentTaskRecord(
        task_id="TSK-DONE",
        shipment_id="SHP001",
        title="Prepare invoice",
        created_by="EXP001",
        status=TaskStatus.COMPLETED,
        due_date=date(2026, 12, 1),
    )
    valid_doc = DocumentMetadata(
        document_id="DOC-OK",
        shipment_id="SHP001",
        original_filename="inv.pdf",
        file_format="pdf",
        mime_type="application/pdf",
        file_size=1200,
        checksum_sha256="a" * 64,
        uploaded_by="EXP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        processing_status=DocumentStatus.VALIDATION_PASSED,
        validation_status=DocumentValidationStatus.PASSED,
    )
    eval_active = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=plan,
            documents=[valid_doc],
            tasks=[done_task],
            now=NOW,
        )
    )
    assert eval_active.recommended_phase == CoordinationPhase.COORDINATION_ACTIVE
    assert eval_active.completed_task_count == 1
    assert eval_active.overdue_task_count == 0
    assert eval_active.advisory_scope == "agent_coordination_only"
    assert "never confirms" in eval_active.disclaimer.lower()
    assert plan.planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED


def test_missing_and_conflicting_shipment_information_decisions() -> None:
    planner = CoordinatorPlanner(llm_enabled=False)
    incomplete_plan = _plan(
        status=PlanningStatus.NEEDS_CLARIFICATION,
        complete=False,
        missing_fields=["dimensions", "cargo_ready_date"],
    )
    mismatch_doc = DocumentMetadata(
        document_id="DOC-MIS",
        shipment_id="SHP001",
        original_filename="inv.pdf",
        file_format="pdf",
        mime_type="application/pdf",
        file_size=900,
        checksum_sha256="b" * 64,
        uploaded_by="EXP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        processing_status=DocumentStatus.VALIDATION_FAILED,
        validation_status=DocumentValidationStatus.FAILED,
    )
    mismatch_val = DocumentValidationResult(
        document_id="DOC-MIS",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        passed=False,
        validation_status=DocumentValidationStatus.FAILED,
        errors=[
            ValidationIssue(
                issue_type=ValidationIssueType.SHIPMENT_DATA_MISMATCH,
                field_name="gross_weight",
                severity="error",
                message="Invoice gross weight 8000 kg conflicts with shipment 5000 kg.",
            )
        ],
    )
    res = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=incomplete_plan,
            documents=[mismatch_doc],
            document_validations={"DOC-MIS": mismatch_val},
            now=NOW,
        )
    )
    assert res.recommended_phase == CoordinationPhase.ATTENTION_REQUIRED
    assert res.has_incomplete_planning_info is True
    assert res.has_conflicting_info is True
    agents_actions = {(d.responsible_agent, d.action_taken) for d in res.decisions}
    assert (AgentName.LOGISTICS_PLANNING_AGENT, "request_shipment_clarification") in agents_actions
    assert (AgentName.BLOCKER_AGENT, "reconcile_conflicting_shipment_information") in agents_actions
    conflict_dec = next(
        d for d in res.decisions if d.action_taken == "reconcile_conflicting_shipment_information"
    )
    assert conflict_dec.priority == "critical"
    assert "doc_mismatch:DOC-MIS(field=gross_weight)" in conflict_dec.evidence


def test_open_critical_blockers_pending_docs_rejected_invited_collabs_and_overdue_tasks() -> None:
    planner = CoordinatorPlanner(llm_enabled=False)

    # 1) Uploaded doc + missing required doc + invited & rejected partner + overdue task + critical blocker
    uploaded_doc = DocumentMetadata(
        document_id="DOC-UP-1",
        shipment_id="SHP001",
        original_filename="packing_list.pdf",
        file_format="pdf",
        mime_type="application/pdf",
        file_size=500,
        checksum_sha256="c" * 64,
        uploaded_by="EXP001",
        processing_status=DocumentStatus.UPLOADED,
    )
    reqs = ShipmentDocumentRequirementsRecord(
        shipment_id="SHP001",
        required_document_types=[DocumentType.COMMERCIAL_INVOICE, DocumentType.PACKING_LIST],
        missing_document_types=[DocumentType.COMMERCIAL_INVOICE],
        configured_by="EXP001",
    )
    blocker = BlockerRecord(
        blocker_id="BLK-CRIT-1",
        shipment_id="SHP001",
        fingerprint="fp-crit",
        category=BlockerCategory.CUSTOMS_BLOCKER,
        severity=BlockerSeverity.CRITICAL,
        risk_nature=BlockerRiskNature.CONFIRMED_BLOCKER,
        title="Customs clearance task overdue",
        description="Task past due date",
        source_type="task",
        source_id="TSK-OVR-1",
        recommended_action="Complete customs declaration",
        status=BlockerStatus.OPEN,
        detection_rule_id="TASK_OVERDUE",
        correlation_id="COR-1",
    )
    overdue_task = ShipmentTaskRecord(
        task_id="TSK-OVR-1",
        shipment_id="SHP001",
        title="Submit customs declaration",
        created_by="EXP001",
        status=TaskStatus.IN_PROGRESS,
        due_date=date(2026, 12, 5),
    )
    invited_col = CollaborationRecord(
        collaboration_id="COL-INV-1",
        shipment_id="SHP001",
        exporter_id="EXP001",
        partner_id="PTR-FF-001",
        partner_user_id="USR-FF-1",
        partner_name="Forwarder A",
        partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
        requested_responsibility="Forwarding",
        invited_by="EXP001",
        status=CollaborationStatus.INVITED,
    )
    rejected_col = CollaborationRecord(
        collaboration_id="COL-REJ-1",
        shipment_id="SHP001",
        exporter_id="EXP001",
        partner_id="PTR-CB-001",
        partner_user_id="USR-CB-1",
        partner_name="Broker B",
        partner_service_type=PartnerServiceType.ORIGIN_CUSTOMS_BROKER,
        requested_responsibility="Origin customs",
        invited_by="EXP001",
        status=CollaborationStatus.REJECTED,
    )

    res = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=_plan(),
            documents=[uploaded_doc],
            requirements=reqs,
            missing_document_types=[DocumentType.COMMERCIAL_INVOICE],
            blockers=[blocker],
            collaborations=[invited_col, rejected_col],
            tasks=[overdue_task],
            now=NOW,
        )
    )
    assert res.recommended_phase == CoordinationPhase.ATTENTION_REQUIRED
    assert res.critical_blocker_count == 1
    assert res.overdue_task_count == 1
    assert res.invited_partner_count == 1
    assert res.rejected_partner_count == 1
    assert res.missing_document_types == ["COMMERCIAL_INVOICE"]
    assert res.unprocessed_document_ids == ["DOC-UP-1"]

    by_action = {d.action_taken: d for d in res.decisions}
    assert by_action["process_uploaded_document"].responsible_agent == AgentName.DOCUMENT_AGENT
    assert by_action["flag_missing_required_documents"].priority == "high"
    assert by_action["evaluate_shipment_blockers"].responsible_agent == AgentName.BLOCKER_AGENT
    assert by_action["evaluate_shipment_blockers"].priority == "critical"
    assert by_action["escalate_active_blocker_notifications"].responsible_agent == AgentName.UPDATE_AGENT

    # Without critical blockers/overdue tasks, invited/rejected/missing docs -> AWAITING_ACTION
    awaiting = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=_plan(),
            requirements=reqs,
            missing_document_types=[DocumentType.COMMERCIAL_INVOICE],
            collaborations=[invited_col, rejected_col],
            now=NOW,
        )
    )
    assert awaiting.recommended_phase == CoordinationPhase.AWAITING_ACTION


def test_no_circular_decisions_cross_shipment_isolation_and_llm_guardrails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    planner = CoordinatorPlanner(llm_enabled=False, max_decisions=5)

    # 1) Circular COORDINATOR_AGENT event skipped with no downstream delegation
    coord_self_evt = AgentEvent(
        event_id="EVT-SELF-1",
        shipment_id="SHP001",
        event_type=AgentEventType.SHIPMENT_STATUS_CHANGED,
        source_agent=AgentName.COORDINATOR_AGENT,
        correlation_id="COR-1",
        idempotency_key="coord-self-1",
        payload=AgentEventPayload(summary="Self event", data_source="system"),
    )
    self_res = planner.evaluate(
        ShipmentCoordinationContext(shipment_id="SHP001", plan=_plan(), now=NOW),
        event=coord_self_evt,
    )
    assert len(self_res.decisions) == 1
    assert self_res.decisions[0].action_taken == "skip_circular_coordinator_event"
    assert self_res.decisions[0].skipped_reason is not None

    # 2) BLOCKER_DETECTED event must NOT re-trigger BLOCKER_AGENT (delegates only to UPDATE_AGENT)
    blk_evt = AgentEvent(
        event_id="EVT-BLK-1",
        shipment_id="SHP001",
        event_type=AgentEventType.BLOCKER_DETECTED,
        source_agent=AgentName.BLOCKER_AGENT,
        correlation_id="COR-BLK",
        idempotency_key="blk-1",
        payload=AgentEventPayload(summary="Overdue task", data_source="system"),
    )
    blk_task = ShipmentTaskRecord(
        task_id="TSK-O2",
        shipment_id="SHP001",
        title="Overdue",
        created_by="EXP001",
        due_date=date(2026, 12, 1),
    )
    no_blk_loop = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001", plan=_plan(), tasks=[blk_task], now=NOW
        ),
        event=blk_evt,
    )
    assert all(
        d.responsible_agent != AgentName.BLOCKER_AGENT for d in no_blk_loop.decisions
    )
    assert any(
        d.action_taken == "record_blocker_lifecycle_without_loop"
        for d in no_blk_loop.decisions
    )
    assert any(
        d.responsible_agent == AgentName.UPDATE_AGENT for d in no_blk_loop.decisions
    )

    # 3) Foreign shipment records & cross-shipment events are strictly excluded
    foreign_doc = DocumentMetadata(
        document_id="DOC-FOREIGN",
        shipment_id="SHP999",
        original_filename="foreign.pdf",
        file_format="pdf",
        mime_type="application/pdf",
        file_size=200,
        checksum_sha256="d" * 64,
        uploaded_by="EXP999",
        processing_status=DocumentStatus.UPLOADED,
    )
    foreign_dlv = EventDelivery(
        delivery_id="DLV-FOR",
        event_id="EVT-FOR",
        shipment_id="SHP999",
        recipient_agent=AgentName.UPDATE_AGENT,
        consumer_idempotency_key="EVT-FOR:update_agent",
    )
    isolated = planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=_plan(),
            documents=[foreign_doc],
            pending_deliveries={AgentName.UPDATE_AGENT.value: [foreign_dlv]},
            now=NOW,
        )
    )
    assert isolated.recommended_phase == CoordinationPhase.PLANNING_READY
    assert isolated.unprocessed_document_ids == []
    assert any("cross-shipment" in w.lower() for w in isolated.warnings)

    foreign_evt = blk_evt.model_copy(update={"shipment_id": "SHP999"})
    rejected_evt_eval = planner.evaluate(
        ShipmentCoordinationContext(shipment_id="SHP001", plan=_plan(), now=NOW),
        event=foreign_evt,
    )
    assert rejected_evt_eval.decisions[0].action_taken == "skip_cross_shipment_event"

    # 4) Hallucinated LLM explanation claiming customs clearance is rejected back to deterministic
    monkeypatch.setenv("LLM_API_KEY", "test-fake-key")
    llm_planner = CoordinatorPlanner(llm_enabled=True)

    class _FakeCompletions:
        def __init__(self, reply: str) -> None:
            self._reply = reply

        def create(self, **_kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=self._reply))]
            )

    fake_openai = ModuleType("openai")
    fake_openai.OpenAI = lambda **_kw: SimpleNamespace(  # type: ignore[attr-defined]
        chat=SimpleNamespace(
            completions=_FakeCompletions(
                '{"reason": "Shipment customs cleared and booking confirmed!"}'
            )
        )
    )
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    llm_eval = llm_planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=_plan(),
            tasks=[blk_task],
            now=NOW,
        )
    )
    assert all(d.decision_origin == "deterministic" for d in llm_eval.decisions)
    assert all("customs cleared" not in d.reason.lower() for d in llm_eval.decisions)

    # 5) Grounded LLM polish accepted strictly as explanation without overriding rules
    fake_openai.OpenAI = lambda **_kw: SimpleNamespace(  # type: ignore[attr-defined]
        chat=SimpleNamespace(
            completions=_FakeCompletions(
                '{"reason": "Overdue task requires blocker review and stakeholder notification."}'
            )
        )
    )
    grounded_eval = llm_planner.evaluate(
        ShipmentCoordinationContext(
            shipment_id="SHP001",
            plan=_plan(),
            tasks=[blk_task],
            now=NOW,
        )
    )
    assert any(d.decision_origin == "llm_explained" for d in grounded_eval.decisions)
    assert grounded_eval.recommended_phase == CoordinationPhase.ATTENTION_REQUIRED
