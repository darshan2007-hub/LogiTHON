"""Tests for Stage 5 collaboration invitations, partner responses, activity logs, and persistence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import create_app, get_collaboration_service, get_data_loader
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader


def _build_client(loader: LogisticsDataLoader, allow_demo: bool = True) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_collaboration_service] = lambda: CollaborationService(
        data_loader=loader,
        allow_demo_collaborations=allow_demo,
    )
    return TestClient(app, raise_server_exceptions=False)


def _seed_shipment(client: TestClient, shipment_id: str = "SHP001") -> None:
    payload = {
        "exporter_id": "EXP001",
        "shipment_id": shipment_id,
        "cargo_location": "Chennai, India",
        "destination": "Singapore",
        "product_description": "Electronic components",
        "package_count": 100,
        "package_type": "Cartons",
        "total_weight_kg": 5000,
        "dimensions": {"length_cm": 60, "width_cm": 40, "height_cm": 30},
        "cargo_ready_date": "2026-12-20",
        "shipping_mode": "sea",
    }
    resp = client.post("/api/v1/planning/generate", json=payload)
    assert resp.status_code == 200


def test_valid_invitation_and_retrieval_and_activity_log(tmp_path: Path) -> None:
    """Cases 1, 10, 11: Invite partner as 'invited', retrieve collaborations and activity history."""
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    client = _build_client(loader)
    _seed_shipment(client, "SHP001")

    invite_resp = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
            "message": "Please quote Chennai to Singapore LCL sea freight.",
        },
    )
    assert invite_resp.status_code == 201
    invite_data = invite_resp.json()
    assert invite_data["status"] == "invited"
    assert invite_data["is_fictional_demo"] is True
    assert invite_data["partner_id"] == "PTR-FF-001"
    assert invite_data["invited_by"] == "EXP001"

    collabs_resp = client.get("/api/v1/planning/SHP001/collaborations")
    assert collabs_resp.status_code == 200
    collabs_body = collabs_resp.json()
    assert collabs_body["shipment_id"] == "SHP001"
    assert collabs_body["count"] == 1
    assert collabs_body["collaborations"][0]["status"] == "invited"

    acts_resp = client.get("/api/v1/planning/SHP001/activities")
    assert acts_resp.status_code == 200
    actions = [a["action"] for a in acts_resp.json()["activities"]]
    assert actions == ["shipment_status_updated", "invitation_created"]


def test_invitation_validation_errors_and_demo_restriction(tmp_path: Path) -> None:
    """Cases 2, 3, 4, 5: Invalid shipment, invalid partner, wrong service type, duplicate, and demo block."""
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    client = _build_client(loader)
    _seed_shipment(client, "SHP001")

    # Case 2: Invalid shipment
    bad_shp = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP-MISSING",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    )
    assert bad_shp.status_code == 404
    assert bad_shp.json()["error_code"] == "RECORD_NOT_FOUND"

    # Case 3: Invalid partner
    bad_ptr = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-NONEXISTENT",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    )
    assert bad_ptr.status_code == 404
    assert bad_ptr.json()["error_code"] == "RECORD_NOT_FOUND"

    # Case 4: Wrong partner service type
    wrong_role = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "transporter",
            "invited_by": "EXP001",
        },
    )
    assert wrong_role.status_code == 400
    assert wrong_role.json()["error_code"] == "COLLABORATION_VALIDATION_ERROR"

    # Case 5: Duplicate active invitation
    first = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    )
    assert first.status_code == 201

    dup = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "DUPLICATE_INVITATION"

    # Demo-mode disabled rejects fictional demo partner
    strict_client = _build_client(loader, allow_demo=False)
    blocked = strict_client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-OCB-001",
            "partner_service_type": "origin_customs_broker",
            "invited_by": "EXP001",
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["error_code"] == "DEMO_COLLABORATION_FORBIDDEN"


def test_partner_accept_reject_unauthorized_and_already_resolved(tmp_path: Path) -> None:
    """Cases 6, 7, 8, 9: Accept, reject, unauthorized partner block, and completed invitation block."""
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    client = _build_client(loader)
    _seed_shipment(client, "SHP001")

    inv1 = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    ).json()
    col1_id = inv1["collaboration_id"]

    # Case 8: Unauthorized partner cannot respond on behalf of PTR-FF-001
    unauth = client.post(
        "/api/v1/planning/collaborations/respond",
        json={
            "collaboration_id": col1_id,
            "partner_id": "PTR-FF-002",
            "response": "accepted",
        },
    )
    assert unauth.status_code == 403
    assert unauth.json()["error_code"] == "UNAUTHORIZED_PARTNER"

    # Case 6: Partner accepts invitation
    accepted = client.post(
        "/api/v1/planning/collaborations/respond",
        json={
            "collaboration_id": col1_id,
            "partner_id": "PTR-FF-001",
            "response": "accepted",
            "response_message": "We can handle the LCL consolidation.",
        },
    )
    assert accepted.status_code == 200
    acc_data = accepted.json()
    assert acc_data["status"] == "accepted"
    assert acc_data["partner_note"] == "We can handle the LCL consolidation."
    assert acc_data["responded_at"] is not None

    # Case 9: Already resolved invitation cannot receive another response
    second_resp = client.post(
        "/api/v1/planning/collaborations/respond",
        json={
            "collaboration_id": col1_id,
            "partner_id": "PTR-FF-001",
            "response": "rejected",
        },
    )
    assert second_resp.status_code == 409
    assert second_resp.json()["error_code"] == "INVALID_STATE_TRANSITION"

    # Case 7: Partner rejects a separate invitation
    inv2 = client.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP001",
            "partner_id": "PTR-OCB-001",
            "partner_service_type": "origin_customs_broker",
            "invited_by": "EXP001",
        },
    ).json()
    rejected = client.post(
        "/api/v1/planning/collaborations/respond",
        json={
            "collaboration_id": inv2["collaboration_id"],
            "partner_id": "PTR-OCB-001",
            "response": "rejected",
            "response_message": "Fully booked for that window.",
        },
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    acts = client.get("/api/v1/planning/SHP001/activities").json()["activities"]
    assert [a["action"] for a in acts] == [
        "shipment_status_updated",
        "invitation_created",
        "invitation_accepted",
        "invitation_created",
        "invitation_rejected",
    ]


def test_persistence_across_json_and_sqlite_reloads(tmp_path: Path) -> None:
    """Case 16: Collaborations, plans, and activity logs survive backend reloads without clobbering."""
    # 1) JSON state persistence across reload
    state_dir = tmp_path / "json_state"
    loader_a = LogisticsDataLoader(backend="json", state_dir=state_dir)
    client_a = _build_client(loader_a)
    _seed_shipment(client_a, "SHP-J1")
    _seed_shipment(client_a, "SHP-J2")

    inv = client_a.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP-J1",
            "partner_id": "PTR-FF-001",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    ).json()

    # Simulate application restart with a fresh loader instance
    loader_b = LogisticsDataLoader(backend="json", state_dir=state_dir)
    client_b = _build_client(loader_b)
    reloaded = client_b.get("/api/v1/planning/SHP-J1/collaborations")
    assert reloaded.status_code == 200
    assert reloaded.json()["count"] == 1
    assert reloaded.json()["collaborations"][0]["collaboration_id"] == inv["collaboration_id"]
    assert loader_b.get_plan("SHP-J2") is not None

    # 2) SQLite persistence across reload
    db_url = f"sqlite:///{(tmp_path / 'collab_persist.db').as_posix()}"
    sql_loader_1 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    sql_loader_1.seed_database_from_json()
    sql_client_1 = _build_client(sql_loader_1)
    _seed_shipment(sql_client_1, "SHP-SQL1")
    sql_inv = sql_client_1.post(
        "/api/v1/planning/collaborations/invite",
        json={
            "shipment_id": "SHP-SQL1",
            "partner_id": "PTR-TRN-001",
            "partner_service_type": "transporter",
            "invited_by": "EXP001",
        },
    ).json()

    sql_loader_2 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    sql_client_2 = _build_client(sql_loader_2)
    sql_collabs = sql_client_2.get("/api/v1/planning/SHP-SQL1/collaborations").json()
    assert sql_collabs["count"] == 1
    assert sql_collabs["collaborations"][0]["collaboration_id"] == sql_inv["collaboration_id"]
    sql_acts = sql_client_2.get("/api/v1/planning/SHP-SQL1/activities").json()
    assert [a["action"] for a in sql_acts["activities"]] == [
        "shipment_status_updated",
        "invitation_created",
    ]
