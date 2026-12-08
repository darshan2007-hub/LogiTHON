"""Tests for BlockerService deduplication, concurrency, lifecycle transitions, task idempotency, and persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.blocker_service import BlockerService, InvalidBlockerStateError
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.schemas import (
    ActivityAction,
    BlockerAssignRequest,
    BlockerStatus,
    BlockerStatusUpdateRequest,
    BlockerTaskCreateRequest,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentTaskCreateRequest,
    ShipmentTaskUpdateRequest,
    TaskStatus,
)


def _seed_plan(loader: LogisticsDataLoader) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id="SHP001",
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
    )


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_dedup_dismiss_reopen_task_idempotency_and_restart_persistence(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'blockers.db').as_posix()}"
    loader1 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    _seed_plan(loader1)

    fixed_now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    collab = CollaborationService(data_loader=loader1)
    task = collab.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Submit customs paperwork",
            created_by="EXP001",
            due_date=date(2026, 12, 8),
            category="customs",
        ),
    )

    svc1 = BlockerService(data_loader=loader1, collaboration_service=collab, clock=lambda: fixed_now)

    # First run detects 1 blocker and NEVER auto-creates resolution tasks
    first = svc1.analyze_shipment("SHP001", actor_id="EXP001")
    assert len(first.blockers) == 1
    assert len(first.new_blocker_ids) == 1
    assert len(loader1.list_tasks(shipment_id="SHP001")) == 1
    blocker_id = first.blockers[0].blocker_id

    # Second run updates existing evidence & updated_at without creating a duplicate
    later_now = fixed_now + timedelta(minutes=15)
    svc1_later = BlockerService(
        data_loader=loader1, collaboration_service=collab, clock=lambda: later_now
    )
    second = svc1_later.analyze_shipment("SHP001", actor_id="EXP001")
    assert len(second.blockers) == 1
    assert second.new_blocker_ids == []
    assert second.updated_blocker_ids == [blocker_id]
    assert second.blockers[0].updated_at >= later_now

    # Assignment + Idempotent task creation links exactly 1 task
    assigned = svc1_later.assign_blocker(
        blocker_id,
        BlockerAssignRequest(
            responsible_stakeholder_role="customs_broker",
            responsible_user_id="EXP001",
            note="Assigned for customs filing",
        ),
        actor_id="EXP001",
    )
    assert assigned.responsible_user_id == "EXP001"

    t1, blk_after_t1 = svc1_later.create_task_for_blocker(
        blocker_id, BlockerTaskCreateRequest(assigned_to="EXP001"), actor_id="EXP001"
    )
    t2, blk_after_t2 = svc1_later.create_task_for_blocker(
        blocker_id, BlockerTaskCreateRequest(assigned_to="EXP001"), actor_id="EXP001"
    )
    assert t1.task_id == t2.task_id
    assert blk_after_t1.linked_task_ids == [t1.task_id]
    assert blk_after_t2.linked_task_ids == [t1.task_id]

    # Full lifecycle: OPEN -> ACKNOWLEDGED -> IN_PROGRESS -> RESOLVED -> REOPENED
    ack = svc1_later.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.ACKNOWLEDGED, note="Acknowledged"),
        actor_id="EXP001",
    )
    assert ack.status == BlockerStatus.ACKNOWLEDGED
    in_prog = svc1_later.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.IN_PROGRESS, note="Working on customs form"),
        actor_id="EXP001",
    )
    assert in_prog.status == BlockerStatus.IN_PROGRESS

    resolved = svc1_later.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.RESOLVED, note="Marked done too early"),
        actor_id="EXP001",
    )
    assert resolved.status == BlockerStatus.RESOLVED
    assert resolved.resolved_at is not None

    reopened_run = svc1_later.analyze_shipment("SHP001", actor_id="EXP001")
    assert reopened_run.reopened_blocker_ids == [blocker_id]
    assert reopened_run.blockers[0].status == BlockerStatus.REOPENED
    assert reopened_run.blockers[0].recurrence_count == 2
    assert reopened_run.blockers[0].resolved_at is None

    # Dismiss manually -> subsequent detection MUST NOT overwrite manual dismissal
    dismissed = svc1_later.update_blocker_status(
        blocker_id,
        BlockerStatusUpdateRequest(
            status=BlockerStatus.DISMISSED,
            dismissal_reason="Handled outside system by broker",
        ),
        actor_id="EXP001",
    )
    assert dismissed.status == BlockerStatus.DISMISSED
    after_dismiss_run = svc1_later.analyze_shipment("SHP001", actor_id="EXP001")
    assert after_dismiss_run.blockers[0].status == BlockerStatus.DISMISSED
    assert after_dismiss_run.new_blocker_ids == []
    assert after_dismiss_run.reopened_blocker_ids == []

    # Invalid transition DISMISSED -> RESOLVED raises InvalidBlockerStateError
    with pytest.raises(InvalidBlockerStateError):
        svc1_later.update_blocker_status(
            blocker_id,
            BlockerStatusUpdateRequest(status=BlockerStatus.RESOLVED),
            actor_id="EXP001",
        )

    # Also test OPEN -> ESCALATED transition on a second blocker
    missing_plan_shp = "SHP-ESC"
    loader1.save_plan(
        LogisticsPlanResponse(
            shipment_id=missing_plan_shp,
            exporter_id="EXP001",
            planning_status=PlanningStatus.NEEDS_CLARIFICATION,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronics",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Demo",
                missing_information=["total_weight_kg"],
                is_complete_for_planning=False,
            ),
        )
    )
    esc_run = svc1_later.analyze_shipment(missing_plan_shp, actor_id="EXP001")
    esc_id = esc_run.blockers[0].blocker_id
    escalated = svc1_later.update_blocker_status(
        esc_id,
        BlockerStatusUpdateRequest(status=BlockerStatus.ESCALATED, note="Urgent escalation"),
        actor_id="EXP001",
    )
    assert escalated.status == BlockerStatus.ESCALATED

    # Complete original overdue task and verify fresh loader restart persistence
    collab.update_task(
        "SHP001",
        task.task_id,
        ShipmentTaskUpdateRequest(status=TaskStatus.COMPLETED, updated_by="EXP001"),
    )
    loader2 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    reloaded = loader2.get_blocker(blocker_id)
    assert reloaded.status == BlockerStatus.DISMISSED
    assert reloaded.dismissal_reason == "Handled outside system by broker"
    assert reloaded.responsible_stakeholder_role == "customs_broker"
    assert reloaded.responsible_user_id == "EXP001"
    assert reloaded.recurrence_count == 2
    assert any("Working on customs form" in n for n in reloaded.resolution_notes)
    assert reloaded.linked_task_ids == [t1.task_id]
    assert len(reloaded.status_history) >= 5
    activities = loader2.list_activities(shipment_id="SHP001")
    assert any(a.action == ActivityAction.BLOCKER_DISMISSED for a in activities)
    assert any(a.action == ActivityAction.BLOCKER_ASSIGNED for a in activities)

    # Idempotent task key reuse survives restart
    svc2 = BlockerService(data_loader=loader2, clock=lambda: later_now)
    # Reopen first so task creation is permitted after restart
    svc2.update_blocker_status(
        blocker_id, BlockerStatusUpdateRequest(status=BlockerStatus.REOPENED, note="Check task"), actor_id="EXP001"
    )
    t3, _ = svc2.create_task_for_blocker(
        blocker_id, BlockerTaskCreateRequest(assigned_to="EXP001"), actor_id="EXP001"
    )
    assert t3.task_id == t1.task_id


def test_concurrent_blocker_detection_never_creates_duplicates(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'concurrent.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader)
    CollaborationService(data_loader=loader).create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Blocked pickup task",
            created_by="EXP001",
            due_date=date(2026, 12, 1),
        ),
    )
    fixed_now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    svc = BlockerService(data_loader=loader, clock=lambda: fixed_now)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(svc.analyze_shipment, "SHP001", actor_id="EXP001") for _ in range(4)]
        for fut in futures:
            fut.result()

    blockers = loader.list_blockers(shipment_id="SHP001")
    assert len(blockers) == 1
