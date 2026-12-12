"""End-to-end 16-step Air Cargo workflow tests (Chennai MAA -> Dubai DXB)."""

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
    monkeypatch.setenv("USER_AUTH_SECRET", "air-cargo-test-secret-0123456789abcdef")
    loader = LogisticsDataLoader(state_dir=tmp_path / "state")
    EcosystemService(data_loader=loader).seed_demo_state()
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def test_complete_16_step_air_cargo_chennai_to_dubai(tmp_path: Path, monkeypatch) -> None:
    client = _build_client(tmp_path, monkeypatch)

    # Verify Chennai (MAA) & Dubai (DXB) airports + MAA->DXB corridor exist
    ports = client.get("/api/v1/ports", params={"port_type": "air"}).json()["records"]
    assert any(p["port_code"] == "DXB" for p in ports)
    assert any(p["port_code"] == "MAA" for p in ports)

    # 1. Exporter creates an air freight shipment from Chennai to Dubai
    ship_resp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=_auth("USR-EXP-AIR", "exporter"),
        json={
            "shipment_id": "EXP-AIR-DXB-01",
            "transport_mode": "AIR_FREIGHT",
            "shipment_name": "Fresh Mangoes & Pharma Express (MAA -> DXB)",
            "exporter_name": "Deccan Perishables Exports",
            "origin": "Chennai, Tamil Nadu",
            "origin_port": "Chennai International Airport (MAA)",
            "destination": "Dubai, UAE",
            "destination_port": "Dubai International Air Cargo (DXB)",
            "cargo_name": "Cold-Chain Diagnostics & Perishables",
            "cargo_type": "Perishables",
            "hs_code": "0804.50",
            "packages_count": 40,
            "gross_weight_kg": 820.0,
            "chargeable_weight_kg": 960.0,
            "dimensions_cm": "80x60x60 cm per skid",
            "container_type": "Active Thermal Air ULD",
            "cargo_ready_date": "2026-07-09",
            "required_service_date": "2026-07-11",
            "shipper_details": "Deccan Perishables Exports, Chennai",
            "consignee_details": "Emirates Botanicals & Diagnostics Trading LLC, Dubai",
            "is_dangerous_goods": False,
            "special_handling": "Priority CoolCell tarmac transfer (2-8C)",
        },
    )
    assert ship_resp.status_code == 201
    created = ship_resp.json()
    assert created["transport_mode"] == "AIR_FREIGHT"
    assert created["current_milestone"] == "AIR_SHIPMENT_CREATED"
    assert created["chargeable_weight_kg"] == 960.0

    # Sea-only VGM/BOL must NOT appear in air shipment document eligibility
    elig_codes = {
        item["document_type"]
        for item in client.get(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents/eligibility",
            headers=_auth("USR-EXP-AIR", "exporter"),
        ).json()
    }
    assert "mawb" in elig_codes
    assert "bill_of_lading" not in elig_codes
    assert "vgm_declaration" not in elig_codes

    # 2. Exporter sends quotation requests to three freight forwarders
    req_ids = {}
    for ff_id in ("PRV-FF-A", "PRV-FF-B", "PRV-FF-C"):
        rq = client.post(
            "/api/v1/ecosystem/service-requests",
            headers=_auth("USR-EXP-AIR", "exporter"),
            json={
                "shipment_id": "EXP-AIR-DXB-01",
                "service_category": "freight_quotation",
                "provider_id": ff_id,
                "required_service_date": "2026-07-11",
                "additional_instructions": "Quote EK545 widebody + CoolCell ULD MAA->DXB.",
            },
        )
        assert rq.status_code == 201
        req_ids[ff_id] = rq.json()["request_id"]

    # 3. Three forwarders submit air freight quotations
    quotes = {}
    for user_id, ff_id, cost, days, airline in [
        ("USR-FF-A", "PRV-FF-A", 68500, 1, "Emirates SkyCargo"),
        ("USR-FF-B", "PRV-FF-B", 72000, 1, "Emirates SkyCargo Express"),
        ("USR-FF-C", "PRV-FF-C", 61000, 2, "Air India Cargo"),
    ]:
        qt = client.post(
            "/api/v1/ecosystem/quotations",
            headers=_auth(user_id, "freight_forwarder"),
            json={
                "service_request_id": req_ids[ff_id],
                "currency": "INR",
                "total_cost": cost,
                "transit_time_days": days,
                "service_details": f"Air Cargo {airline} MAA -> DXB",
                "included_charges": ["Air Freight", "Fuel Surcharge", "Screening Fee"],
                "excluded_charges": ["UAE Import Duty"],
                "validity_until": "2026-07-31",
                "airline_name": airline,
                "flight_routing": "MAA -> DXB Direct",
                "chargeable_weight_kg": 960.0,
                "rate_per_kg": 58.0,
                "fuel_surcharge": 6500.0,
                "security_surcharge": 2400.0,
            },
        )
        assert qt.status_code == 201
        assert qt.json()["airline_name"] == airline
        quotes[ff_id] = qt.json()["quotation_id"]

    # 4. Exporter compares quotations & selects primary forwarder (PRV-FF-A)
    acc = client.post(
        f"/api/v1/ecosystem/quotations/{quotes['PRV-FF-A']}/accept",
        headers=_auth("USR-EXP-AIR", "exporter"),
    )
    assert acc.status_code == 200
    assert acc.json()["current_milestone"] == "AIR_QUOTATION_ACCEPTED"

    # Assign air logistics partners (Transporter, Ground Handler, Customs Broker, Destination Agent, Importer)
    for cat, pid in [
        ("transporter", "PRV-TR-1"),
        ("ground_handler", "PRV-GH-1"),
        ("customs_broker", "PRV-CB-1"),
        ("destination_agent", "PRV-DA-1"),
        ("importer", "PRV-IM-1"),
    ]:
        ar = client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/assign",
            headers=_auth("USR-EXP-AIR", "exporter"),
            json={"category": cat, "provider_id": pid},
        )
        assert ar.status_code == 200

    # 5 & 6. Forwarder coordinates airline booking -> Airline confirms booking
    abk = client.post(
        "/api/v1/ecosystem/air-bookings",
        headers=_auth("USR-FF-A", "freight_forwarder"),
        json={
            "shipment_id": "EXP-AIR-DXB-01",
            "airline_provider_id": "PRV-AL-1",
            "flight_number": "EK-545",
            "departure_airport": "Chennai International Airport (MAA)",
            "arrival_airport": "Dubai International Air Cargo (DXB)",
            "scheduled_departure": "2026-07-10 04:15 IST",
            "scheduled_arrival": "2026-07-10 07:05 GST",
            "space_status": "requested",
        },
    )
    assert abk.status_code == 201
    booking_id = abk.json()["air_booking_id"]
    assert abk.json()["tracking_provenance"] == "manual_milestone"

    # Airline confirms space & assigns AWB/MAWB
    conf = client.post(
        f"/api/v1/ecosystem/air-bookings/{booking_id}",
        headers=_auth("USR-AL-1", "airline"),
        json={
            "space_status": "confirmed",
            "booking_status": "confirmed",
            "awb_number": "176-88401922",
            "mawb_number": "176-88401922",
            "remarks": "Confirmed maindeck cold-chain slot on EK-545.",
        },
    )
    assert conf.status_code == 200
    assert conf.json()["space_status"] == "confirmed"

    # 7. Transporter collects cargo
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/milestones",
            headers=_auth("USR-TR-1", "transporter"),
            json={"stage": "CARGO_PICKED_UP", "notes": "Collected 40 cold boxes from exporter."},
        ).status_code
        == 200
    )

    # 8. Airport cargo terminal / ground handler records cargo acceptance & security screening
    gh1 = client.post(
        "/api/v1/ecosystem/ground-handling",
        headers=_auth("USR-GH-1", "ground_handler"),
        json={
            "shipment_id": "EXP-AIR-DXB-01",
            "operation_type": "cargo_acceptance",
            "terminal_location": "AAICLAS MAA Export Shed 2",
            "packages_accepted": 40,
            "security_screening_status": "pending",
            "remarks": "Accepted into cold room pending X-ray.",
        },
    )
    assert gh1.status_code == 201

    gh2 = client.post(
        "/api/v1/ecosystem/ground-handling",
        headers=_auth("USR-GH-1", "ground_handler"),
        json={
            "shipment_id": "EXP-AIR-DXB-01",
            "operation_type": "security_screening",
            "terminal_location": "AAICLAS MAA X-Ray Bay 4",
            "packages_accepted": 40,
            "security_screening_status": "cleared",
            "screening_method": "Dual-View X-Ray & ETD",
            "remarks": "SPX security cleared.",
        },
    )
    assert gh2.status_code == 201

    # 9. Customs broker completes export customs clearance & uploads LEO
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/milestones",
            headers=_auth("USR-CB-1", "customs_broker"),
            json={"stage": "EXPORT_CUSTOMS_CLEARED", "notes": "ICEGATE Air Shipping Bill & LEO granted."},
        ).status_code
        == 200
    )
    leo = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents",
        headers=_auth("USR-CB-1", "customs_broker"),
        json={
            "document_type": "let_export_order",
            "file_name": "LEO_MAA_AIR_2026.pdf",
            "file_size_bytes": 18200,
        },
    )
    assert leo.status_code == 201

    # Carriage acceptance + MAWB & optional HAWB upload (role-enforced)
    assert (
        client.post(
            "/api/v1/ecosystem/ground-handling",
            headers=_auth("USR-AL-1", "airline"),
            json={
                "shipment_id": "EXP-AIR-DXB-01",
                "operation_type": "carriage_acceptance",
                "terminal_location": "MAA Emirates Ramp Desk",
                "packages_accepted": 40,
                "uld_number": "RKN-5012EK",
                "remarks": "Accepted for carriage on EK-545.",
            },
        ).status_code
        == 201
    )

    # Exporter cannot issue official MAWB (403)
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents",
            headers=_auth("USR-EXP-AIR", "exporter"),
            json={
                "document_type": "mawb",
                "file_name": "UNAUTHORIZED_MAWB.pdf",
                "file_size_bytes": 15000,
            },
        ).status_code
        == 403
    )

    # 10 & 11. Airline issues MAWB, Forwarder issues optional HAWB, Handler/Airline records cargo loading
    mawb = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents",
        headers=_auth("USR-AL-1", "airline"),
        json={
            "document_type": "mawb",
            "file_name": "MAWB_176_88401922.pdf",
            "file_size_bytes": 32400,
            "summary": "MAWB 176-88401922 issued by Emirates SkyCargo.",
        },
    )
    assert mawb.status_code == 201
    assert mawb.json()["requires_authorized_external_issuance"] is True

    hawb = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents",
        headers=_auth("USR-FF-A", "freight_forwarder"),
        json={
            "document_type": "hawb",
            "file_name": "HAWB_NB_0429.pdf",
            "file_size_bytes": 24100,
            "summary": "Optional consolidator HAWB issued by NordicBridge Logistics.",
        },
    )
    assert hawb.status_code == 201

    assert (
        client.post(
            "/api/v1/ecosystem/ground-handling",
            headers=_auth("USR-GH-1", "ground_handler"),
            json={
                "shipment_id": "EXP-AIR-DXB-01",
                "operation_type": "cargo_loading",
                "terminal_location": "MAA Stand 14",
                "packages_accepted": 40,
                "uld_number": "RKN-5012EK",
                "remarks": "ULD loaded onto EK-545 aft hold.",
            },
        ).status_code
        == 201
    )

    # 12 & 13. Flight departure & destination arrival recorded
    assert (
        client.post(
            f"/api/v1/ecosystem/air-bookings/{booking_id}",
            headers=_auth("USR-AL-1", "airline"),
            json={"booking_status": "departed", "actual_departure": "2026-07-10 04:22 IST"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/ecosystem/air-bookings/{booking_id}",
            headers=_auth("USR-AL-1", "airline"),
            json={"booking_status": "arrived", "actual_arrival": "2026-07-10 07:02 GST"},
        ).status_code
        == 200
    )

    # 14 & 15. Destination cargo receiving, import clearance, cargo release, and final delivery + POD
    assert (
        client.post(
            "/api/v1/ecosystem/ground-handling",
            headers=_auth("USR-DA-1", "destination_agent"),
            json={
                "shipment_id": "EXP-AIR-DXB-01",
                "operation_type": "destination_receiving",
                "terminal_location": "DXB Emirates SkyCargo Mega Terminal",
                "packages_accepted": 40,
                "remarks": "Received off EK-545 at DXB.",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/milestones",
            headers=_auth("USR-CB-1", "customs_broker"),
            json={"stage": "IMPORT_CUSTOMS_CLEARED", "notes": "Dubai Customs Mirsal-2 cleared."},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/ecosystem/ground-handling",
            headers=_auth("USR-DA-1", "destination_agent"),
            json={
                "shipment_id": "EXP-AIR-DXB-01",
                "operation_type": "cargo_release",
                "terminal_location": "DXB Release Bay 7",
                "packages_accepted": 40,
                "remarks": "Released to consignee / local delivery fleet.",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/milestones",
            headers=_auth("USR-DA-1", "destination_agent"),
            json={"stage": "OUT_FOR_DELIVERY", "notes": "Dispatched to consignee in Dubai."},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/milestones",
            headers=_auth("USR-DA-1", "destination_agent"),
            json={"stage": "DELIVERED", "notes": "Signed by Emirates Botanicals receiving desk."},
        ).status_code
        == 200
    )
    pod = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-DXB-01/documents",
        headers=_auth("USR-DA-1", "destination_agent"),
        json={
            "document_type": "proof_of_delivery",
            "file_name": "POD_DXB_01.pdf",
            "file_size_bytes": 19500,
        },
    )
    assert pod.status_code == 201

    # 16. Exporter views the complete air cargo timeline, notifications, bookings & terminal logs
    overview = client.get(
        "/api/v1/ecosystem/overview",
        headers=_auth("USR-EXP-AIR", "exporter"),
    ).json()
    target_shp = next(s for s in overview["shipments"] if s["shipment_id"] == "EXP-AIR-DXB-01")
    stages_seen = {m["stage"] for m in target_shp["milestone_history"]}
    assert {
        "AIR_SHIPMENT_CREATED",
        "AIR_BOOKING_CONFIRMED",
        "AIRPORT_CARGO_RECEIVED",
        "SECURITY_SCREENING_COMPLETED",
        "EXPORT_CUSTOMS_CLEARED",
        "CARGO_LOADED",
        "FLIGHT_DEPARTED",
        "FLIGHT_ARRIVED",
        "IMPORT_CUSTOMS_CLEARED",
        "CARGO_RELEASED",
        "DELIVERED",
    }.issubset(stages_seen)
    assert len(overview["air_bookings"]) == 1
    assert len(overview["ground_handling_operations"]) == 6
    assert any(n["category"] == "air_booking_updated" for n in overview["notifications"])
