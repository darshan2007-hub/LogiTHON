"""Stage 9.3d tests for workflow outbox hooks, retries, dedup, and producer identities."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.collaboration_service import CollaborationService
from app.coordinator_agent import CoordinatorAgent
from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.event_service import EventService
from app.schemas import (
    AgentEventType,
    AgentName,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    LogisticsPlanResponse,
    OutboxStatus,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentTaskCreateRequest,
    ShipmentTaskUpdateRequest,
    TaskStatus,
)
from app.workflow_outbox import WorkflowOutboxService


def _make_plan(shipment_id: str = "SHP001") -> LogisticsPlanResponse:
    return LogisticsPlanResponse(
        shipment_id=shipment_id,
        exporter_id="EXP001",
        planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
        shipment_analysis=ShipmentAnalysis(
            cargo_type="Electronic components",
            cargo_category="electronics",
            recommended_mode="sea",
            mode_recommendation_reason="Sea LCL",
            package_count=100,
            total_weight_kg=5000.0,
        ),
    )


def test_workflow_events_disabled_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMIT_WORKFLOW_EVENTS", raising=False)
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    svc = CollaborationService(data_loader=loader)

    plan = _make_plan("SHP001")
    loader.save_plan(plan)
    svc.record_plan_generated(plan, is_new_shipment=True)

    partner = loader.load_partners()[0]
    col = svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-1",
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )
    svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=col.collaboration_id,
            partner_id=partner.partner_id,
            response="accepted",
        ),
        authenticated_actor_id="USR-FF-1",
    )
    task = svc.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(title="Verify cargo", created_by="EXP001"),
    )
    svc.update_task(
        "SHP001",
        task.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.COMPLETED, updated_by="EXP001"),
    )

    assert loader.list_outbox_records(shipment_id="SHP001") == []
    assert loader.list_events(shipment_id="SHP001") == []


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_workflow_events_emitted_with_correct_producers_and_retry_idempotency(
    tmp_path: Path, backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EMIT_WORKFLOW_EVENTS", "true")
    db_url = f"sqlite:///{(tmp_path / 'wf_events.db').as_posix()}"
    loader1 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    if backend == "sqlite":
        loader1.seed_database_from_json()

    svc = CollaborationService(data_loader=loader1)
    plan = _make_plan("SHP001")
    svc.record_plan_generated(plan, is_new_shipment=True)

    # Identical retry of record_plan_generated must NOT create duplicate events
    svc.record_plan_generated(plan, is_new_shipment=False)

    partner = loader1.load_partners()[0]
    col = svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-1",
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )
    svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=col.collaboration_id,
            partner_id=partner.partner_id,
            response="accepted",
        ),
        authenticated_actor_id="USR-FF-1",
    )

    # Idempotent task creation + update + completion
    task1 = svc.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Submit export bill", created_by="EXP001", idempotency_key="task-idem-1"
        ),
    )
    task1_dup = svc.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Submit export bill", created_by="EXP001", idempotency_key="task-idem-1"
        ),
    )
    assert task1_dup.task_id == task1.task_id

    svc.update_task(
        "SHP001",
        task1.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.IN_PROGRESS, updated_by="EXP001"),
    )
    svc.update_task(
        "SHP001",
        task1.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.COMPLETED, updated_by="EXP001"),
    )

    events = loader1.list_events(shipment_id="SHP001")
    by_type = {e.event_type: e for e in events}
    assert set(by_type.keys()) == {
        AgentEventType.SHIPMENT_CREATED,
        AgentEventType.PLAN_GENERATED,
        AgentEventType.PARTNER_INVITED,
        AgentEventType.PARTNER_ACCEPTED,
        AgentEventType.TASK_CREATED,
        AgentEventType.TASK_UPDATED,
        AgentEventType.TASK_COMPLETED,
    }
    assert len(events) == 7

    # Producer identity verification: only PLAN_GENERATED comes from LOGISTICS_PLANNING_AGENT;
    # all platform/collab/task events come from PLATFORM_SERVICE
    assert by_type[AgentEventType.PLAN_GENERATED].source_agent == AgentName.LOGISTICS_PLANNING_AGENT
    for plat_type in (
        AgentEventType.SHIPMENT_CREATED,
        AgentEventType.PARTNER_INVITED,
        AgentEventType.PARTNER_ACCEPTED,
        AgentEventType.TASK_CREATED,
        AgentEventType.TASK_UPDATED,
        AgentEventType.TASK_COMPLETED,
    ):
        assert by_type[plat_type].source_agent == AgentName.PLATFORM_SERVICE

    # Outbox rows persisted as PUBLISHED and survive reload
    outbox = loader1.list_outbox_records(shipment_id="SHP001")
    assert len(outbox) == 7
    assert all(o.status == OutboxStatus.PUBLISHED for o in outbox)
    if loader1._engine is not None:
        loader1._engine.dispose()

    loader2 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    assert len(loader2.list_outbox_records(shipment_id="SHP001")) == 7
    assert len(loader2.list_events(shipment_id="SHP001")) == 7

    # Coordinator consumes PLATFORM_SERVICE & LOGISTICS_PLANNING_AGENT events cleanly without self-loops
    coord = CoordinatorAgent(data_loader=loader2)
    cyc = coord.run_coordination_cycle(shipment_id="SHP001", cascade=True)
    assert cyc.coordinator_processed == 7
    assert cyc.coordinator_skipped == 0
    if loader2._engine is not None:
        loader2._engine.dispose()


def test_outbox_handles_publish_failure_post_publish_update_failure_and_max_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EMIT_WORKFLOW_EVENTS", "true")
    db_url = f"sqlite:///{(tmp_path / 'obx_retry.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    loader.seed_database_from_json()
    evt_svc = EventService(data_loader=loader)
    outbox_svc = WorkflowOutboxService(
        data_loader=loader, event_service=evt_svc, max_attempts=3
    )

    # 1) Simulate EventService transient failure during task creation -> business data saved, outbox PUBLISH_FAILED
    orig_pub = evt_svc.publish_event_with_status
    evt_svc.publish_event_with_status = lambda *_a, **_kw: (_ for _ in ()).throw(
        DataLoaderError("Simulated transient event store error")
    )  # type: ignore[method-assign]

    svc = CollaborationService(data_loader=loader, outbox_service=outbox_svc)
    plan = _make_plan("SHP001")
    loader.save_plan(plan)
    task = svc.create_task(
        "SHP001", ShipmentTaskCreateRequest(title="Customs docs", created_by="EXP001")
    )
    assert loader.get_task(task.task_id).title == "Customs docs"
    failed_rows = loader.list_outbox_records(shipment_id="SHP001", statuses=[OutboxStatus.PUBLISH_FAILED])
    assert len(failed_rows) == 1
    assert failed_rows[0].attempt_count == 1
    assert loader.list_events(shipment_id="SHP001") == []

    # 2) Restore publish_event, but simulate failure when updating outbox AFTER event is published!
    evt_svc.publish_event_with_status = orig_pub  # type: ignore[method-assign]
    orig_upd_obx = loader.update_outbox_record
    loader.update_outbox_record = lambda *_a, **_kw: (_ for _ in ()).throw(
        DataLoaderError("Simulated DB crash right after publish")
    )  # type: ignore[method-assign]
    outbox_svc.retry_pending_outbox(shipment_id="SHP001")
    # Event WAS published once, even though outbox row couldn't flip to PUBLISHED yet
    assert len(loader.list_events(shipment_id="SHP001")) == 1

    # 3) Restore update_outbox_record and run Coordinator cycle -> retry flips outbox to PUBLISHED
    #    with ZERO duplicate events created!
    loader.update_outbox_record = orig_upd_obx  # type: ignore[method-assign]
    coord = CoordinatorAgent(data_loader=loader, outbox_service=outbox_svc)
    cyc = coord.run_coordination_cycle(shipment_id="SHP001", cascade=True)
    assert cyc.outbox_retried == 1
    assert cyc.outbox_published_on_retry == 1
    assert cyc.outbox_failed == 0
    assert len(loader.list_events(shipment_id="SHP001")) == 1
    assert loader.list_outbox_records(shipment_id="SHP001")[0].status == OutboxStatus.PUBLISHED

    # 4) Bounded max_attempts check: record hitting max_attempts is no longer retried indefinitely
    bad_task = svc.create_task(
        "SHP001", ShipmentTaskCreateRequest(title="Bounded fail", created_by="EXP001")
    )
    # Create an isolated PUBLISH_FAILED record by failing another update
    evt_svc.publish_event_with_status = lambda *_a, **_kw: (_ for _ in ()).throw(
        DataLoaderError("Permanent failure")
    )  # type: ignore[method-assign]
    svc.update_task(
        "SHP001",
        bad_task.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.IN_PROGRESS, updated_by="EXP001"),
    )
    # Exhaust remaining 2 attempts (1 + 2 = max_attempts 3)
    outbox_svc.retry_pending_outbox(shipment_id="SHP001")
    outbox_svc.retry_pending_outbox(shipment_id="SHP001")
    assert outbox_svc.count_retryable_outbox(shipment_id="SHP001") == 0
    summary_after = outbox_svc.retry_pending_outbox(shipment_id="SHP001")
    assert summary_after.retried_count == 0
    assert summary_after.skipped_max_attempts == 1
    if loader._engine is not None:
        loader._engine.dispose()
