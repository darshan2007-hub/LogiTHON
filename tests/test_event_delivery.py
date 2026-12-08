"""Stage 6.1 tests: independent broadcast deliveries, leases, retries, concurrency & auth."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, get_authenticated_source_agent, get_data_loader
from app.data_loader import DeliveryAuthorizationError, LogisticsDataLoader
from app.event_delivery_service import (
    DeliveryStateError,
    EventDeliveryConfig,
    EventDeliveryService,
)
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    DeliveryStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str = "SHP001") -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Demo sea shipment",
            ),
        )
    )


def _make_loader(backend: str, tmp_path: Path, name: str = "state") -> LogisticsDataLoader:
    if backend == "json":
        loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / name)
    else:
        db_url = f"sqlite:///{(tmp_path / f'{name}.db').as_posix()}"
        loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    return loader


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_targeted_and_broadcast_deliveries_independent_statuses(backend: str, tmp_path: Path) -> None:
    """Broadcast creates per-recipient deliveries (excluding source); agents process independently."""
    loader = _make_loader(backend, tmp_path)
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)

    # 1) Targeted event -> 1 delivery
    targeted_evt = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="dlv-targeted-1",
            payload=AgentEventPayload(summary="Targeted event"),
        )
    )
    targeted_dlvs = delivery_svc.list_deliveries_for_event(targeted_evt.event_id)
    assert len(targeted_dlvs) == 1
    assert targeted_dlvs[0].recipient_agent == AgentName.COORDINATOR_AGENT

    # 2) Broadcast event -> 4 deliveries (excludes source_agent BLOCKER_AGENT)
    broadcast_evt = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.BLOCKER_DETECTED,
            source_agent=AgentName.BLOCKER_AGENT,
            target_agent=None,
            idempotency_key="dlv-broadcast-1",
            payload=AgentEventPayload(summary="Customs invoice missing"),
        )
    )
    b_dlvs = delivery_svc.list_deliveries_for_event(broadcast_evt.event_id)
    recipients = {d.recipient_agent for d in b_dlvs}
    assert recipients == {
        AgentName.LOGISTICS_PLANNING_AGENT,
        AgentName.DOCUMENT_AGENT,
        AgentName.UPDATE_AGENT,
        AgentName.COORDINATOR_AGENT,
    }
    assert AgentName.BLOCKER_AGENT not in recipients

    # 3) Two agents process the same broadcast event independently without affecting others
    dlv_by_agent = {d.recipient_agent: d for d in b_dlvs}

    doc_claimed = delivery_svc.claim_delivery(
        dlv_by_agent[AgentName.DOCUMENT_AGENT].delivery_id,
        acting_agent=AgentName.DOCUMENT_AGENT,
        worker_id="doc-worker-1",
    )
    doc_done = delivery_svc.mark_delivery_processed(
        doc_claimed.delivery_id,
        acting_agent=AgentName.DOCUMENT_AGENT,
    )
    assert doc_done.delivery_status == DeliveryStatus.PROCESSED

    coord_claimed = delivery_svc.claim_delivery(
        dlv_by_agent[AgentName.COORDINATOR_AGENT].delivery_id,
        acting_agent=AgentName.COORDINATOR_AGENT,
        worker_id="coord-worker-1",
    )
    coord_done = delivery_svc.mark_delivery_processed(
        coord_claimed.delivery_id,
        acting_agent=AgentName.COORDINATOR_AGENT,
    )
    assert coord_done.delivery_status == DeliveryStatus.PROCESSED

    # UPDATE_AGENT remains untouched (PENDING)
    upd_state = delivery_svc.get_delivery(dlv_by_agent[AgentName.UPDATE_AGENT].delivery_id)
    assert upd_state.delivery_status == DeliveryStatus.PENDING

    # Duplicate consumer processing prevented
    with pytest.raises(DeliveryStateError):
        delivery_svc.claim_delivery(
            doc_done.delivery_id,
            acting_agent=AgentName.DOCUMENT_AGENT,
        )
    with pytest.raises(DeliveryStateError):
        delivery_svc.mark_delivery_processed(
            doc_done.delivery_id,
            acting_agent=AgentName.DOCUMENT_AGENT,
        )


def test_lease_expiration_recovery_retries_and_max_attempts(tmp_path: Path) -> None:
    """Crashed worker lease is recovered; retry backoff & max_attempts terminal failure enforced."""
    loader = _make_loader("sqlite", tmp_path, "leases")
    cfg = EventDeliveryConfig(
        default_max_attempts=3,
        base_retry_delay_seconds=10,
        max_retry_delay_seconds=60,
        default_lease_seconds=30,
    )
    delivery_svc = EventDeliveryService(data_loader=loader, config=cfg)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)

    evt = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_MISSING,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="lease-retry-test-1",
            payload=AgentEventPayload(summary="Test lease and retry"),
        )
    )
    dlv = delivery_svc.list_deliveries_for_event(evt.event_id)[0]
    t0 = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)

    # Attempt 1: Worker 1 claims and crashes before completing
    c1 = delivery_svc.claim_delivery(
        dlv.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        worker_id="crashed-worker",
        lease_seconds=30,
        now=t0,
    )
    assert c1.attempt_count == 1
    assert c1.delivery_status == DeliveryStatus.PROCESSING

    # Before lease expires: recovery finds nothing
    assert delivery_svc.recover_expired_leases(now=t0 + timedelta(seconds=10)).recovered_count == 0

    # After lease expires (+35s): lease recovery moves to RETRY_SCHEDULED (due immediately)
    t_recover = t0 + timedelta(seconds=35)
    recovered = delivery_svc.recover_expired_leases(now=t_recover)
    assert recovered.recovered_delivery_ids == [dlv.delivery_id]

    # Attempt 2: Worker 2 claims and fails retryably -> exponential backoff (20s)
    c2 = delivery_svc.claim_delivery(
        dlv.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        worker_id="worker-2",
        now=t_recover,
    )
    assert c2.attempt_count == 2
    r2 = delivery_svc.mark_delivery_failed(
        dlv.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        error_detail="Temporary downstream timeout using Bearer secret123",
        retryable=True,
        now=t_recover,
    )
    assert r2.delivery_status == DeliveryStatus.RETRY_SCHEDULED
    assert r2.next_retry_at == t_recover + timedelta(seconds=20)
    assert "secret123" not in (r2.error_detail or "")
    assert "[REDACTED]" in (r2.error_detail or "")

    # Cannot claim before next_retry_at
    with pytest.raises(DeliveryStateError):
        delivery_svc.claim_delivery(
            dlv.delivery_id,
            acting_agent=AgentName.UPDATE_AGENT,
            now=t_recover + timedelta(seconds=5),
        )

    # Attempt 3 (at next_retry_at): fails again -> max_attempts (3) reached -> terminal FAILED
    t3 = t_recover + timedelta(seconds=20)
    c3 = delivery_svc.claim_delivery(
        dlv.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        worker_id="worker-3",
        now=t3,
    )
    assert c3.attempt_count == 3
    final_fail = delivery_svc.mark_delivery_failed(
        dlv.delivery_id,
        acting_agent=AgentName.UPDATE_AGENT,
        error_detail="Still unreachable",
        retryable=True,
        now=t3,
    )
    assert final_fail.delivery_status == DeliveryStatus.FAILED
    assert final_fail.next_retry_at is None

    # Non-retryable failure immediately becomes terminal FAILED on attempt 1
    evt2 = event_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_VALIDATION_FAILED,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="non-retryable-1",
            payload=AgentEventPayload(summary="Malformed schema"),
        )
    )
    dlv2 = delivery_svc.list_deliveries_for_event(evt2.event_id)[0]
    delivery_svc.claim_delivery(dlv2.delivery_id, acting_agent=AgentName.COORDINATOR_AGENT, now=t0)
    hard_fail = delivery_svc.mark_delivery_failed(
        dlv2.delivery_id,
        acting_agent=AgentName.COORDINATOR_AGENT,
        error_detail="Permanent validation mismatch",
        retryable=False,
        now=t0,
    )
    assert hard_fail.delivery_status == DeliveryStatus.FAILED
    assert hard_fail.attempt_count == 1


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_concurrent_delivery_claiming_status_updates_and_duplicate_publishing(
    backend: str, tmp_path: Path
) -> None:
    """Real multi-threaded races: atomic claim, atomic status update, and idempotent publish."""
    loader = _make_loader(backend, tmp_path, f"conc_{backend}")
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)

    # 1) Concurrent duplicate event publishing (8 threads, identical idempotency_key)
    req = AgentEventCreateRequest(
        shipment_id="SHP001",
        event_type=AgentEventType.PLAN_GENERATED,
        source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
        target_agent=AgentName.COORDINATOR_AGENT,
        idempotency_key="concurrent-dup-key-1",
        payload=AgentEventPayload(summary="Concurrent publish test"),
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _i: event_svc.publish_event_with_status(req), range(8)))

    event_ids = {ev.event_id for ev, _ in results}
    created_flags = [flag for _, flag in results]
    assert len(event_ids) == 1
    assert created_flags.count(True) == 1
    assert created_flags.count(False) == 7
    assert len(event_svc.list_events(shipment_id="SHP001")) == 1

    target_delivery = delivery_svc.list_deliveries_for_event(next(iter(event_ids)))[0]

    # 2) Concurrent delivery claiming (8 workers racing on 1 pending delivery)
    def _try_claim(idx: int) -> str:
        try:
            claimed = delivery_svc.claim_delivery(
                target_delivery.delivery_id,
                acting_agent=AgentName.COORDINATOR_AGENT,
                worker_id=f"worker-{idx}",
            )
            return f"CLAIMED:{claimed.worker_id}"
        except DeliveryStateError:
            return "CONFLICT"

    with ThreadPoolExecutor(max_workers=8) as pool:
        claim_outcomes = list(pool.map(_try_claim, range(8)))

    winners = [o for o in claim_outcomes if o.startswith("CLAIMED:")]
    conflicts = [o for o in claim_outcomes if o == "CONFLICT"]
    assert len(winners) == 1
    assert len(conflicts) == 7
    assert delivery_svc.get_delivery(target_delivery.delivery_id).attempt_count == 1

    # 3) Concurrent status updates (8 threads trying to mark_delivery_processed / failed)
    def _try_finish(idx: int) -> str:
        try:
            if idx % 2 == 0:
                delivery_svc.mark_delivery_processed(
                    target_delivery.delivery_id,
                    acting_agent=AgentName.COORDINATOR_AGENT,
                )
                return "PROCESSED"
            delivery_svc.mark_delivery_failed(
                target_delivery.delivery_id,
                acting_agent=AgentName.COORDINATOR_AGENT,
                error_detail="Concurrent failure",
                retryable=False,
            )
            return "FAILED"
        except DeliveryStateError:
            return "CONFLICT"

    with ThreadPoolExecutor(max_workers=8) as pool:
        finish_outcomes = list(pool.map(_try_finish, range(8)))

    non_conflict = [o for o in finish_outcomes if o != "CONFLICT"]
    assert len(non_conflict) == 1


def test_api_authentication_hardening_and_delivery_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unauthenticated/spoofed requests rejected; dev simulation disabled in production."""
    app = create_app()
    loader = _make_loader("json", tmp_path, "auth_state")
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    # Even if ALLOW_DEV_AGENT_IMPERSONATION=true, production ignores X-Dev-Agent
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_AGENT_IMPERSONATION", "true")
    prod_attempt = client.post(
        "/api/v1/events",
        headers={"X-Dev-Agent": "logistics_planning_agent"},
        json={
            "shipment_id": "SHP001",
            "event_type": "PLAN_GENERATED",
            "source_agent": "logistics_planning_agent",
            "idempotency_key": "prod-dev-header-blocked",
            "payload": {"summary": "Must be rejected"},
        },
    )
    assert prod_attempt.status_code == 401
    assert prod_attempt.json()["error_code"] == "UNAUTHENTICATED_AGENT"

    # Internal backend token verifies identity securely
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "backend-secret-token")
    bad_token = client.post(
        "/api/v1/events",
        headers={
            "X-Internal-Agent-Token": "wrong-token",
            "X-Authenticated-Agent": "logistics_planning_agent",
        },
        json={
            "shipment_id": "SHP001",
            "event_type": "PLAN_GENERATED",
            "source_agent": "logistics_planning_agent",
            "idempotency_key": "bad-token-1",
            "payload": {"summary": "Invalid token"},
        },
    )
    assert bad_token.status_code == 401

    # Valid internal token publishes broadcast event
    pub_resp = client.post(
        "/api/v1/events",
        headers={
            "X-Internal-Agent-Token": "backend-secret-token",
            "X-Authenticated-Agent": "logistics_planning_agent",
        },
        json={
            "shipment_id": "SHP001",
            "event_type": "PLAN_GENERATED",
            "source_agent": "logistics_planning_agent",
            "target_agent": None,
            "idempotency_key": "auth-broadcast-1",
            "payload": {"summary": "Broadcast plan ready"},
        },
    )
    assert pub_resp.status_code == 201
    event_id = pub_resp.json()["event_id"]

    # Coordinator inspects only its own deliveries; cannot inspect Document Agent's deliveries
    coord_headers = {
        "X-Internal-Agent-Token": "backend-secret-token",
        "X-Authenticated-Agent": "coordinator_agent",
    }
    doc_headers = {
        "X-Internal-Agent-Token": "backend-secret-token",
        "X-Authenticated-Agent": "document_agent",
    }

    assert (
        client.get("/api/v1/agents/document_agent/deliveries", headers=coord_headers).status_code
        == 403
    )
    coord_dlvs = client.get(
        "/api/v1/agents/coordinator_agent/deliveries?pending_only=true",
        headers=coord_headers,
    )
    assert coord_dlvs.status_code == 200
    coord_dlv_id = coord_dlvs.json()["deliveries"][0]["delivery_id"]

    # Document agent cannot claim or update Coordinator's delivery (403)
    assert (
        client.post(
            f"/api/v1/deliveries/{coord_dlv_id}/claim",
            headers=doc_headers,
            json={"worker_id": "rogue-doc"},
        ).status_code
        == 403
    )

    # Coordinator claims and processes its delivery; Document agent's delivery stays pending
    claimed = client.post(
        f"/api/v1/deliveries/{coord_dlv_id}/claim",
        headers=coord_headers,
        json={"worker_id": "coord-1"},
    )
    assert claimed.status_code == 200
    assert claimed.json()["delivery_status"] == "processing"

    processed = client.patch(
        f"/api/v1/deliveries/{coord_dlv_id}",
        headers=coord_headers,
        json={"status": "processed"},
    )
    assert processed.status_code == 200
    assert processed.json()["delivery_status"] == "processed"

    # Document agent's delivery for the same broadcast event is still pending
    doc_dlvs = client.get(
        "/api/v1/agents/document_agent/deliveries?pending_only=true",
        headers=doc_headers,
    ).json()["deliveries"]
    assert len(doc_dlvs) == 1
    assert doc_dlvs[0]["event_id"] == event_id
    assert doc_dlvs[0]["delivery_status"] == "pending"


