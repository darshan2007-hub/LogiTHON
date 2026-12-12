"""Stage 9.3a tests for Coordinator schemas, atomic dedup/state persistence, and outbox."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    ActivityAction,
    ActivityLogRecord,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationRecord,
    CollaborationStatus,
    CoordinationPhase,
    CoordinatorProcessedEventRecord,
    LogisticsPlanResponse,
    OutboxStatus,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentCoordinationState,
    ShipmentTaskRecord,
    WorkflowEventOutboxRecord,
)


def _sample_plan(shipment_id: str = "SHP001") -> LogisticsPlanResponse:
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


def test_coordination_phase_and_platform_service_broadcast_semantics(tmp_path: Path) -> None:
    phase_values = {p.value for p in CoordinationPhase}
    assert "completed" not in phase_values
    assert "cleared" not in phase_values
    state = ShipmentCoordinationState(shipment_id="SHP001")
    assert state.advisory_scope == "agent_coordination_only"

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    loader.save_plan(_sample_plan("SHP001"))
    loader.save_plan(_sample_plan("SHP002"))
    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)

    # PLATFORM_SERVICE broadcast goes to all 5 deliverable AI agents (not PLATFORM_SERVICE itself)
    evt = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PARTNER_ACCEPTED,
            source_agent=AgentName.PLATFORM_SERVICE,
            idempotency_key="plat-collab-acc-1",
            payload=AgentEventPayload(summary="Partner accepted", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    dlvs = dlv_svc.list_deliveries_for_event(evt.event_id)
    assert len(dlvs) == 5
    assert all(d.recipient_agent != AgentName.PLATFORM_SERVICE for d in dlvs)

    # Shipment-scoped pending delivery filtering isolates SHP001 vs SHP002
    evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP002",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="plat-task-shp2",
            payload=AgentEventPayload(summary="Task created", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    shp1_pending = dlv_svc.list_pending_deliveries(
        AgentName.COORDINATOR_AGENT, shipment_id="SHP001"
    )
    assert len(shp1_pending) == 1
    assert shp1_pending[0].shipment_id == "SHP001"


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_atomic_coordination_event_dedup_and_restart_persistence(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'coord.db').as_posix()}"
    loader1 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )

    rec = CoordinatorProcessedEventRecord(
        record_id="CPE-1",
        shipment_id="SHP001",
        event_id="EVT-1",
        consumer_idempotency_key="EVT-1:coordinator_agent",
        action_taken="updated_snapshot",
    )

    def _builder(cur: ShipmentCoordinationState | None) -> ShipmentCoordinationState:
        now = datetime.now(timezone.utc)
        if cur is None:
            return ShipmentCoordinationState(
                shipment_id="SHP001",
                coordination_phase=CoordinationPhase.PLANNING_READY,
                last_event_id="EVT-1",
                last_consumer_idempotency_key="EVT-1:coordinator_agent",
                processed_event_count=1,
                created_at=now,
                updated_at=now,
            )
        return cur.model_copy(
            update={
                "processed_event_count": cur.processed_event_count + 1,
                "updated_at": now,
            }
        )

    state1, applied1 = loader1.apply_coordination_event_atomic(
        processed_event=rec, state_builder=_builder
    )
    assert applied1 is True
    assert state1.processed_event_count == 1
    assert state1.version == 1

    # Duplicate key must be an atomic no-op (counter remains 1)
    state_dup, applied_dup = loader1.apply_coordination_event_atomic(
        processed_event=rec.model_copy(update={"record_id": "CPE-DUP"}),
        state_builder=_builder,
    )
    assert applied_dup is False
    assert state_dup.processed_event_count == 1
    assert len(loader1.list_processed_coordinator_events("SHP001")) == 1

    if loader1._engine is not None:
        loader1._engine.dispose()

    # Reload from disk/DB to verify restart persistence
    loader2 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    persisted = loader2.get_coordination_state("SHP001")
    assert persisted is not None
    assert persisted.processed_event_count == 1
    assert len(loader2.list_processed_coordinator_events("SHP001")) == 1
    if loader2._engine is not None:
        loader2._engine.dispose()


def test_json_coordinated_write_rolls_back_both_stores_on_simulated_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    orig_replace = os.replace

    def _fail_second_target(src: str, dst: Path | str) -> None:
        if str(dst).endswith("coordinator_processed_events.json"):
            raise OSError("Simulated exception during second target file replacement")
        orig_replace(src, dst)

    monkeypatch.setattr("app.data_loader.os.replace", _fail_second_target)

    rec = CoordinatorProcessedEventRecord(
        record_id="CPE-CRASH",
        shipment_id="SHP001",
        event_id="EVT-CRASH",
        consumer_idempotency_key="EVT-CRASH:coordinator_agent",
    )
    with pytest.raises(OSError, match="Simulated exception"):
        loader.apply_coordination_event_atomic(
            processed_event=rec,
            state_builder=lambda _cur: ShipmentCoordinationState(shipment_id="SHP001"),
        )

    # Both coordination_states and coordinator_processed_events rolled back cleanly & journal cleaned
    assert not (tmp_path / "state" / "_tx_journal.json").exists()
    assert loader.get_coordination_state("SHP001") is None
    assert loader.list_processed_coordinator_events("SHP001") == []
    reloaded = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    assert reloaded.get_coordination_state("SHP001") is None
    assert reloaded.list_processed_coordinator_events("SHP001") == []


def test_json_abrupt_process_termination_recovers_coordination_stores_on_startup(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "state"
    child_code = """
