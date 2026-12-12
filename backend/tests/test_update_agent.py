"""Tests for UpdateAgent Stage 6.1 delivery consumption, retries, terminal failures, and leases."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEvent,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    DeliveryStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)
from app.update_agent import UpdateAgent
from app.update_event_handler import UpdateEventHandler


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


def test_update_agent_consumes_only_its_deliveries_retries_and_recovers_leases(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'upd_agent.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader)
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)
    agent = UpdateAgent(
        data_loader=loader, delivery_service=delivery_svc, event_service=event_svc
    )

    # 1) Targeted event for BLOCKER_AGENT must NOT be touched by UpdateAgent
    evt_other = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_UPLOADED,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="for-blocker-only",
            payload=AgentEventPayload(summary="Doc uploaded", data_source="system"),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
    )
    assert agent.process_pending_deliveries() == []
    assert (
        loader.list_deliveries_for_event(evt_other.event_id)[0].delivery_status
        == DeliveryStatus.PENDING
    )

    # 2) Valid event for UPDATE_AGENT creates persisted ShipmentUpdate + notifications
    evt1 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.BLOCKER_DETECTED,
            source_agent=AgentName.BLOCKER_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="blk-detected-1",
            payload=AgentEventPayload(
                summary="Blocker detected",
                data_source="system",
                related_record_id="BLK-101",
                status="OPEN",
                details={"blocker_id": "BLK-101", "category": "DOCUMENT_BLOCKER", "severity": "HIGH"},
            ),
        ),
        authenticated_source_agent=AgentName.BLOCKER_AGENT,
    )
    outcomes = agent.process_pending_deliveries()
    assert len(outcomes) == 1
    assert outcomes[0].delivery.delivery_status == DeliveryStatus.PROCESSED
    assert outcomes[0].result is not None
    assert len(loader.list_updates("SHP001")) == 1

    # 3) Retryable failure schedules retry; recovering succeeds without duplicating update
    evt2 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_COMPLETED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="task-done-retry",
            payload=AgentEventPayload(
                summary="Task completed",
                data_source="system",
                details={"task_id": "TSK-99"},
            ),
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    dlv2 = loader.list_deliveries_for_event(evt2.event_id)[0]
    t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    flaky_handler = UpdateEventHandler(data_loader=loader)
    orig_handle = flaky_handler.handle_event

    def _transient_fail(*_args, **_kwargs):
        raise DataLoaderError("Simulated transient DB timeout")

    flaky_handler.handle_event = _transient_fail  # type: ignore[method-assign]
    flaky_agent = UpdateAgent(
        data_loader=loader,
        delivery_service=delivery_svc,
        event_service=event_svc,
        event_handler=flaky_handler,
    )
    fail_out = flaky_agent.process_delivery(dlv2.delivery_id, now=t0)
    assert fail_out.delivery.delivery_status == DeliveryStatus.RETRY_SCHEDULED
    assert fail_out.error is not None

    flaky_handler.handle_event = orig_handle  # type: ignore[method-assign]
    retry_out = flaky_agent.process_delivery(dlv2.delivery_id, now=t0 + timedelta(minutes=2))
    assert retry_out.delivery.delivery_status == DeliveryStatus.PROCESSED
    assert retry_out.result is not None

    # 4) Terminal non-retryable failure (missing shipment) -> DeliveryStatus.FAILED
    evt_bad = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP-MISSING-404",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="missing-shp-term",
            payload=AgentEventPayload(summary="Plan ready", data_source="demo"),
        ),
        authenticated_source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
        validate_shipment=False,
    )
    dlv_bad = loader.list_deliveries_for_event(evt_bad.event_id)[0]
    bad_out = agent.process_delivery(dlv_bad.delivery_id, now=t0 + timedelta(minutes=3))
    assert bad_out.delivery.delivery_status == DeliveryStatus.FAILED
    assert bad_out.error is not None

    # 5) Lease expiration crash recovery + safe at-least-once deduplication
    evt3 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.SHIPMENT_STATUS_CHANGED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="status-lease-rec",
            payload=AgentEventPayload(summary="In transit prep", data_source="system", status="ready"),
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    dlv3 = loader.list_deliveries_for_event(evt3.event_id)[0]
    delivery_svc.claim_delivery(
        dlv3.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        worker_id="crashed-worker",
        lease_seconds=10,
        now=t0,
    )
    # Simulate worker crash AFTER writing update but BEFORE acking delivery:
    agent.event_handler.handle_event(evt3, delivery=dlv3)
    rec = agent.recover_expired_leases(now=t0 + timedelta(seconds=30))
    assert rec.recovered_count == 1

    post_rec = agent.process_delivery(dlv3.delivery_id, now=t0 + timedelta(seconds=35))
    assert post_rec.delivery.delivery_status == DeliveryStatus.PROCESSED
    assert post_rec.result is not None
    assert post_rec.result.created_new is False
    # Total updates on SHP001 equals 3 distinct valid events (evt1, evt2, evt3)
    assert len(loader.list_updates("SHP001")) == 3

    # 6) Unrecognized future event_type handled safely as skipped_irrelevant without crash
    evt_fut = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="future-evt-stub",
            payload=AgentEventPayload(summary="Future", data_source="system"),
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    dlv_fut = loader.list_deliveries_for_event(evt_fut.event_id)[0]
    unknown_evt = AgentEvent.model_construct(
        event_id=evt_fut.event_id,
        shipment_id="SHP001",
        event_type="FUTURE_CUSTOMS_EVENT",
        source_agent=AgentName.COORDINATOR_AGENT,
        target_agent=AgentName.UPDATE_AGENT,
        payload=AgentEventPayload(summary="Future", data_source="system"),
        idempotency_key="future-evt-stub",
    )
    orig_get_event = event_svc.get_event
    event_svc.get_event = lambda eid: unknown_evt if eid == evt_fut.event_id else orig_get_event(eid)  # type: ignore[method-assign]
    fut_out = agent.process_delivery(dlv_fut.delivery_id, now=t0 + timedelta(minutes=4))
    assert fut_out.skipped_irrelevant is True
    assert fut_out.delivery.delivery_status == DeliveryStatus.PROCESSED


def test_update_agent_concurrent_workers_sqlite_no_duplicates(tmp_path: Path) -> None:
    db_file = tmp_path / "conc_agent.db"
    loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{db_file.as_posix()}")
    _seed_plan(loader)
    event_svc = EventService(data_loader=loader)
    delivery_svc = EventDeliveryService(data_loader=loader)

    for idx in range(5):
        event_svc.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.DOCUMENT_UPLOADED,
                source_agent=AgentName.DOCUMENT_AGENT,
                target_agent=AgentName.UPDATE_AGENT,
                idempotency_key=f"conc-up-{idx}",
                payload=AgentEventPayload(
                    summary=f"Uploaded doc {idx}",
                    data_source="system",
                    details={"document_type": "COMMERCIAL_INVOICE"},
                ),
            ),
            authenticated_source_agent=AgentName.DOCUMENT_AGENT,
        )

    def _run_worker(worker_name: str) -> list[str]:
        worker_loader = LogisticsDataLoader(
            backend="sqlite", database_url=f"sqlite:///{db_file.as_posix()}"
        )
        try:
            worker_agent = UpdateAgent(data_loader=worker_loader)
            res = worker_agent.process_pending_deliveries(max_items=20, worker_id=worker_name)
            return [o.delivery.delivery_id for o in res if o.delivery.delivery_status == DeliveryStatus.PROCESSED]
        finally:
            if worker_loader._engine is not None:
                worker_loader._engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_worker, "update-worker-1")
        f2 = pool.submit(_run_worker, "update-worker-2")
        done1 = f1.result()
        done2 = f2.result()

    # Each delivery is processed by at most one winning worker, producing 5 unique updates & 15 notifications
    assert len(done1) + len(done2) == 5
    assert set(done1).isdisjoint(set(done2))
    assert len(loader.list_updates("SHP001")) == 5
    assert len(loader.list_notifications("SHP001")) == 15
    assert len(delivery_svc.list_pending_deliveries(AgentName.UPDATE_AGENT)) == 0
    if loader._engine is not None:
        loader._engine.dispose()
