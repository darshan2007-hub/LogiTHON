"""API integration tests for Stage 9.1 Update Agent endpoints, auth, and notification privacy."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_data_loader,
)
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
)


def _setup_api(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "upd-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "upd-agent-secret")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    loader = LogisticsDataLoader(
        backend="sqlite",
        database_url=f"sqlite:///{(tmp_path / 'api_updates.db').as_posix()}",
    )
    loader.seed_database_from_json()

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    for shp, exp in (("SHP001", "EXP001"), ("SHP002", "EXP002")):
        r = client.post(
            "/api/v1/planning/generate",
            headers=_bearer(exp),
            json={
                "exporter_id": exp,
                "shipment_id": shp,
                "cargo_location": "Chennai, India",
                "destination": "Singapore",
                "product_description": "Electronic components",
                "package_count": 100,
                "package_type": "Cartons",
                "total_weight_kg": 5000,
                "dimensions": {"length_cm": 60, "width_cm": 40, "height_cm": 30},
                "cargo_ready_date": "2026-12-20",
                "shipping_mode": "sea",
            },
        )
        assert r.status_code == 200

    return client, loader


def _bearer(actor_id: str) -> dict[str, str]:
    tok = create_signed_user_token(actor_id, secret="upd-user-secret")
    return {"Authorization": f"Bearer {tok}"}


def test_update_api_endpoints_authorization_and_private_notification_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    client, loader = _setup_api(tmp_path, monkeypatch)

    # Seed an invited partner -> initially 403 -> then accepted
    partner = loader.load_partners()[0]
    collab_svc = CollaborationService(data_loader=loader)
    collab = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-API-1",
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )

    # Publish a document validation event broadcast (delivers to UPDATE_AGENT)
    EventService(data_loader=loader).publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_VALIDATION_PASSED,
            source_agent=AgentName.DOCUMENT_AGENT,
            idempotency_key="api-upd-doc-pass",
            payload=AgentEventPayload(
                summary="Commercial invoice validated",
                data_source="system",
                details={"document_type": "COMMERCIAL_INVOICE", "document_id": "DOC-API-1"},
            ),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
    )

    # 1) Internal delivery process endpoint: rejected for unauth (401), end-user Bearer (401), wrong agent (403)
    assert client.post("/api/v1/agents/update_agent/deliveries/process").status_code == 401
    assert (
        client.post(
            "/api/v1/agents/update_agent/deliveries/process",
            headers=_bearer("EXP001"),
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/agents/update_agent/deliveries/process",
            headers={
                "X-Internal-Agent-Token": "upd-agent-secret",
                "X-Authenticated-Agent": "blocker_agent",
            },
        ).status_code
        == 403
    )

    # While INVITED, collaborator user account is denied (403)
    assert (
        client.get("/api/v1/shipments/SHP001/notifications", headers=_bearer("USR-FF-API-1")).status_code
        == 403
    )

    # Create a REJECTED collaborator with a bound user account to confirm denial (403)
    partners = loader.load_partners()
    if len(partners) > 1:
        rej_partner = partners[1]
        rej_collab = collab_svc.invite_partner(
            CollaborationInviteRequest(
                shipment_id="SHP001",
                partner_id=rej_partner.partner_id,
                partner_user_id="USR-REJ-API-1",
                partner_service_type=rej_partner.service_type,
                invited_by="EXP001",
            )
        )
        collab_svc.respond_to_invitation(
            CollaborationRespondRequest(
                collaboration_id=rej_collab.collaboration_id,
                partner_id=rej_partner.partner_id,
                partner_user_id="USR-REJ-API-1",
                response="rejected",
            ),
            authenticated_actor_id="USR-REJ-API-1",
        )

    # Accept forwarder before UpdateAgent runs so both EXP001 and USR-FF-API-1 get notifications
    collab_svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=collab.collaboration_id,
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-API-1",
            response="accepted",
        ),
        authenticated_actor_id="USR-FF-API-1",
    )

    # 2) Valid UPDATE_AGENT invocation processes pending delivery
    proc = client.post(
        "/api/v1/agents/update_agent/deliveries/process",
        headers={
            "X-Internal-Agent-Token": "upd-agent-secret",
            "X-Authenticated-Agent": "update_agent",
        },
    )
    assert proc.status_code == 200
    assert proc.json()["processed_count"] == 1

    # 3) Unauthenticated / wrong exporter / spoofed header rejected on /updates and /notifications
    assert client.get("/api/v1/shipments/SHP001/updates").status_code == 401
    assert (
        client.get("/api/v1/shipments/SHP001/updates", headers=_bearer("EXP002")).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/shipments/SHP001/notifications",
            headers={**_bearer("EXP002"), "X-Authenticated-Actor": "EXP001"},
        ).status_code
        == 403
    )

    # 4) Authorized EXP001 sees ShipmentUpdate and ONLY EXP001 notifications
    upd_list = client.get("/api/v1/shipments/SHP001/updates", headers=_bearer("EXP001"))
    assert upd_list.status_code == 200
    assert upd_list.json()["count"] == 1
    update_id = upd_list.json()["updates"][0]["update_id"]

    # Cross-shipment update_id lookup denied (403)
    assert client.get(f"/api/v1/updates/{update_id}", headers=_bearer("EXP002")).status_code == 403
    assert client.get(f"/api/v1/updates/{update_id}", headers=_bearer("EXP001")).status_code == 200

    exp_ntfs = client.get("/api/v1/shipments/SHP001/notifications", headers=_bearer("EXP001")).json()
    assert exp_ntfs["count"] == 3
    assert all(n["recipient_user_id"] == "EXP001" for n in exp_ntfs["notifications"])
    exp_ntf_id = exp_ntfs["notifications"][0]["notification_id"]

    # Raw business partner_id token is NOT treated as an account identity -> 403
    assert client.get(f"/api/v1/updates/{update_id}", headers=_bearer(partner.partner_id)).status_code == 403
    assert (
        client.get("/api/v1/shipments/SHP001/notifications", headers=_bearer(partner.partner_id)).status_code
        == 403
    )
    if len(partners) > 1:
        assert (
            client.get("/api/v1/shipments/SHP001/notifications", headers=_bearer("USR-REJ-API-1")).status_code
            == 403
        )

    # Accepted partner sees SHP001 updates & ONLY their own notifications under partner_user_id
    prt_upd = client.get(f"/api/v1/updates/{update_id}", headers=_bearer("USR-FF-API-1"))
    assert prt_upd.status_code == 200
    prt_ntfs = client.get(
        "/api/v1/shipments/SHP001/notifications", headers=_bearer("USR-FF-API-1")
    ).json()
    assert prt_ntfs["count"] == 3
    assert all(
        n["recipient_user_id"] == "USR-FF-API-1" for n in prt_ntfs["notifications"]
    )

    # Partner CANNOT mark EXP001's notification read (403)
    assert (
        client.patch(
            f"/api/v1/notifications/{exp_ntf_id}/read",
            headers=_bearer("USR-FF-API-1"),
        ).status_code
        == 403
    )

    # EXP001 CAN mark their notification read -> persisted cleanly
    read_resp = client.patch(
        f"/api/v1/notifications/{exp_ntf_id}/read",
        headers=_bearer("EXP001"),
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
