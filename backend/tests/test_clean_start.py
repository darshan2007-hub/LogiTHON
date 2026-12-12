"""Verification tests for LogiConnect clean-start empty state and real multi-role onboarding."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader
from app.data_loader import LogisticsDataLoader
from app.workflow_analytics import HistoryAnalyticsRequest, compute_history_analytics


def _make_clean_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("USER_AUTH_SECRET", "clean-start-test-secret-0123456789abc")
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def test_clean_start_has_zero_demo_records(tmp_path: Path, monkeypatch) -> None:
    client = _make_clean_client(tmp_path, monkeypatch)

    # Provider directory starts completely empty
    dir_resp = client.get("/api/v1/ecosystem/providers")
    assert dir_resp.status_code == 200
    body = dir_resp.json()
    assert body["total"] == 0
    assert body["providers"] == []

    # Historical analytics starts empty with no fabricated shipments
    analytics = compute_history_analytics(HistoryAnalyticsRequest(mode="multi_year", yearSpan=10))
    assert analytics["kpis"]["completedShipments"] == 0
    assert analytics["timeSeries"] == []
    assert analytics["shipments"] == []
    assert analytics["workflowAnalysis"]["shipmentId"] == ""


def test_clean_registration_login_and_end_to_end_collaboration(tmp_path: Path, monkeypatch) -> None:
    client = _make_clean_client(tmp_path, monkeypatch)

    # 1. Register genuine stakeholders across roles
    exp_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Meera Krishnan",
            "email": "meera@malabarspices.in",
            "password": "StrongPassword123!",
            "company": "Malabar Organic Exports Pvt Ltd",
            "role": "exporter",
            "location": "Kochi",
            "country": "India",
        },
    )
    assert exp_reg.status_code == 201
    exp_data = exp_reg.json()
    exp_token = exp_data["token"]
    assert exp_token
    assert exp_data["provider"] is None

    ff_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Suresh Menon",
            "email": "suresh@keralacargolines.in",
            "password": "StrongPassword123!",
            "company": "Kerala Global Freight Forwarders",
            "role": "freight_forwarder",
            "location": "Kochi",
            "country": "India",
            "trade_lanes": ["Cochin - Hamburg"],
            "supported_cargo_types": ["Spices"],
        },
    )
    assert ff_reg.status_code == 201
    ff_data = ff_reg.json()
    ff_id = ff_data["provider"]["provider_id"]
    assert ff_data["provider"]["verification_status"] == "pending_verification"
    assert ff_data["provider"]["rating"] is None
    assert ff_data["provider"]["review_count"] == 0

    cb_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Lakshmi Nair",
            "email": "lakshmi@cochincustoms.in",
            "password": "StrongPassword123!",
            "company": "Cochin Harbor Customs Advisory",
            "role": "customs_broker",
            "location": "Kochi",
        },
    )
    assert cb_reg.status_code == 201

    tr_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Arun Joseph",
            "email": "arun@travancorefleet.in",
            "password": "StrongPassword123!",
            "company": "Travancore Port Haulage",
            "role": "transporter",
            "location": "Kochi",
        },
    )
    assert tr_reg.status_code == 201

    al_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Capt. Tariq",
            "email": "tariq@arabianaircargo.ae",
            "password": "StrongPassword123!",
            "company": "Arabian Gulf Air Cargo",
            "role": "airline",
            "location": "Dubai",
            "country": "UAE",
        },
    )
    assert al_reg.status_code == 201

    # Reject bad password on login & verify genuine login
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "meera@malabarspices.in", "password": "wrong"},
    )
    assert bad_login.status_code == 403

    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "meera@malabarspices.in", "password": "StrongPassword123!"},
    )
    assert good_login.status_code == 200
    exp_headers: Dict[str, str] = {"Authorization": f"Bearer {good_login.json()['token']}"}
    ff_headers: Dict[str, str] = {"Authorization": f"Bearer {ff_data['token']}"}

    # Newly registered exporter overview starts completely empty
    empty_ov = client.get("/api/v1/ecosystem/overview", headers=exp_headers).json()
    assert empty_ov["shipments"] == []
    assert empty_ov["service_requests"] == []
    assert empty_ov["quotations"] == []
    assert empty_ov["documents"] == []
    assert empty_ov["notifications"] == []
    assert empty_ov["activity"] == []

    # Directory shows exactly the 4 registered non-exporter providers
    dir_after = client.get("/api/v1/ecosystem/providers").json()
    assert dir_after["total"] == 4

    # 2. Create Shipment -> Request Quotation -> Submit Quotation -> Accept -> Upload Doc -> Milestone
    shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_headers,
        json={
            "shipment_id": "EXP-REAL-001",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Kochi Black Pepper Lot",
            "exporter_name": "Malabar Organic Exports Pvt Ltd",
            "origin": "Kochi, Kerala",
            "origin_port": "Cochin Port (INCOK)",
            "destination": "Hamburg, Germany",
            "destination_port": "Port of Hamburg (DEHAM)",
            "cargo_name": "Organic Black Pepper",
            "cargo_type": "Spices",
            "gross_weight_kg": 14000,
            "required_service_date": "2026-08-01",
        },
    )
    assert shp.status_code == 201

    req_resp = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=exp_headers,
        json={
            "shipment_id": "EXP-REAL-001",
            "service_category": "freight_quotation",
            "provider_id": ff_id,
            "required_service_date": "2026-08-01",
        },
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["request_id"]

    # Forwarder sees notification & submits quotation
    ff_ov = client.get("/api/v1/ecosystem/overview", headers=ff_headers).json()
    assert len(ff_ov["notifications"]) >= 1
    assert len(ff_ov["service_requests"]) == 1

    qt_resp = client.post(
        "/api/v1/ecosystem/quotations",
        headers=ff_headers,
        json={
            "service_request_id": req_id,
            "currency": "INR",
            "total_cost": 46500,
            "transit_time_days": 22,
            "service_details": "Direct Cochin -> Hamburg FCL service",
            "validity_until": "2026-08-31",
        },
    )
    assert qt_resp.status_code == 201
    qt_id = qt_resp.json()["quotation_id"]

    acc_resp = client.post(
        f"/api/v1/ecosystem/quotations/{qt_id}/accept",
        headers=exp_headers,
    )
    assert acc_resp.status_code == 200
    assert acc_resp.json()["assigned_providers"]["freight_forwarder"]["provider_id"] == ff_id

    doc_resp = client.post(
        "/api/v1/ecosystem/shipments/EXP-REAL-001/documents",
        headers=exp_headers,
        json={
            "document_type": "commercial_invoice",
            "file_name": "CI_Kochi_Pepper.pdf",
            "file_size_bytes": 102400,
            "summary": "Commercial invoice for EXP-REAL-001",
        },
    )
    assert doc_resp.status_code == 201

    ms_resp = client.post(
        "/api/v1/ecosystem/shipments/EXP-REAL-001/milestones",
        headers=ff_headers,
        json={"stage": "BOOKING_CONFIRMED", "notes": "Carrier slot confirmed."},
    )
    assert ms_resp.status_code == 200
    assert ms_resp.json()["current_milestone"] == "BOOKING_CONFIRMED"