def test_delivery_persistence_across_json_and_sqlite_reloads(tmp_path: Path) -> None:
    """Event deliveries and statuses survive JSON and SQLite backend restarts."""
    for backend in ("json", "sqlite"):
        loader1 = _make_loader(backend, tmp_path, f"reload_{backend}")
        svc1 = EventDeliveryService(data_loader=loader1)
        ev_svc1 = EventService(data_loader=loader1, delivery_service=svc1)

        ev = ev_svc1.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.TASK_CREATED,
                source_agent=AgentName.COORDINATOR_AGENT,
                target_agent=AgentName.UPDATE_AGENT,
                idempotency_key=f"reload-{backend}-1",
                payload=AgentEventPayload(summary="Persist delivery test"),
            )
        )
        dlv = svc1.list_deliveries_for_event(ev.event_id)[0]
        svc1.claim_delivery(dlv.delivery_id, acting_agent=AgentName.UPDATE_AGENT)
        svc1.mark_delivery_processed(dlv.delivery_id, acting_agent=AgentName.UPDATE_AGENT)

        # Fresh loader instance simulating server restart
        if backend == "json":
            loader2 = LogisticsDataLoader(backend="json", state_dir=tmp_path / f"reload_{backend}")
        else:
            loader2 = LogisticsDataLoader(
                backend="sqlite",
                database_url=f"sqlite:///{(tmp_path / f'reload_{backend}.db').as_posix()}",
            )
        svc2 = EventDeliveryService(data_loader=loader2)
        reloaded = svc2.get_delivery(dlv.delivery_id)
        assert reloaded.delivery_status == DeliveryStatus.PROCESSED
        assert reloaded.attempt_count == 1
        assert reloaded.consumer_idempotency_key == f"{ev.event_id}:update_agent"