import os, sys
from pathlib import Path
from app.data_loader import LogisticsDataLoader
from app.schemas import CoordinatorProcessedEventRecord, CoordinationPhase, ShipmentCoordinationState

state_dir = Path(sys.argv[1])
loader = LogisticsDataLoader(backend="json", state_dir=state_dir)
orig_replace = os.replace

def kill_after_first_target(src, dst):
    orig_replace(src, dst)
    if str(dst).endswith("coordination_states.json"):
        os._exit(99)  # Abrupt OS termination: bypasses Python exception rollback!

os.replace = kill_after_first_target
rec = CoordinatorProcessedEventRecord(
    record_id="CPE-SIGKILL",
    shipment_id="SHP001",
    event_id="EVT-SIGKILL",
    consumer_idempotency_key="EVT-SIGKILL:coordinator_agent",
    action_taken="recovered_phase",
)
loader.apply_coordination_event_atomic(
    processed_event=rec,
    state_builder=lambda _cur: ShipmentCoordinationState(
        shipment_id="SHP001",
        coordination_phase=CoordinationPhase.PLANNING_READY,
        last_event_id="EVT-SIGKILL",
        processed_event_count=1,
    ),
)
"""
    proc = subprocess.run(
        [sys.executable, "-c", child_code, str(state_dir)],
        cwd=str(Path.cwd()),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 99

    # Interrupted state on disk before restart: journal & first file exist, second file absent!
    journal_path = state_dir / "_tx_journal.json"
    assert journal_path.exists()
    assert (state_dir / "coordination_states.json").exists()
    assert not (state_dir / "coordinator_processed_events.json").exists()

    # Keep a snapshot of the interrupted journal to verify idempotent double-recovery too
    saved_journal_bytes = journal_path.read_bytes()

    # Restart: newly constructed loader executes startup journal recovery automatically
    recovered_loader = LogisticsDataLoader(backend="json", state_dir=state_dir)
    assert not journal_path.exists()
    state = recovered_loader.get_coordination_state("SHP001")
    assert state is not None
    assert state.last_event_id == "EVT-SIGKILL"
    assert state.processed_event_count == 1
    events = recovered_loader.list_processed_coordinator_events("SHP001")
    assert len(events) == 1
    assert events[0].event_id == "EVT-SIGKILL"

    # Re-calling recovery when clean is a no-op
    assert recovered_loader.recover_json_journal() == 0

    # Idempotency check: if crash happened right before deleting journal, running recovery again
    # reproduces identical state without duplicates or data loss
    journal_path.write_bytes(saved_journal_bytes)
    assert recovered_loader.recover_json_journal() == 2
    assert not journal_path.exists()
    assert len(recovered_loader.list_processed_coordinator_events("SHP001")) == 1
    assert recovered_loader.get_coordination_state("SHP001").processed_event_count == 1


def test_json_abrupt_termination_recovers_outbox_and_detects_corrupt_journal(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "state"
    child_code = """
