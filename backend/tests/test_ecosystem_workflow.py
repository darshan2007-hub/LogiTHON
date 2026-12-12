"""End-to-end tests for LogiConnect Multi-Provider Logistics Ecosystem."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader
from app.data_loader import LogisticsDataLoader
from app.ecosystem import EcosystemService


def _auth(user_id: str, role: str) -> Dict[str, str]:
    token = create_signed_user_token(user_id=user_id, role=role)
    return {"Authorization": f"Bearer {token}"}


def _build_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("USER_AUTH_SECRET", "ecosystem-test-secret-0123456789abcdef")
    loader = LogisticsDataLoader(state_dir=tmp_path / "state")
    EcosystemService(data_loader=loader).seed_demo_state()
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def test_full_13_step_multi_provider_acceptance_workflow(tmp_path: Path, monkeypatch) -> None:
    client = _build_client(tmp_path, monkeypatch)

    # Step 1: Exporter registers a new provider check (unverified, no fake ratings) and creates a shipment
    reg_resp = client.post(
        "/api/v1/ecosystem/providers/register",
        json={
            "company_name": "Kaveri Bonded Cold Hub",
            "category": "warehouse",
            "location": "Salem",
            "country": "India",
            "services_offered": ["Bonded Storage", "Palletization"],
            "trade_lanes": ["Chennai - Rotterdam"],
            "supported_cargo_types": ["Spices"],
            "contact_name": "Arun Prasad",
            "contact_email": "ops@kaverihub.in",
        },
    )
    assert reg_resp.status_code == 201
    new_wh = reg_resp.json()
    assert new_wh["verification_status"] == "pending_verification"
    assert new_wh["rating"] is None
    assert new_wh["review_count"] == 0

    ship_resp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=_auth("USR-EXP-NEW", "exporter"),
        json={
            "shipment_id": "EXP-2026-9001",
            "shipment_name": "Erode Turmeric & Black Pepper Lot",
            "exporter_name": "Cauvery Spices MSME Exports",
            "origin": "Erode, Tamil Nadu",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Rotterdam, Netherlands",
            "destination_port": "Port of Rotterdam (NLRTM)",
            "cargo_name": "Organic Black Pepper",
            "cargo_type": "Spices",
            "hs_code": "0904.11",
            "gross_weight_kg": 15000,
            "container_type": "20ft Reefer",
            "required_service_date": "2026-07-01",
        },
    )
    assert ship_resp.status_code == 201
    assert ship_resp.json()["current_milestone"] == "SHIPMENT_CREATED"

    # Step 2: Exporter discovers multiple Freight Forwarders with Smart Matching
    ff_resp = client.get(
        "/api/v1/ecosystem/providers",
        params={"category": "freight_forwarder", "cargo_type": "Spices", "origin": "Chennai", "destination": "Rotterdam"},
    )
    assert ff_resp.status_code == 200
    forwarders = ff_resp.json()["providers"]
    assert len(forwarders) >= 3
    assert any(item["is_recommended"] for item in forwarders)

    # Step 3: Exporter sends quotation requests to 3 Freight Forwarders
    ff_ids = ["PRV-FF-A", "PRV-FF-B", "PRV-FF-C"]
    req_ids = {}
    for ff_id in ff_ids:
        r = client.post(
            "/api/v1/ecosystem/service-requests",
            headers=_auth("USR-EXP-NEW", "exporter"),
            json={
                "shipment_id": "EXP-2026-9001",
                "service_category": "freight_quotation",
                "provider_id": ff_id,
                "required_service_date": "2026-07-01",
                "additional_instructions": "Please quote door-to-port + ocean leg.",
            },
        )
        assert r.status_code == 201
        req_ids[ff_id] = r.json()["request_id"]

    # Step 4: Multiple Forwarders submit quotations (45,000 / 48,000 / 42,000)
    quotes = {}
    specs = [
        ("USR-FF-A", "PRV-FF-A", 45000, 23, "Direct MV Crest Horizon + VGM"),
        ("USR-FF-B", "PRV-FF-B", 48000, 21, "Priority Express Vessel"),
        ("USR-FF-C", "PRV-FF-C", 42000, 28, "Economy Feeder via Colombo"),
    ]
    for user_id, ff_id, cost, days, details in specs:
        q = client.post(
            "/api/v1/ecosystem/quotations",
            headers=_auth(user_id, "freight_forwarder"),
            json={
                "service_request_id": req_ids[ff_id],
                "currency": "INR",
                "total_cost": cost,
                "transit_time_days": days,
                "service_details": details,
                "included_charges": ["Origin THC", "VGM"],
                "excluded_charges": ["Customs Duty"],
                "validity_until": "2026-07-30",
            },
        )
        assert q.status_code == 201
        quotes[ff_id] = q.json()["quotation_id"]

    # Step 5: Exporter compares quotations and deliberately selects PRV-FF-A (45,000, not cheapest 42,000)
    comp = client.get(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/quotations",
        headers=_auth("USR-EXP-NEW", "exporter"),
    )
    assert comp.status_code == 200
    assert len(comp.json()["quotations"]) == 3

    acc = client.post(
        f"/api/v1/ecosystem/quotations/{quotes['PRV-FF-A']}/accept",
        headers=_auth("USR-EXP-NEW", "exporter"),
    )
    assert acc.status_code == 200
    assigned = acc.json()["assigned_providers"]
    assert assigned["freight_forwarder"]["provider_id"] == "PRV-FF-A"
    assert acc.json()["current_milestone"] == "QUOTATION_ACCEPTED"

    # Unselected forwarder receives notification & quotation history preserves UNSELECTED
    comp_after = client.get(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/quotations",
        headers=_auth("USR-EXP-NEW", "exporter"),
    ).json()
    statuses = {q["provider_id"]: q["status"] for q in comp_after["quotations"]}
    assert statuses["PRV-FF-A"] == "accepted"
    assert statuses["PRV-FF-B"] == "unselected"
    assert statuses["PRV-FF-C"] == "unselected"

    ov_ff_c = client.get("/api/v1/ecosystem/overview", headers=_auth("USR-FF-C", "freight_forwarder")).json()
    assert any(n["category"] == "quotation_unselected" and n["shipment_id"] == "EXP-2026-9001" for n in ov_ff_c["notifications"])

    # Step 6-8: Exporter assigns Customs Broker, Transporter, Shipping Line, and Warehouse
    for category, provider_id in [
        ("customs_broker", "PRV-CB-1"),
        ("transporter", "PRV-TR-1"),
        ("shipping_line", "PRV-SL-1"),
        ("warehouse", "PRV-WH-1"),
    ]:
        ar = client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-9001/assign",
            headers=_auth("USR-EXP-NEW", "exporter"),
            json={"category": category, "provider_id": provider_id},
        )
        assert ar.status_code == 200

    # Step 9-10: Private Document Isolation + Milestone-based Document Eligibility + Versioning
    # Premature Bill of Lading before VESSEL_LOADED must be blocked
    early_bl = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-SL-1", "shipping_line"),
        json={
            "document_type": "bill_of_lading",
            "file_name": "BL_EARLY.pdf",
            "file_size_bytes": 12000,
        },
    )
    assert early_bl.status_code == 400

    # Commercial Invoice eligible immediately & shared with Freight Forwarder + Customs Broker (NOT Transporter)
    inv_v1 = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-EXP-NEW", "exporter"),
        json={
            "document_type": "commercial_invoice",
            "file_name": "CI_9001_v1.pdf",
            "file_size_bytes": 24000,
            "summary": "Commercial Invoice v1",
        },
    )
    assert inv_v1.status_code == 201

    # Re-upload v2 supersedes v1
    inv_v2 = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-EXP-NEW", "exporter"),
        json={
            "document_type": "commercial_invoice",
            "file_name": "CI_9001_v2.pdf",
            "file_size_bytes": 25000,
            "summary": "Commercial Invoice v2 corrected HS",
        },
    )
    assert inv_v2.status_code == 201
    assert inv_v2.json()["version"] == 2

    cb_docs = client.get(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-CB-1", "customs_broker"),
    ).json()
    assert len(cb_docs) == 2
    assert {d["status"] for d in cb_docs} == {"UPLOADED", "SUPERSEDED"}

    # Transporter cannot see Commercial Invoice (private isolation)
    tr_docs = client.get(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-TR-1", "transporter"),
    ).json()
    assert len(tr_docs) == 0

    # Unassigned Freight Forwarder B gets 403 on shipment documents
    unauth_docs = client.get(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-FF-B", "freight_forwarder"),
    )
    assert unauth_docs.status_code == 403

    # Step 11: Authorized role milestone progression + Warehouse Operation
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-9001/milestones",
            headers=_auth("USR-TR-1", "transporter"),
            json={"stage": "CUSTOMS_CLEARED", "notes": "Unauthorized attempt"},
        ).status_code
        == 403
    )

    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-9001/milestones",
            headers=_auth("USR-WH-1", "warehouse"),
            json={"stage": "PORT_RECEIVED", "notes": "Received at Ennore CFS"},
        ).status_code
        == 200
    )

    wh_op = client.post(
        "/api/v1/ecosystem/warehouse/operations",
        headers=_auth("USR-WH-1", "warehouse"),
        json={
            "shipment_id": "EXP-2026-9001",
            "operation_type": "cargo_receiving",
            "bay_location": "Cold-Bay-B1",
            "packages_received": 300,
            "temperature_c": 16.0,
            "humidity_pct": 50.5,
            "storage_status": "in_storage",
            "remarks": "Moisture verified before stuffing.",
        },
    )
    assert wh_op.status_code == 201

    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-9001/milestones",
            headers=_auth("USR-CB-1", "customs_broker"),
            json={"stage": "CUSTOMS_CLEARED", "notes": "LEO granted on ICEGATE"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-9001/milestones",
            headers=_auth("USR-SL-1", "shipping_line"),
            json={"stage": "VESSEL_LOADED", "notes": "Loaded aboard MV Crest Horizon"},
        ).status_code
        == 200
    )

    # Now BILL_OF_LADING unlocks & carries external issuer notice
    bl_doc = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/documents",
        headers=_auth("USR-SL-1", "shipping_line"),
        json={
            "document_type": "bill_of_lading",
            "file_name": "BL_9001_HORIZON.pdf",
            "file_size_bytes": 42000,
        },
    )
    assert bl_doc.status_code == 201
    assert bl_doc.json()["requires_authorized_external_issuance"] is True

    # Step 12-13: Communication, Task Acknowledgement & Exporter Activity Overview
    msg_resp = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-9001/communications",
        headers=_auth("USR-EXP-NEW", "exporter"),
        json={
            "message_type": "task_assignment",
            "body": "Please confirm Bay-B1 handover receipt.",
            "target_provider_category": "warehouse",
            "task_title": "Confirm Warehouse Tally",
        },
    )
    assert msg_resp.status_code == 201
    msg_id = msg_resp.json()["message_id"]

    ack_resp = client.post(
        f"/api/v1/ecosystem/communications/{msg_id}/acknowledge",
        headers=_auth("USR-WH-1", "warehouse"),
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["acknowledged"] is True

    exporter_overview = client.get(
        "/api/v1/ecosystem/overview",
        headers=_auth("USR-EXP-NEW", "exporter"),
    ).json()
    assert len(exporter_overview["activity"]) >= 5
    assert any(n["category"] == "warehouse_operation" for n in exporter_overview["notifications"])
