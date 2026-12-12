"""End-to-end acceptance tests for Sea Freight & Air Cargo Recommendation, Availability,
Quotation, Booking Confirmation, Transporter Selection, Vehicle Submission, Confirmation,
and Role-Isolated Clickable Vehicle Tracking."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader
from app.data_loader import LogisticsDataLoader


def _build_clean_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("USER_AUTH_SECRET", "rec-tracking-test-secret-0123456789")
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def _register(client: TestClient, payload: dict) -> tuple[Dict[str, str], dict]:
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    return headers, data


def test_sea_freight_full_recommendation_to_vehicle_tracking_workflow(
    tmp_path: Path, monkeypatch
) -> None:
    client = _build_clean_client(tmp_path, monkeypatch)

    # Clean start: directory starts empty
    assert client.get("/api/v1/ecosystem/providers").json()["total"] == 0

    # Register Exporter + 2 Sea Forwarders + 1 Air-only Forwarder + 2 Transporters
    exp_hdr, _ = _register(
        client,
        {
            "name": "Meera Natarajan",
            "email": "exp@coromandel.in",
            "password": "Password123",
            "company": "Coromandel Botanicals Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
        },
    )
    ff1_hdr, ff1 = _register(
        client,
        {
            "name": "Arjun Verma",
            "email": "ops@bluewave.in",
            "password": "Password123",
            "company": "BlueWave Marine Forwarders",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["SEA_FREIGHT"],
            "trade_lanes": ["Chennai - Rotterdam"],
            "supported_cargo_types": ["Spices", "General Cargo"],
        },
    )
    ff2_hdr, ff2 = _register(
        client,
        {
            "name": "Kavita Rao",
            "email": "quotes@atlassea.in",
            "password": "Password123",
            "company": "Atlas SeaBridge Logistics",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["SEA_FREIGHT", "AIR_FREIGHT"],
            "trade_lanes": ["Chennai - Rotterdam", "Chennai - Hamburg"],
            "supported_cargo_types": ["Spices"],
        },
    )
    _, ff_air = _register(
        client,
        {
            "name": "Rohan Kapoor",
            "email": "air@skyonly.in",
            "password": "Password123",
            "company": "SkyOnly Air Express",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["AIR_FREIGHT"],
            "trade_lanes": ["Chennai - Dubai"],
            "supported_cargo_types": ["Spices"],
        },
    )
    tr_heavy_hdr, tr_heavy = _register(
        client,
        {
            "name": "Suresh Mani",
            "email": "fleet@deccanheavy.in",
            "password": "Password123",
            "company": "Deccan Heavy Haulage",
            "role": "transporter",
            "location": "Chennai",
            "country": "India",
            "supported_cargo_types": ["Spices", "General Cargo"],
            "available_vehicle_types": ["40ft Container Truck", "20ft Reefer Trailer"],
            "max_vehicle_capacity_kg": 24000,
            "is_available": True,
        },
    )
    _, tr_light = _register(
        client,
        {
            "name": "Vikas Mini",
            "email": "mini@localvan.in",
            "password": "Password123",
            "company": "Metro Light Vans",
            "role": "transporter",
            "location": "Chennai",
            "country": "India",
            "available_vehicle_types": ["Light Van"],
            "max_vehicle_capacity_kg": 2500,
            "is_available": True,
        },
    )

    # Verify newly registered providers never carry invented ratings
    assert ff1["provider"]["rating"] is None
    assert ff1["provider"]["rating_source"] == "none"

    # Exporter creates a 15,000 kg SEA_FREIGHT shipment
    shp_resp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_hdr,
        json={
            "shipment_id": "EXP-SEA-2026-01",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Erode Organic Pepper FCL",
            "origin": "Erode, Tamil Nadu",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Rotterdam, Netherlands",
            "destination_port": "Port of Rotterdam (NLRTM)",
            "cargo_name": "Black Pepper Whole",
            "cargo_type": "Spices",
            "hs_code": "0904.11",
            "packages_count": 240,
            "gross_weight_kg": 15000,
            "container_type": "20ft Reefer",
            "service_mode_detail": "FCL",
            "container_quantity": 1,
            "cargo_ready_date": "2026-08-05",
            "required_service_date": "2026-08-12",
            "preferred_vessel_date": "2026-08-10",
            "additional_instructions": "Maintain reefer humidity vents closed.",
        },
    )
    assert shp_resp.status_code == 201, shp_resp.text
    assert shp_resp.json()["quotation_status"] == "pending"
    assert shp_resp.json()["carrier_booking_status"] == "pending"
    assert shp_resp.json()["transport_assignment_status"] == "pending"

    # Forwarder Recommendation: strictly filters out Air-only forwarders for SEA_FREIGHT
    rec_resp = client.get(
        "/api/v1/ecosystem/providers",
        params={
            "category": "freight_forwarder",
            "transport_mode": "SEA_FREIGHT",
            "cargo_type": "Spices",
            "origin": "Chennai",
            "destination": "Rotterdam",
        },
    )
    assert rec_resp.status_code == 200
    rec_ids = [item["provider"]["provider_id"] for item in rec_resp.json()["providers"]]
    assert ff1["provider"]["provider_id"] in rec_ids
    assert ff2["provider"]["provider_id"] in rec_ids
    assert ff_air["provider"]["provider_id"] not in rec_ids

    # Mode mismatch guard on service-requests
    bad_rfq = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=exp_hdr,
        json={
            "shipment_id": "EXP-SEA-2026-01",
            "service_category": "freight_quotation",
            "provider_id": ff_air["provider"]["provider_id"],
            "required_service_date": "2026-08-12",
            "additional_instructions": "Invalid sea RFQ to air-only forwarder",
        },
    )
    assert bad_rfq.status_code == 400

    # Exporter sends RFQs to both Sea Forwarders
    rfq1 = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=exp_hdr,
        json={
            "shipment_id": "EXP-SEA-2026-01",
            "service_category": "freight_quotation",
            "provider_id": ff1["provider"]["provider_id"],
            "required_service_date": "2026-08-12",
            "additional_instructions": "Quote port-to-port + origin drayage.",
        },
    ).json()
    rfq2 = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=exp_hdr,
        json={
            "shipment_id": "EXP-SEA-2026-01",
            "service_category": "freight_quotation",
            "provider_id": ff2["provider"]["provider_id"],
            "required_service_date": "2026-08-12",
            "additional_instructions": "Quote direct MV sailing.",
        },
    ).json()

    # Forwarders submit itemized quotations & FF1 revises its estimate
    q1 = client.post(
        "/api/v1/ecosystem/quotations",
        headers=ff1_hdr,
        json={
            "service_request_id": rfq1["request_id"],
            "currency": "INR",
            "freight_charges": 38000,
            "transport_charges": 8000,
            "handling_charges": 4000,
            "customs_charges": 2500,
            "other_charges": 500,
            "total_cost": 53000,
            "transit_time_days": 24,
            "carrier_or_shipping_line": "MSC",
            "vessel_or_flight_info": "MV Baltic Trader / V-204E",
            "service_details": "MSC Weekly Loop INMAA -> NLRTM",
            "included_charges": ["Origin THC", "Drayage", "Seal"],
            "excluded_charges": ["Destination Demurrage"],
            "validity_until": "2026-08-30",
            "is_estimate": True,
        },
    )
    assert q1.status_code == 201, q1.text
    q1_id = q1.json()["quotation_id"]

    rev1 = client.post(
        f"/api/v1/ecosystem/quotations/{q1_id}/revise",
        headers=ff1_hdr,
        json={"total_cost": 50000, "freight_charges": 35000, "revision_note": "Adjusted THC"},
    )
    assert rev1.status_code == 200
    assert rev1.json()["revision_number"] == 2
    assert rev1.json()["status"] == "revised"

    q2 = client.post(
        "/api/v1/ecosystem/quotations",
        headers=ff2_hdr,
        json={
            "service_request_id": rfq2["request_id"],
            "currency": "INR",
            "freight_charges": 41000,
            "transport_charges": 9500,
            "handling_charges": 3500,
            "total_cost": 54000,
            "transit_time_days": 20,
            "carrier_or_shipping_line": "Maersk Line",
            "vessel_or_flight_info": "Maersk Sentosa / 618W",
            "service_details": "Express Direct Reefer Sailing",
            "included_charges": ["Reefer Plug-in", "Origin THC", "VGM"],
            "excluded_charges": ["Customs Duty"],
            "validity_until": "2026-08-30",
        },
    ).json()

    # Exporter rejects nothing yet, compares both and deliberately selects higher-cost faster FF2 (not cheapest)
    acc = client.post(f"/api/v1/ecosystem/quotations/{q2['quotation_id']}/accept", headers=exp_hdr)
    assert acc.status_code == 200
    assert acc.json()["quotation_status"] == "accepted"
    assert acc.json()["carrier_booking_status"] == "pending"
    assert acc.json()["assigned_providers"]["freight_forwarder"]["provider_id"] == ff2["provider"]["provider_id"]

    # FF2 checks Sea Carrier Schedules -> honest non-live banner + logs Manual Availability Check
    sched = client.get("/api/v1/ecosystem/shipments/EXP-SEA-2026-01/carrier-schedules", headers=ff2_hdr)
    assert sched.status_code == 200
    assert sched.json()["live_integration_available"] is False

    avail = client.post(
        "/api/v1/ecosystem/shipments/EXP-SEA-2026-01/availability",
        headers=ff2_hdr,
        json={
            "mode": "SEA_FREIGHT",
            "carrier_name": "Maersk Line",
            "vessel_or_flight_name": "Maersk Sentosa",
            "voyage_or_flight_number": "618W",
            "origin_port": "Chennai Port (INMAA)",
            "destination_port": "Port of Rotterdam (NLRTM)",
            "estimated_departure": "2026-08-10",
            "estimated_arrival": "2026-08-30",
            "space_or_container_availability": "2 x 20ft Reefer units confirmed available",
            "estimated_freight_charges": 41000,
            "source": "manual_entry",
        },
    )
    assert avail.status_code == 201
    assert avail.json()["source_label"] == "Manually entered (Unverified)"

    # FF2 checks Transporter Recommendations with weight_kg=15000 -> light van excluded, heavy haulage included
    tr_rec = client.get(
        "/api/v1/ecosystem/providers",
        params={"category": "transporter", "weight_kg": 15000, "origin": "Chennai"},
    )
    assert tr_rec.status_code == 200
    tr_ids = [item["provider"]["provider_id"] for item in tr_rec.json()["providers"]]
    assert tr_heavy["provider"]["provider_id"] in tr_ids
    assert tr_light["provider"]["provider_id"] not in tr_ids

    # FF2 sends transport request -> TR-HEAVY indicates available + submits transport quote -> FF2 accepts
    tr_req = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=ff2_hdr,
        json={
            "shipment_id": "EXP-SEA-2026-01",
            "service_category": "cargo_transportation",
            "provider_id": tr_heavy["provider"]["provider_id"],
            "required_service_date": "2026-08-05",
            "additional_instructions": "Factory pickup Erode to Chennai ICTT.",
        },
    ).json()

    resp_tr = client.post(
        f"/api/v1/ecosystem/service-requests/{tr_req['request_id']}/respond",
        headers=tr_heavy_hdr,
        json={"action": "accept", "available": True, "availability_note": "40ft trailer free on Aug 5"},
    )
    assert resp_tr.status_code == 200
    assert client.get("/api/v1/ecosystem/shipments", headers=exp_hdr).json()[0]["assigned_providers"].get("transporter") is None

    tr_q = client.post(
        "/api/v1/ecosystem/quotations",
        headers=tr_heavy_hdr,
        json={
            "service_request_id": tr_req["request_id"],
            "currency": "INR",
            "transport_charges": 9200,
            "total_cost": 9200,
            "transit_time_days": 1,
            "service_details": "Direct Reefer GenSet Drayage Erode -> INMAA",
            "validity_until": "2026-08-15",
        },
    )
    assert tr_q.status_code == 201
    assert tr_q.json()["quotation_type"] == "transporter"

    acc_tr = client.post(
        f"/api/v1/ecosystem/quotations/{tr_q.json()['quotation_id']}/accept",
        headers=ff2_hdr,
    )
    assert acc_tr.status_code == 200
    assert acc_tr.json()["transport_assignment_status"] == "accepted"
    assert acc_tr.json()["assigned_providers"]["transporter"]["provider_id"] == tr_heavy["provider"]["provider_id"]

    # FF2 confirms Sea Carrier Booking
    cb = client.post(
        "/api/v1/ecosystem/shipments/EXP-SEA-2026-01/carrier-booking",
        headers=ff2_hdr,
        json={
            "mode": "SEA_FREIGHT",
            "carrier_name": "Maersk Line",
            "booking_reference": "MSK-994012",
            "vessel_or_flight_name": "Maersk Sentosa",
            "voyage_or_flight_number": "618W",
            "origin_port": "Chennai Port (INMAA)",
            "destination_port": "Port of Rotterdam (NLRTM)",
            "scheduled_departure": "2026-08-10",
            "scheduled_arrival": "2026-08-30",
            "container_or_space_details": "1 x 20ft Reefer MSKU-441920-0",
            "booking_status": "confirmed",
        },
    )
    assert cb.status_code == 201
    assert client.get("/api/v1/ecosystem/shipments", headers=exp_hdr).json()[0]["carrier_booking_status"] == "confirmed"

    # Transporter submits Vehicle Details -> hidden from Exporter until Forwarder confirms & shares
    veh = client.post(
        "/api/v1/ecosystem/shipments/EXP-SEA-2026-01/vehicle",
        headers=tr_heavy_hdr,
        json={
            "vehicle_number": "TN-09-TR-4488",
            "vehicle_type": "20ft Reefer Trailer",
            "vehicle_capacity": "24,000 kg",
            "driver_name": "Karthik Raj",
            "driver_contact": "+91 98400 11223",
            "pickup_location": "Erode Spice Yard",
            "delivery_destination": "Chennai Port Gate 4 (INMAA)",
            "expected_departure_time": "2026-08-05 06:00",
            "expected_arrival_time": "2026-08-05 16:00",
            "gps_available": False,
        },
    )
    assert veh.status_code == 201, veh.text
    assert veh.json()["confirmation_status"] == "pending_confirmation"
    assert veh.json()["shared_with_exporter"] is False

    # Exporter CANNOT see unconfirmed vehicle in overview or tracking endpoint
    exp_ov_before = client.get("/api/v1/ecosystem/overview", headers=exp_hdr).json()
    assert len(exp_ov_before["vehicles"]) == 0
    exp_track_blocked = client.get("/api/v1/ecosystem/vehicles/TN-09-TR-4488/tracking", headers=exp_hdr)
    assert exp_track_blocked.status_code == 403

    # Forwarder confirms & shares vehicle with Exporter
    conf_v = client.post(
        "/api/v1/ecosystem/shipments/EXP-SEA-2026-01/vehicle/confirm",
        headers=ff2_hdr,
        json={"confirmed": True, "share_with_exporter": True, "notes": "Gate pass verified"},
    )
    assert conf_v.status_code == 200
    assert conf_v.json()["confirmation_status"] == "confirmed"
    assert conf_v.json()["shared_with_exporter"] is True

    # Transporter records honest manual tracking checkpoints
    for st, loc in [
        ("cargo_picked_up", "Erode Spice Yard"),
        ("reached_port_or_airport", "Chennai Port Gate 4 (INMAA)"),
        ("delivered", "Chennai Port Reefer Yard Slot 12"),
    ]:
        ev = client.post(
            "/api/v1/ecosystem/shipments/EXP-SEA-2026-01/vehicle/tracking",
            headers=tr_heavy_hdr,
            json={"status": st, "location": loc, "note": f"Authorized checkpoint: {st}", "source": "manual_update"},
        )
        assert ev.status_code == 201

    # Exporter now sees vehicle in overview & clicks vehicle number -> /vehicles/{vehicle_number}/tracking
    exp_ov_after = client.get("/api/v1/ecosystem/overview", headers=exp_hdr).json()
    assert len(exp_ov_after["vehicles"]) == 1
    assert exp_ov_after["vehicles"][0]["vehicle_number"] == "TN-09-TR-4488"

    track_view = client.get("/api/v1/ecosystem/vehicles/TN-09-TR-4488/tracking", headers=exp_hdr)
    assert track_view.status_code == 200
    tv = track_view.json()
    assert tv["live_gps_available"] is False
    assert "unavailable" in tv["tracking_status_banner"].lower()
    assert len(tv["events"]) == 3
    assert tv["vehicle"]["driver_name"] == "Karthik Raj"

    # Exporter submits real review -> provider rating & review_count update cleanly
    rev_resp = client.post(
        f"/api/v1/ecosystem/providers/{tr_heavy['provider']['provider_id']}/reviews",
        headers=exp_hdr,
        json={"rating": 5.0, "comment": "On-time port gate handover.", "shipment_id": "EXP-SEA-2026-01", "source": "platform"},
    )
    assert rev_resp.status_code == 201
    assert rev_resp.json()["rating"] == 5.0
    assert rev_resp.json()["rating_source"] == "platform"
    assert rev_resp.json()["completed_jobs_count"] == 1


def test_air_cargo_full_recommendation_to_vehicle_tracking_and_duplicate_vehicle_guard(
    tmp_path: Path, monkeypatch
) -> None:
    client = _build_clean_client(tmp_path, monkeypatch)

    exp_hdr, _ = _register(
        client,
        {
            "name": "Priya Menon",
            "email": "air@keraladiag.in",
            "password": "Password123",
            "company": "Kerala Cold Diagnostics",
            "role": "exporter",
            "location": "Chennai",
        },
    )
    _, ff_sea_only = _register(
        client,
        {
            "name": "Ocean Only",
            "email": "sea@oceanonly.in",
            "password": "Password123",
            "company": "OceanOnly Lines",
            "role": "freight_forwarder",
            "location": "Chennai",
            "supported_modes": ["SEA_FREIGHT"],
            "trade_lanes": ["Chennai - Dubai"],
        },
    )
    ff_air_hdr, ff_air = _register(
        client,
        {
            "name": "Vikram Air",
            "email": "air@aerobridge.in",
            "password": "Password123",
            "company": "AeroBridge Air Cargo",
            "role": "freight_forwarder",
            "location": "Chennai",
            "supported_modes": ["AIR_FREIGHT"],
            "trade_lanes": ["Chennai - Dubai"],
            "supported_cargo_types": ["Temperature Controlled"],
        },
    )
    tr_hdr, tr = _register(
        client,
        {
            "name": "Dinesh Fleet",
            "email": "airvan@chillfleet.in",
            "password": "Password123",
            "company": "ChillFleet Airport Express",
            "role": "transporter",
            "location": "Chennai",
            "available_vehicle_types": ["Refrigerated Airport Van"],
            "max_vehicle_capacity_kg": 5000,
        },
    )

    # Exporter creates two active AIR_FREIGHT shipments
    for sid in ("EXP-AIR-01", "EXP-AIR-02"):
        r = client.post(
            "/api/v1/ecosystem/shipments",
            headers=exp_hdr,
            json={
                "shipment_id": sid,
                "transport_mode": "AIR_FREIGHT",
                "shipment_name": f"Thermal Reagents {sid}",
                "origin": "Guindy, Chennai",
                "origin_port": "Chennai International Airport (MAA)",
                "destination": "Dubai, UAE",
                "destination_port": "Dubai International Air Cargo (DXB)",
                "cargo_name": "Medical Cold Kits",
                "cargo_type": "Temperature Controlled",
                "hs_code": "3822.19",
                "packages_count": 20,
                "gross_weight_kg": 680,
                "chargeable_weight_kg": 820,
                "dimensions_cm": "80x60x50 cm",
                "container_type": "Active Thermal ULD",
                "cargo_ready_date": "2026-08-15",
                "required_service_date": "2026-08-18",
                "preferred_flight_date": "2026-08-17",
            },
        )
        assert r.status_code == 201

    # Sea-only forwarder excluded from AIR_FREIGHT recommendations
    air_recs = client.get(
        "/api/v1/ecosystem/providers",
        params={"category": "freight_forwarder", "transport_mode": "AIR_FREIGHT", "origin": "Chennai", "destination": "Dubai"},
    ).json()["providers"]
    rec_ids = [i["provider"]["provider_id"] for i in air_recs]
    assert ff_air["provider"]["provider_id"] in rec_ids
    assert ff_sea_only["provider"]["provider_id"] not in rec_ids

    # RFQ -> Quote -> Accept Forwarder -> Availability -> Carrier Booking -> Assign Transporter -> Vehicle
    rfq = client.post(
        "/api/v1/ecosystem/service-requests",
        headers=exp_hdr,
        json={
            "shipment_id": "EXP-AIR-01",
            "service_category": "freight_quotation",
            "provider_id": ff_air["provider"]["provider_id"],
            "required_service_date": "2026-08-18",
            "additional_instructions": "Need cold chain EK-545 space check.",
        },
    ).json()

    avail = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/availability",
        headers=ff_air_hdr,
        json={
            "mode": "AIR_FREIGHT",
            "carrier_name": "Emirates SkyCargo",
            "voyage_or_flight_number": "EK-545",
            "origin_port": "Chennai International Airport (MAA)",
            "destination_port": "Dubai International Air Cargo (DXB)",
            "estimated_departure": "2026-08-17",
            "estimated_arrival": "2026-08-17",
            "space_or_container_availability": "PMC ULD Cold Slot Open",
            "estimated_freight_charges": 64000,
            "source": "manual_entry",
        },
    )
    # Invited forwarder MAY log availability while preparing quotation
    assert avail.status_code == 201

    # Unselected forwarder CANNOT confirm carrier booking before Exporter acceptance
    premature_bk = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/carrier-booking",
        headers=ff_air_hdr,
        json={
            "mode": "AIR_FREIGHT",
            "carrier_name": "Emirates SkyCargo",
            "booking_reference": "EK-PRE-01",
            "voyage_or_flight_number": "EK-545",
            "origin_port": "MAA",
            "destination_port": "DXB",
            "scheduled_departure": "2026-08-17",
            "scheduled_arrival": "2026-08-17",
            "booking_status": "confirmed",
        },
    )
    assert premature_bk.status_code == 403

    qt = client.post(
        "/api/v1/ecosystem/quotations",
        headers=ff_air_hdr,
        json={
            "service_request_id": rfq["request_id"],
            "currency": "INR",
            "freight_charges": 58000,
            "transport_charges": 4500,
            "handling_charges": 2500,
            "total_cost": 65000,
            "transit_time_days": 2,
            "airline_name": "Emirates SkyCargo",
            "flight_routing": "MAA -> DXB Direct",
            "chargeable_weight_kg": 820,
            "rate_per_kg": 70.7,
            "service_details": "Emirates SkyCargo Cold-Chain Priority",
            "validity_until": "2026-08-25",
        },
    ).json()

    acc = client.post(f"/api/v1/ecosystem/quotations/{qt['quotation_id']}/accept", headers=exp_hdr)
    assert acc.status_code == 200
    assert acc.json()["current_milestone"] == "AIR_QUOTATION_ACCEPTED"

    # Now assigned FF records AIR_FREIGHT availability + confirms Airline Booking
    avail_ok = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/availability",
        headers=ff_air_hdr,
        json={
            "mode": "AIR_FREIGHT",
            "carrier_name": "Emirates SkyCargo",
            "voyage_or_flight_number": "EK-545",
            "origin_port": "Chennai International Airport (MAA)",
            "destination_port": "Dubai International Air Cargo (DXB)",
            "estimated_departure": "2026-08-17",
            "estimated_arrival": "2026-08-17",
            "space_or_container_availability": "1 PMC Cold ULD Available",
            "source": "manual_entry",
        },
    )
    assert avail_ok.status_code == 201

    air_bk = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/carrier-booking",
        headers=ff_air_hdr,
        json={
            "mode": "AIR_FREIGHT",
            "carrier_name": "Emirates SkyCargo",
            "booking_reference": "EK-AWB-176-88401922",
            "voyage_or_flight_number": "EK-545",
            "origin_port": "MAA",
            "destination_port": "DXB",
            "scheduled_departure": "2026-08-17",
            "scheduled_arrival": "2026-08-17",
            "booking_status": "confirmed",
        },
    )
    assert air_bk.status_code == 201
    exp_air1 = next(
        s
        for s in client.get("/api/v1/ecosystem/shipments", headers=exp_hdr).json()
        if s["shipment_id"] == "EXP-AIR-01"
    )
    assert exp_air1["current_milestone"] == "AIR_BOOKING_CONFIRMED"

    # Assign transporter on both shipments and verify active vehicle double-assignment prevention
    for sid in ("EXP-AIR-01", "EXP-AIR-02"):
        # For EXP-AIR-02 exporter assigns directly for test
        client.post(
            f"/api/v1/ecosystem/shipments/{sid}/assign",
            headers=exp_hdr,
            json={"category": "transporter", "provider_id": tr["provider"]["provider_id"]},
        )

    v1 = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/vehicle",
        headers=tr_hdr,
        json={
            "vehicle_number": "TN-01-AX-9012",
            "vehicle_type": "Refrigerated Airport Van",
            "vehicle_capacity": "5,000 kg",
            "driver_name": "Balaji S",
            "driver_contact": "+91 98409 77889",
            "pickup_location": "Guindy Industrial Estate",
            "delivery_destination": "MAA Air Cargo Complex Gate 2",
        },
    )
    assert v1.status_code == 201

    v_dup = client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-02/vehicle",
        headers=tr_hdr,
        json={
            "vehicle_number": "TN-01-AX-9012",
            "vehicle_type": "Refrigerated Airport Van",
            "vehicle_capacity": "5,000 kg",
            "driver_name": "Balaji S",
            "driver_contact": "+91 98409 77889",
            "pickup_location": "Guindy Industrial Estate",
            "delivery_destination": "MAA Air Cargo Complex Gate 2",
        },
    )
    assert v_dup.status_code == 400
    assert "already actively assigned" in v_dup.text.lower()

    # Forwarder confirms & shares TN-01-AX-9012 -> Exporter tracks airport handover
    assert client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/vehicle/confirm",
        headers=ff_air_hdr,
        json={"confirmed": True, "share_with_exporter": True},
    ).status_code == 200

    assert client.post(
        "/api/v1/ecosystem/shipments/EXP-AIR-01/vehicle/tracking",
        headers=tr_hdr,
        json={"status": "reached_port_or_airport", "location": "MAA Perishable Cargo Terminal", "source": "manual_update"},
    ).status_code == 201

    tv_air = client.get("/api/v1/ecosystem/vehicles/TN-01-AX-9012/tracking", headers=exp_hdr)
    assert tv_air.status_code == 200
    assert tv_air.json()["vehicle"]["current_status"] == "reached_port_or_airport"
    assert tv_air.json()["shipment"]["transport_mode"] == "AIR_FREIGHT"