import os, sys
from pathlib import Path
from app.data_loader import LogisticsDataLoader
from app.schemas import (
    AgentEventCreateRequest, AgentEventPayload, AgentEventType, AgentName,
    LogisticsPlanResponse, PlanningStatus, ShipmentAnalysis, WorkflowEventOutboxRecord
)

state_dir = Path(sys.argv[1])
loader = LogisticsDataLoader(backend="json", state_dir=state_dir)
orig_replace = os.replace

def kill_before_outbox(src, dst):
    if str(dst).endswith("workflow_outbox.json"):
        os._exit(98)  # Crash right before workflow_outbox.json is written
    orig_replace(src, dst)

os.replace = kill_before_outbox
plan = LogisticsPlanResponse(
    shipment_id="SHP-OBX-CRASH",
    exporter_id="EXP001",
    planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
    shipment_analysis=ShipmentAnalysis(
        cargo_type="Electronics",
        cargo_category="electronics",
        recommended_mode="sea",
        mode_recommendation_reason="Sea LCL",
        total_weight_kg=1000.0,
    ),
)
outbox = WorkflowEventOutboxRecord(
    outbox_id="OBX-CRASH-1",
    shipment_id="SHP-OBX-CRASH",
    idempotency_key="wf:plan:SHP-OBX-CRASH",
    event_request=AgentEventCreateRequest(
        shipment_id="SHP-OBX-CRASH",
        event_type=AgentEventType.PLAN_GENERATED,
        source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
        idempotency_key="wf:plan:SHP-OBX-CRASH",
        payload=AgentEventPayload(summary="Plan generated", data_source="demo"),
    ),
)
loader.save_plan_with_outbox(plan, outbox_record=outbox)
"""
    proc = subprocess.run(
        [sys.executable, "-c", child_code, str(state_dir)],
        cwd=str(Path.cwd()),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 98
    assert (state_dir / "_tx_journal.json").exists()
    assert not (state_dir / "workflow_outbox.json").exists()

    recovered = LogisticsDataLoader(backend="json", state_dir=state_dir)
    assert not (state_dir / "_tx_journal.json").exists()
    assert recovered.get_plan("SHP-OBX-CRASH") is not None
    obx_list = recovered.list_outbox_records(shipment_id="SHP-OBX-CRASH")
    assert len(obx_list) == 1
    assert obx_list[0].outbox_id == "OBX-CRASH-1"

    # Tampered/corrupt journal must fail loudly instead of applying partial data
    tampered = {
        "tx_id": "TX-BAD",
        "state": "prepared",
        "entries": [{"name": "workflow_outbox", "sha256": "0" * 64, "text": "{}"}],
    }
    (state_dir / "_tx_journal.json").write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(DataLoaderError, match="Checksum mismatch"):
        LogisticsDataLoader(backend="json", state_dir=state_dir)


def test_concurrent_sqlite_coordination_updates_stay_atomic(tmp_path: Path) -> None:
    db_file = tmp_path / "conc_coord.db"
    loader_url = f"sqlite:///{db_file.as_posix()}"
    boot = LogisticsDataLoader(backend="sqlite", database_url=loader_url)
    if boot._engine is not None:
        boot._engine.dispose()

    def _worker(idx: int) -> bool:
        w_loader = LogisticsDataLoader(backend="sqlite", database_url=loader_url)
        try:
            # First two workers race on duplicate key EVT-SHARED; third uses distinct key
            key_idx = 0 if idx < 2 else idx
            rec = CoordinatorProcessedEventRecord(
                record_id=f"CPE-W-{idx}",
                shipment_id="SHP001",
                event_id=f"EVT-{key_idx}",
                consumer_idempotency_key=f"EVT-{key_idx}:coordinator_agent",
            )
            _, applied = w_loader.apply_coordination_event_atomic(
                processed_event=rec,
                state_builder=lambda cur: (
                    ShipmentCoordinationState(shipment_id="SHP001", processed_event_count=1)
                    if cur is None
                    else cur.model_copy(
                        update={"processed_event_count": cur.processed_event_count + 1}
                    )
                ),
            )
            return applied
        finally:
            if w_loader._engine is not None:
                w_loader._engine.dispose()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_worker, [0, 1, 2, 3]))

    # Key 0 succeeds once; keys 2 and 3 succeed once each -> total 3 applied commits
    assert results.count(True) == 3
    check = LogisticsDataLoader(backend="sqlite", database_url=loader_url)
    final_state = check.get_coordination_state("SHP001")
    assert final_state is not None
    assert final_state.processed_event_count == 3
    assert final_state.version == 3
    assert len(check.list_processed_coordinator_events("SHP001")) == 3
    if check._engine is not None:
        check._engine.dispose()


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_transactional_business_mutation_with_outbox_persistence(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'outbox.db').as_posix()}"
    loader = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    if backend == "sqlite":
        loader.seed_database_from_json()

    plan = _sample_plan("SHP001")
    outbox_plan = WorkflowEventOutboxRecord(
        outbox_id="OBX-1",
        shipment_id="SHP001",
        idempotency_key="wf:plan:SHP001",
        event_request=AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            idempotency_key="wf:plan:SHP001",
            payload=AgentEventPayload(summary="Plan generated", data_source="demo"),
        ),
    )
    loader.save_plan_with_outbox(plan, outbox_record=outbox_plan)

    partner = loader.load_partners()[0]
    collab = CollaborationRecord(
        collaboration_id="COL-OBX-1",
        shipment_id="SHP001",
        exporter_id="EXP001",
        partner_id=partner.partner_id,
        partner_name=partner.organization_name,
        partner_service_type=partner.service_type,
        requested_responsibility="Forwarding",
        invited_by="EXP001",
        status=CollaborationStatus.INVITED,
    )
    outbox_col = WorkflowEventOutboxRecord(
        outbox_id="OBX-2",
        shipment_id="SHP001",
        idempotency_key="wf:collab:COL-OBX-1:invited",
        event_request=AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PARTNER_INVITED,
            source_agent=AgentName.PLATFORM_SERVICE,
            idempotency_key="wf:collab:COL-OBX-1:invited",
            payload=AgentEventPayload(summary="Invited", data_source="system"),
        ),
    )
    loader.save_collaboration_with_outbox(
        collab,
        activity=ActivityLogRecord(
            activity_id="ACT-OBX-1",
            shipment_id="SHP001",
            actor_id="EXP001",
            action=ActivityAction.INVITATION_CREATED,
            description="Invited",
            related_record_id="COL-OBX-1",
        ),
        outbox_record=outbox_col,
    )

    task = ShipmentTaskRecord(
        task_id="TSK-OBX-1",
        shipment_id="SHP001",
        title="Confirm booking docs",
        created_by="EXP001",
        idempotency_key="tsk-obx-1",
    )
    outbox_tsk = WorkflowEventOutboxRecord(
        outbox_id="OBX-3",
        shipment_id="SHP001",
        idempotency_key="wf:task:TSK-OBX-1:created",
        event_request=AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            idempotency_key="wf:task:TSK-OBX-1:created",
            payload=AgentEventPayload(summary="Task created", data_source="system"),
        ),
    )
    saved_t, created_t = loader.save_task_idempotent_with_outbox(task, outbox_record=outbox_tsk)
    assert created_t is True
    assert saved_t.task_id == "TSK-OBX-1"

    # Update outbox status to PUBLISH_FAILED and verify filtered retrieval
    failed_obx = outbox_tsk.model_copy(
        update={
            "status": OutboxStatus.PUBLISH_FAILED,
            "attempt_count": 1,
            "last_error": "Transient bus failure",
        }
    )
    loader.update_outbox_record(failed_obx)
    assert len(loader.list_outbox_records(shipment_id="SHP001")) == 3
    assert len(loader.list_outbox_records(statuses=[OutboxStatus.PUBLISH_FAILED])) == 1
    if loader._engine is not None:
        loader._engine.dispose()
