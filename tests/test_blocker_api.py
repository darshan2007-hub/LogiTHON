"""API integration tests for Stage 8 Blocker Agent endpoints, auth, and idempotency."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_data_loader,
)
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.schemas import CollaborationRecord, CollaborationStatus, PartnerServiceType, ShipmentTaskCreateRequest


def _setup_api(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "blocker-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "blocker-agent-secret")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    loader = LogisticsDataLoader(
        backend="sqlite",
        database_url=f"sqlite:///{(tmp_path / 'api_blockers.db').as_posix()}",
    )
    loader.seed_database_from_json()
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    # Seed SHP001 (EXP001) and SHP002 (EXP002)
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
    tok = create_signed_user_token(actor_id, secret="blocker-user-secret")
    return {"Authorization": f"Bearer {tok}"}


def test_blocker_api_workflow_idempotency_and_authorization(
    tmp_path: Path, monkeypatch
) -> None:
    client, loader = _setup_api(tmp_path, monkeypatch)

    # Create a past-due task on SHP001 using CollaborationService
    CollaborationService(data_loader=loader).create_task(
        "SHP001",
        ShipmentTaskCreateRequest(
            title="Submit customs declaration form",
            created_by="EXP001",
            due_date=date(2020, 1, 1),
            category="customs",
        ),
    )

    # 1) Unauthenticated analyze rejected (401)
    assert client.post("/api/v1/shipments/SHP001/blockers/analyze").status_code == 401

    # 2) Unauthorized exporter EXP002 rejected on SHP001 (403)
    assert (
        client.post(
            "/api/v1/shipments/SHP001/blockers/analyze",
            headers=_bearer("EXP002"),
        ).status_code
        == 403
    )

    # 3) Authorized EXP001 runs analysis -> detects overdue customs task blocker
    run1 = client.post(
        "/api/v1/shipments/SHP001/blockers/analyze",
        headers=_bearer("EXP001"),
    )
    assert run1.status_code == 200
    body1 = run1.json()
    assert len(body1["blockers"]) == 1
    assert len(body1["new_blocker_ids"]) == 1
    blocker_id = body1["blockers"][0]["blocker_id"]
    assert body1["blockers"][0]["category"] == "CUSTOMS_BLOCKER"

    # 4) Re-running analysis does not create duplicate blocker
    run2 = client.post(
        "/api/v1/shipments/SHP001/blockers/analyze",
        headers=_bearer("EXP001"),
    )
    assert run2.status_code == 200
    assert run2.json()["summary"]["total"] == 1
    assert run2.json()["new_blocker_ids"] == []

    # 5) Cross-shipment blocker_id access by EXP002 rejected (403) + spoofing rejected
    assert client.get(f"/api/v1/blockers/{blocker_id}", headers=_bearer("EXP002")).status_code == 403
    assert client.get("/api/v1/shipments/SHP001/blockers", headers=_bearer("EXP002")).status_code == 403
    assert client.get("/api/v1/shipments/SHP001/blockers/summary", headers=_bearer("EXP002")).status_code == 403
    assert (
        client.patch(
            f"/api/v1/blockers/{blocker_id}/status",
            headers=_bearer("EXP002"),
            json={"status": "ACKNOWLEDGED"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/blockers/{blocker_id}/assign",
            headers=_bearer("EXP002"),
            json={"responsible_user_id": "EXP002"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/blockers/{blocker_id}/tasks",
            headers=_bearer("EXP002"),
            json={"assigned_to": "EXP002"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/shipments/SHP001/blockers",
            headers={**_bearer("EXP002"), "X-Authenticated-Actor": "EXP001"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/shipments/SHP001/blockers",
            headers={
                "X-Internal-Agent-Token": "blocker-agent-secret",
                "X-Authenticated-Actor": "EXP001",
            },
        ).status_code
        == 401
    )

    # Unaccepted collaborator (INVITED) denied (403); ACCEPTED collaborator granted (200)
    partner = loader.load_partners()[0]
    collab = loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-BLK-1",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id=partner.partner_id,
            partner_user_id="USR-FF-001",
            partner_name=partner.organization_name,
            partner_service_type=partner.service_type,
            requested_responsibility="Ocean freight",
            invited_by="EXP001",
            status=CollaborationStatus.INVITED,
        )
    )
    assert client.get(f"/api/v1/blockers/{blocker_id}", headers=_bearer("USR-FF-001")).status_code == 403
    assert client.get(f"/api/v1/blockers/{blocker_id}", headers=_bearer(partner.partner_id)).status_code == 403
    loader.save_collaboration(collab.model_copy(update={"status": CollaborationStatus.ACCEPTED}))
    assert client.get(f"/api/v1/blockers/{blocker_id}", headers=_bearer(partner.partner_id)).status_code == 403
    assert client.get(f"/api/v1/blockers/{blocker_id}", headers=_bearer("USR-FF-001")).status_code == 200

    # 6) Assign stakeholder & create resolution task idempotently (201 then 200)
    assign_resp = client.patch(
        f"/api/v1/blockers/{blocker_id}/assign",
        headers=_bearer("EXP001"),
        json={"responsible_stakeholder_role": "customs_broker", "responsible_user_id": "EXP001"},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["responsible_user_id"] == "EXP001"

    task1 = client.post(
        f"/api/v1/blockers/{blocker_id}/tasks",
        headers=_bearer("EXP001"),
        json={"assigned_to": "EXP001"},
    )
    assert task1.status_code == 201
    task2 = client.post(
        f"/api/v1/blockers/{blocker_id}/tasks",
        headers=_bearer("EXP001"),
        json={"assigned_to": "EXP001"},
    )
    assert task2.status_code == 200
    assert task1.json()["task_id"] == task2.json()["task_id"]

    # 7) Dismiss requires dismissal_reason (422 if missing)
    bad_dismiss = client.patch(
        f"/api/v1/blockers/{blocker_id}/status",
        headers=_bearer("EXP001"),
        json={"status": "DISMISSED"},
    )
    assert bad_dismiss.status_code == 422

    # 8) Acknowledge -> Escalate -> Resolve lifecycle + Summary + List
    ack = client.patch(
        f"/api/v1/blockers/{blocker_id}/status",
        headers=_bearer("EXP001"),
        json={"status": "ACKNOWLEDGED", "note": "Broker contacted"},
    )
    assert ack.status_code == 200 and ack.json()["status"] == "ACKNOWLEDGED"

    res = client.patch(
        f"/api/v1/blockers/{blocker_id}/status",
        headers=_bearer("EXP001"),
        json={"status": "RESOLVED", "note": "Customs declaration filed"},
    )
    assert res.status_code == 200 and res.json()["status"] == "RESOLVED"

    # Cannot transition RESOLVED -> ACKNOWLEDGED directly (409)
    bad_trans = client.patch(
        f"/api/v1/blockers/{blocker_id}/status",
        headers=_bearer("EXP001"),
        json={"status": "ACKNOWLEDGED"},
    )
    assert bad_trans.status_code == 409

    listed = client.get("/api/v1/shipments/SHP001/blockers", headers=_bearer("EXP001"))
    assert listed.status_code == 200 and listed.json()["count"] == 1

    summary = client.get("/api/v1/shipments/SHP001/blockers/summary", headers=_bearer("EXP001"))
    assert summary.status_code == 200
    assert summary.json()["total"] == 1
    assert summary.json()["active_count"] == 0
