"""Stage 9.5A integration tests for API contract, RBAC, legacy security, event privacy, OpenAPI, and planning/outbox consistency."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_collaboration_service,
    get_data_loader,
)
from app.collaboration_service import CollaborationService
from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    OutboxStatus,
    StakeholderRole,
)
from app.workflow_outbox import WorkflowOutboxService

USER_SECRET = "stage95a-user-secret"
AGENT_SECRET = "stage95a-agent-secret"


def _bearer(user_id: str, role: str | StakeholderRole = StakeholderRole.EXPORTER, ttl: int = 3600) -> Dict[str, str]:
    tok = create_signed_user_token(user_id, role=role, secret=USER_SECRET, ttl_seconds=ttl)
    return {"Authorization": f"Bearer {tok}"}


def _agent_headers(agent_name: AgentName) -> Dict[str, str]:
    return {
        "X-Internal-Agent-Token": AGENT_SECRET,
        "X-Authenticated-Agent": agent_name.value,
    }


def _shipment_payload(shipment_id: str = "SHP001", exporter_id: str = "EXP001") -> dict:
    return {
        "exporter_id": exporter_id,
        "shipment_id": shipment_id,
        "cargo_location": "Chennai, India",
        "destination": "Singapore",
        "product_description": "Electronic components",
        "package_count": 100,
        "package_type": "Cartons",
        "total_weight_kg": 5000,
        "dimensions": {"length_cm": 60, "width_cm": 40, "height_cm": 30, "scope": "per_package"},
        "cargo_ready_date": "2026-12-20",
        "shipping_mode": "sea",
    }


def test_legacy_stage45_routes_enforced_in_production_and_configurable_in_dev(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", AGENT_SECRET)
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    # 1) Production mode MUST enforce auth even if ALLOW_LEGACY_PUBLIC_ROUTES=true
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_LEGACY_PUBLIC_ROUTES", "true")
    assert client.post("/api/v1/planning/generate", json=_shipment_payload("SHP001", "EXP001")).status_code == 401

    # Exporter creates SHP001 legitimately
    assert (
        client.post(
            "/api/v1/planning/generate",
            headers=_bearer("EXP001", StakeholderRole.EXPORTER),
            json=_shipment_payload("SHP001", "EXP001"),
        ).status_code
        == 200
    )

    # Unauthenticated calls to Stage 5 endpoints fail with 401
    assert (
        client.post(
            "/api/v1/planning/collaborations/invite",
            json={
                "shipment_id": "SHP001",
                "partner_id": "PTR-FF-001",
                "partner_service_type": "freight_forwarder",
                "invited_by": "EXP001",
            },
        ).status_code
        == 401
    )
    assert client.get("/api/v1/planning/SHP001/collaborations").status_code == 401
    assert client.get("/api/v1/planning/SHP001/activities").status_code == 401
    assert client.get("/api/v1/planning/SHP001/tasks").status_code == 401
    assert (
        client.post(
            "/api/v1/planning/SHP001/tasks",
            json={"title": "Unauth task", "created_by": "EXP001"},
        ).status_code
        == 401
    )

    # Wrong exporter cannot inspect or mutate Stage 5 resources (403)
    exp2 = _bearer("EXP002", StakeholderRole.EXPORTER)
    assert client.get("/api/v1/planning/SHP001/collaborations", headers=exp2).status_code == 403
    assert client.get("/api/v1/planning/SHP001/activities", headers=exp2).status_code == 403
    assert client.get("/api/v1/planning/SHP001/tasks", headers=exp2).status_code == 403
    assert (
        client.post(
            "/api/v1/planning/SHP001/tasks",
            headers=exp2,
            json={"title": "Hostile task", "created_by": "EXP002"},
        ).status_code
        == 403
    )

    # Cross-exporter overwrite of SHP001 blocked (403)
    assert (
        client.post(
            "/api/v1/planning/generate",
            headers=exp2,
            json=_shipment_payload("SHP001", "EXP002"),
        ).status_code
        == 403
    )
    # Spoofed body exporter_id mismatch blocked (403)
    assert (
        client.post(
            "/api/v1/planning/generate",
            headers=exp2,
            json=_shipment_payload("SHP001", "EXP001"),
        ).status_code
        == 403
    )

    # 2) Development mode with ALLOW_LEGACY_PUBLIC_ROUTES=false enforces auth too
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_LEGACY_PUBLIC_ROUTES", "false")
    assert client.get("/api/v1/planning/SHP001/tasks").status_code == 401


def test_token_validation_role_based_access_and_notification_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", AGENT_SECRET)
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    exp_headers = _bearer("EXP001", StakeholderRole.EXPORTER)
    ff_headers = _bearer("USR-FF-95A", StakeholderRole.FREIGHT_FORWARDER)
    tr_headers = _bearer("USR-TR-95A", StakeholderRole.TRANSPORTER)
    cb_headers = _bearer("USR-CB-95A", StakeholderRole.ORIGIN_CUSTOMS_BROKER)
    imp_headers = _bearer("USR-IMP-95A", StakeholderRole.IMPORTER)
    sl_headers = _bearer("USR-SL-95A", StakeholderRole.SHIPPING_LINE)

    # Expired / tampered tokens rejected (401)
    expired = _bearer("EXP001", StakeholderRole.EXPORTER, ttl=-10)
    assert client.post("/api/v1/planning/generate", headers=expired, json=_shipment_payload()).status_code == 401
    tampered = {"Authorization": exp_headers["Authorization"][:-4] + "XXXX"}
    assert client.post("/api/v1/planning/generate", headers=tampered, json=_shipment_payload()).status_code == 401

    # Non-exporter roles cannot create shipments (403 UNAUTHORIZED_ROLE)
    for hdr in (ff_headers, tr_headers, cb_headers, imp_headers, sl_headers):
        resp = client.post(
            "/api/v1/planning/generate",
            headers=hdr,
            json=_shipment_payload("SHP001", exporter_id=hdr["Authorization"]),
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == "UNAUTHORIZED_ROLE"

    # Create shipment SHP001 as EXP001
    assert client.post("/api/v1/planning/generate", headers=exp_headers, json=_shipment_payload()).status_code == 200

    # Invite Freight Forwarder, Transporter, and Importer (via collaboration link for FF/TR, and broker/importer acceptance)
    partners = loader.load_partners()
    ff_partner = next(p for p in partners if p.service_type.value == "freight_forwarder")
    tr_partner = next(p for p in partners if p.service_type.value == "transporter")
    cb_partner = next(p for p in partners if p.service_type.value == "origin_customs_broker")
    dcb_partner = next(p for p in partners if p.service_type.value == "destination_customs_broker")

    ff_col = client.post(
        "/api/v1/planning/collaborations/invite",
        headers=exp_headers,
        json={
            "shipment_id": "SHP001",
            "partner_id": ff_partner.partner_id,
            "partner_user_id": "USR-FF-95A",
            "partner_service_type": ff_partner.service_type.value,
            "invited_by": "EXP001",
        },
    ).json()
    tr_col = client.post(
        "/api/v1/planning/collaborations/invite",
        headers=exp_headers,
        json={
            "shipment_id": "SHP001",
            "partner_id": tr_partner.partner_id,
            "partner_user_id": "USR-TR-95A",
            "partner_service_type": tr_partner.service_type.value,
            "invited_by": "EXP001",
        },
    ).json()
    dcb_col = client.post(
        "/api/v1/planning/collaborations/invite",
        headers=exp_headers,
        json={
            "shipment_id": "SHP001",
            "partner_id": dcb_partner.partner_id,
            "partner_user_id": "USR-IMP-95A",
            "partner_service_type": dcb_partner.service_type.value,
            "invited_by": "EXP001",
        },
    ).json()

    # Exporter cannot respond to own partner invitation (403)
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=exp_headers,
            json={"collaboration_id": ff_col["collaboration_id"], "partner_id": ff_partner.partner_id, "response": "accepted"},
        ).status_code
        == 403
    )

    # Bound user with mismatched partner role cannot accept freight_forwarder invite (403)
    ff_as_transporter = _bearer("USR-FF-95A", StakeholderRole.TRANSPORTER)
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=ff_as_transporter,
            json={"collaboration_id": ff_col["collaboration_id"], "partner_id": ff_partner.partner_id, "response": "accepted"},
        ).status_code
        == 403
    )

    # Freight forwarder accepts -> now gains operational collaborator rights (but cannot invite others)
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=ff_headers,
            json={"collaboration_id": ff_col["collaboration_id"], "partner_id": ff_partner.partner_id, "response": "accepted"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/planning/collaborations/invite",
            headers=ff_headers,
            json={
                "shipment_id": "SHP001",
                "partner_id": cb_partner.partner_id,
                "partner_user_id": "USR-CB-95A",
                "partner_service_type": cb_partner.service_type.value,
                "invited_by": "USR-FF-95A",
            },
        ).status_code
        == 403
    )

    # Transporter accepts -> can list/update tasks & analyze blockers, CANNOT review docs or trigger coordinate or create tasks
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=tr_headers,
            json={"collaboration_id": tr_col["collaboration_id"], "partner_id": tr_partner.partner_id, "response": "accepted"},
        ).status_code
        == 200
    )
    doc_up = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=true",
        headers=ff_headers,
        files={
            "file": (
                "inv.txt",
                b"COMMERCIAL INVOICE\nInvoice Number: INV-95A\nGross Weight: 7500 kg\nTotal Value: 5000\nCurrency: USD\n",
                "text/plain",
            )
        },
    )
    assert doc_up.status_code == 201
    doc_id = doc_up.json()["document_id"]
    assert client.get(f"/api/v1/documents/{doc_id}", headers=tr_headers).status_code == 200
    assert (
        client.patch(
            f"/api/v1/documents/{doc_id}/review",
            headers=tr_headers,
            json={"decisions": [{"field_name": "gross_weight", "action": "confirmed"}], "overall_approval": "approved"},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/shipments/SHP001/coordinate", headers=tr_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/planning/SHP001/tasks",
            headers=tr_headers,
            json={"title": "Not permitted", "created_by": "USR-TR-95A"},
        ).status_code
        == 403
    )

    # Authorized FF creates task & updates it cleanly (audit created_by bound to USR-FF-95A)
    tsk = client.post(
        "/api/v1/planning/SHP001/tasks",
        headers=ff_headers,
        json={"title": "Coordinate booking request", "created_by": "spoofed_field"},
    )
    assert tsk.status_code == 201
    assert tsk.json()["created_by"] == "USR-FF-95A"
    assert (
        client.patch(
            f"/api/v1/planning/SHP001/tasks/{tsk.json()['task_id']}",
            headers=tr_headers,
            json={"status": "in_progress", "updated_by": "USR-TR-95A"},
        ).status_code
        == 200
    )

    # Accept invitation cleanly as broker, then verify IMPORTER token is strictly read-only on mutations
    CollaborationService(data_loader=loader).respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=dcb_col["collaboration_id"],
            partner_id=dcb_partner.partner_id,
            response="accepted",
        ),
        authenticated_actor_id="USR-IMP-95A",
    )
    assert client.get("/api/v1/shipments/SHP001/coordination", headers=imp_headers).status_code == 200
    assert (
        client.patch(
            f"/api/v1/planning/SHP001/tasks/{tsk.json()['task_id']}",
            headers=imp_headers,
            json={"status": "completed", "updated_by": "USR-IMP-95A"},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/shipments/SHP001/blockers/analyze", headers=imp_headers).status_code == 403

    # Trigger coordination & verify private notification isolation between EXP001 and USR-FF-95A
    assert client.post("/api/v1/shipments/SHP001/coordinate", headers=exp_headers, json={"cascade": True}).status_code == 200
    # Emit a domain event so UpdateAgent creates private notifications for both EXP001 and USR-FF-95A
    evt_svc = EventService(data_loader=loader)
    evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_VALIDATION_FAILED,
            source_agent=AgentName.DOCUMENT_AGENT,
            idempotency_key="evt-95a-notif-iso",
            payload=AgentEventPayload(
                summary="Gross weight mismatch on INV-95A.",
                data_source="system",
                related_record_id=doc_id,
                status="validation_failed",
            ),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
    )
    client.post("/api/v1/shipments/SHP001/coordinate", headers=exp_headers, json={"cascade": True})
    exp_notifs = client.get("/api/v1/shipments/SHP001/notifications", headers=exp_headers).json()["notifications"]
    ff_notifs = client.get("/api/v1/shipments/SHP001/notifications", headers=ff_headers).json()["notifications"]
    assert len(exp_notifs) >= 1 and len(ff_notifs) >= 1
    assert all(n["recipient_user_id"] == "EXP001" for n in exp_notifs)
    assert all(n["recipient_user_id"] == "USR-FF-95A" for n in ff_notifs)
    # Cross-recipient notification read mark denied (403)
    assert (
        client.patch(f"/api/v1/notifications/{ff_notifs[0]['notification_id']}/read", headers=exp_headers).status_code
        == 403
    )


def test_event_read_routes_internal_only_and_openapi_security_schemes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", AGENT_SECRET)

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    exp_headers = _bearer("EXP001", StakeholderRole.EXPORTER)
    assert client.post("/api/v1/planning/generate", headers=exp_headers, json=_shipment_payload()).status_code == 200

    evt = EventService(data_loader=loader).publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="evt-95a-read-guard",
            payload=AgentEventPayload(summary="Plan ready", data_source="demo", is_fictional_demo=True),
        ),
        authenticated_source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
    )

    # Normal frontend Bearer users & unauthenticated callers CANNOT access internal event-read endpoints (401)
    for path in (
        f"/api/v1/events/{evt.event_id}",
        "/api/v1/shipments/SHP001/events",
        "/api/v1/agents/coordinator_agent/events",
        f"/api/v1/events/{evt.event_id}/deliveries",
    ):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=exp_headers).status_code == 401

    # Internal agent authentication succeeds cleanly on internal endpoints
    coord_headers = _agent_headers(AgentName.COORDINATOR_AGENT)
    upd_headers = _agent_headers(AgentName.UPDATE_AGENT)
    assert client.get(f"/api/v1/events/{evt.event_id}", headers=coord_headers).status_code == 200
    assert client.get("/api/v1/shipments/SHP001/events", headers=coord_headers).json()["count"] == 1
    assert client.get(f"/api/v1/events/{evt.event_id}/deliveries", headers=coord_headers).json()["count"] == 1
    assert client.get("/api/v1/agents/coordinator_agent/events", headers=coord_headers).status_code == 200
    # In production, update_agent cannot inspect coordinator_agent's event feed (403)
    assert client.get("/api/v1/agents/coordinator_agent/events", headers=upd_headers).status_code == 403

    # Verify /openapi.json and /docs expose security schemes without secrets
    openapi_resp = client.get("/openapi.json")
    assert openapi_resp.status_code == 200
    spec = openapi_resp.json()
    schemes = spec["components"]["securitySchemes"]
    assert "HTTPBearer" in schemes
    assert "APIKeyHeader" in schemes or any("X-Internal-Agent-Token" in str(s) for s in schemes.values())
    raw_spec = openapi_resp.text
    assert USER_SECRET not in raw_spec
    assert AGENT_SECRET not in raw_spec
    assert client.get("/docs").status_code == 200


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_planning_and_outbox_single_transaction_consistency_and_recovery(
    tmp_path: Path, backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", AGENT_SECRET)
    monkeypatch.setenv("EMIT_WORKFLOW_EVENTS", "true")

    db_url = f"sqlite:///{(tmp_path / 'plan_outbox.db').as_posix()}"

    def _new_loader() -> LogisticsDataLoader:
        ldr = (
            LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
            if backend == "json"
            else LogisticsDataLoader(backend="sqlite", database_url=db_url)
        )
        return ldr

    loader = _new_loader()
    if backend == "sqlite":
        loader.seed_database_from_json()

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader

    # 1) Simulate transient save failure BEFORE atomic commit: neither plan nor outbox must remain half-written
    orig_atomic = loader.save_plan_with_outbox
    called = {"fail_once": True}

    def _fail_atomic_once(*args, **kwargs):
        if called["fail_once"]:
            called["fail_once"] = False
            raise DataLoaderError("Simulated atomic plan+outbox write failure")
        return orig_atomic(*args, **kwargs)

    loader.save_plan_with_outbox = _fail_atomic_once  # type: ignore[method-assign]
    client = TestClient(app, raise_server_exceptions=False)
    exp_headers = _bearer("EXP001", StakeholderRole.EXPORTER)

    r_fail = client.post("/api/v1/planning/generate", headers=exp_headers, json=_shipment_payload("SHP001", "EXP001"))
    assert r_fail.status_code == 503
    assert loader.get_plan("SHP001") is None
    assert loader.list_outbox_records(shipment_id="SHP001") == []

    # 2) Simulate event-bus outage AFTER single atomic commit: plan + BOTH outbox records must already be persisted,
    #    and retry/restart recovery publishes exact 2 events with zero duplicates!
    outbox_svc = WorkflowOutboxService(data_loader=loader)
    orig_dispatch = outbox_svc.dispatch_outbox_record

    def _fail_bus_publish(rec):
        failed = rec.model_copy(
            update={
                "status": OutboxStatus.PUBLISH_FAILED,
                "attempt_count": rec.attempt_count + 1,
                "last_error": "Simulated event bus outage",
            }
        )
        return loader.update_outbox_record(failed)

    outbox_svc.dispatch_outbox_record = _fail_bus_publish  # type: ignore[method-assign]
    app.dependency_overrides[get_collaboration_service] = lambda: CollaborationService(
        data_loader=loader,
        outbox_service=outbox_svc,
        emit_workflow_events=True,
    )

    r_ok = client.post("/api/v1/planning/generate", headers=exp_headers, json=_shipment_payload("SHP001", "EXP001"))
    assert r_ok.status_code == 200
    assert loader.get_plan("SHP001") is not None
    obx_list = loader.list_outbox_records(shipment_id="SHP001")
    assert len(obx_list) == 2
    assert {o.event_request.event_type for o in obx_list} == {
        AgentEventType.SHIPMENT_CREATED,
        AgentEventType.PLAN_GENERATED,
    }
    assert all(o.status == OutboxStatus.PUBLISH_FAILED for o in obx_list)
    assert loader.list_events(shipment_id="SHP001") == []

    # Restore dispatch & simulate server restart (fresh loader) -> outbox retries cleanly without duplicates
    outbox_svc.dispatch_outbox_record = orig_dispatch  # type: ignore[method-assign]
    restarted_loader = _new_loader()
    recovery_outbox = WorkflowOutboxService(data_loader=restarted_loader)
    summary = recovery_outbox.retry_pending_outbox(shipment_id="SHP001")
    assert summary.published_count == 2
    assert summary.failed_count == 0
    assert len(restarted_loader.list_events(shipment_id="SHP001")) == 2

    # Repeated /planning/generate call afterwards must NOT emit duplicate SHIPMENT_CREATED / PLAN_GENERATED events
    app.dependency_overrides[get_collaboration_service] = lambda: CollaborationService(
        data_loader=loader,
        outbox_service=WorkflowOutboxService(data_loader=loader),
        emit_workflow_events=True,
    )
    r_retry = client.post("/api/v1/planning/generate", headers=exp_headers, json=_shipment_payload("SHP001", "EXP001"))
    assert r_retry.status_code == 200
    assert len(restarted_loader.list_events(shipment_id="SHP001")) == 2
