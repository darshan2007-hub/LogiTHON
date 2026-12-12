"""Integration tests for FastAPI endpoints in app.api."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import create_app, get_authenticated_source_agent, get_data_loader
from app.data_loader import LogisticsDataLoader
from app.schemas import AgentName


def _make_client(tmp_path: Path | None = None) -> TestClient:
    app = create_app()
    if tmp_path is not None:
        loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app, raise_server_exceptions=False)


def test_health_endpoint() -> None:
    """Case 12: GET /api/v1/health returns service status, version, and backend config."""
    client = _make_client()
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "LogiTHON Logistics Planning Agent"
    assert body["data_backend"] == "json"
    assert isinstance(body["version"], str)


def test_generate_planning_endpoint_chennai_to_singapore(tmp_path: Path) -> None:
    """Case 13 & 16: POST /api/v1/planning/generate returns complete JSON-serializable plan."""
    client = _make_client(tmp_path)
    payload = {
        "exporter_id": "EXP001",
        "shipment_id": "SHP001",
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

    response = client.post("/api/v1/planning/generate", json=payload)
    assert response.status_code == 200

    data = response.json()
    assert data["shipment_id"] == "SHP001"
    assert data["planning_status"] == "recommendations_generated"
    assert data["data_source"] == "demo"
    assert data["shipment_analysis"]["cargo_category"] == "electronics"
    assert data["shipment_analysis"]["sea_revenue_tonnes"] == 7.2
    assert len(data["origin_port_recommendations"]) == 3
    assert len(data["destination_port_recommendations"]) == 1
    assert len(data["route_recommendations"]) == 3
    assert all(r["estimated_transit_days_min"] is None for r in data["route_recommendations"])
    assert all(
        p["is_fictional_demo"] is True and p["availability_status"] == "unverified"
        for p in data["partner_recommendations"]["freight_forwarders"]
    )
    assert all(
        p["score_breakdown"]["is_advisory"] is True
        for p in data["origin_port_recommendations"]
    )
    # Re-serialize explicitly to confirm full JSON compatibility
    assert json.dumps(data)


def test_generate_planning_invalid_request_returns_consistent_422() -> None:
    """Case 14: Invalid shipment payload returns 422 with ErrorResponse envelope."""
    client = _make_client()
    invalid_payload = {
        "exporter_id": "EXP001",
        "shipment_id": "SHP001",
        "cargo_location": " ",
        "destination": "Singapore",
        "product_description": "Electronics",
        "total_weight_kg": -100,
    }

    response = client.post("/api/v1/planning/generate", json=invalid_payload)
    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert "details" in body


def test_ports_partners_and_routes_catalog_endpoints() -> None:
    """Case 15: GET /api/v1/ports, /partners, and /routes return validated catalog data."""
    client = _make_client()

    ports_resp = client.get("/api/v1/ports")
    assert ports_resp.status_code == 200
    ports_body = ports_resp.json()
    assert ports_body["count"] == 10
    assert ports_body["data_source"] == "demo"

    air_ports_resp = client.get("/api/v1/ports?port_type=air")
    assert air_ports_resp.status_code == 200
    assert air_ports_resp.json()["count"] == 3

    partners_resp = client.get("/api/v1/partners")
    assert partners_resp.status_code == 200
    partners_body = partners_resp.json()
    assert partners_body["count"] == 9
    assert partners_body["contains_fictional_demo_records"] is True
    assert "fictional" in partners_body["disclaimer"].lower()
    assert all(p["is_fictional_demo"] is True for p in partners_body["records"])

    routes_resp = client.get("/api/v1/routes")
    assert routes_resp.status_code == 200
    routes_body = routes_resp.json()
    assert routes_body["count"] == 7
    assert routes_body["has_verified_schedules"] is False
    assert all(r["estimated_transit_days_min"] is None for r in routes_body["records"])


def test_dependency_override_and_backend_error_handling(tmp_path: Path) -> None:
    """Broken data directory returns structured 503 DATA_BACKEND_ERROR without crashing."""
    app = create_app()
    broken_loader = LogisticsDataLoader(backend="json", data_dir=tmp_path)
    app.dependency_overrides[get_data_loader] = lambda: broken_loader

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/api/v1/ports")
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "DATA_BACKEND_ERROR"


def test_stage6_event_endpoints_validation_idempotency_and_auth_override(tmp_path: Path) -> None:
    """Tests POST/GET/PATCH Stage 6 event endpoints, unknown agents, and auth context override."""
    app = create_app()
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app, raise_server_exceptions=False)

    # Seed SHP001 via planning endpoint
    plan_resp = client.post(
        "/api/v1/planning/generate",
        json={
            "exporter_id": "EXP001",
            "shipment_id": "SHP001",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronic components",
            "total_weight_kg": 5000,
            "shipping_mode": "sea",
        },
    )
    assert plan_resp.status_code == 200

    # Unauthenticated event publishing is rejected by default (401)
    evt_payload = {
        "shipment_id": "SHP001",
        "event_type": "PLAN_GENERATED",
        "source_agent": "logistics_planning_agent",
        "target_agent": "coordinator_agent",
        "idempotency_key": "api-evt-001",
        "payload": {
            "summary": "Plan ready for SHP001",
            "data_source": "demo",
            "is_fictional_demo": True,
        },
    }
    unauth = client.post("/api/v1/events", json=evt_payload)
    assert unauth.status_code == 401
    assert unauth.json()["error_code"] == "UNAUTHENTICATED_AGENT"

    # Authenticate as logistics_planning_agent via backend dependency override
    app.dependency_overrides[get_authenticated_source_agent] = (
        lambda: AgentName.LOGISTICS_PLANNING_AGENT
    )

    created = client.post("/api/v1/events", json=evt_payload)
    assert created.status_code == 201
    event_id = created.json()["event_id"]

    # Idempotent replay returns 200 and same event_id
    replay = client.post("/api/v1/events", json=evt_payload)
    assert replay.status_code == 200
    assert replay.json()["event_id"] == event_id

    # Conflicting idempotency key returns 409
    conflict = client.post(
        "/api/v1/events",
        json={
            **evt_payload,
            "event_type": "BLOCKER_DETECTED",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "DUPLICATE_EVENT_IDEMPOTENCY_KEY"

    # Arbitrary unvalidated metadata rejected with 422
    bad_meta = client.post(
        "/api/v1/events",
        json={**evt_payload, "idempotency_key": "api-evt-bad", "extra_field": "nope"},
    )
    assert bad_meta.status_code == 422
    assert bad_meta.json()["error_code"] == "VALIDATION_ERROR"

    # Invalid shipment returns 404
    bad_shp = client.post(
        "/api/v1/events",
        json={
            **evt_payload,
            "shipment_id": "SHP-UNKNOWN",
            "idempotency_key": "api-evt-missing-shp",
        },
    )
    assert bad_shp.status_code == 404

    # Unknown agent returns 422
    unknown_agent = client.get("/api/v1/agents/rogue_agent/events")
    assert unknown_agent.status_code == 422

    # GET by event_id, shipment_id, agent_name, and event deliveries
    assert client.get(f"/api/v1/events/{event_id}").status_code == 200
    assert client.get("/api/v1/shipments/SHP001/events").json()["count"] == 1
    assert client.get("/api/v1/agents/coordinator_agent/events").json()["count"] == 1
    deliveries_resp = client.get(f"/api/v1/events/{event_id}/deliveries")
    assert deliveries_resp.status_code == 200
    assert deliveries_resp.json()["count"] == 1
    assert deliveries_resp.json()["deliveries"][0]["recipient_agent"] == "coordinator_agent"

    # PATCH legacy event status transitions
    delivered = client.patch(f"/api/v1/events/{event_id}/status", json={"delivery_status": "delivered"})
    assert delivered.status_code == 200
    assert delivered.json()["delivery_status"] == "delivered"

    processed = client.patch(f"/api/v1/events/{event_id}/status", json={"delivery_status": "processed"})
    assert processed.status_code == 200
    assert processed.json()["delivery_status"] == "processed"

    # Cannot transition processed -> failed
    invalid_transition = client.patch(
        f"/api/v1/events/{event_id}/status",
        json={"delivery_status": "failed", "error_detail": "late failure"},
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["error_code"] == "INVALID_EVENT_STATE_TRANSITION"

    # Authenticated coordinator_agent cannot impersonate document_agent (403)
    app.dependency_overrides[get_authenticated_source_agent] = lambda: AgentName.COORDINATOR_AGENT
    spoofed = client.post(
        "/api/v1/events",
        json={
            **evt_payload,
            "source_agent": "document_agent",
            "idempotency_key": "api-evt-spoof-attempt",
        },
    )
    assert spoofed.status_code == 403
    assert spoofed.json()["error_code"] == "UNAUTHORIZED_AGENT_ACTION"
