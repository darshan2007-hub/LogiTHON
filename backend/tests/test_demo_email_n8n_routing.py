"""Tests for backend-only demo provider test email mapping and role-routed n8n dispatch."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List

from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader, get_ecosystem_service
from app.data_loader import LogisticsDataLoader
from app.ecosystem.demo_providers import (
    DEMO_EXPORTER_TEST_EMAIL,
    DEMO_PROVIDER_TEST_EMAILS,
    resolve_provider_notification_email,
)
from app.ecosystem.ecosystem_schemas import (
    EcosystemDocumentType,
    ProviderCategory,
    QuotationCreateRequest,
    ServiceAssignmentRequest,
    ServiceCategory,
    ServiceRequestCreateRequest,
    ShipmentMilestoneStage,
    MilestoneUpdateRequest,
)
from app.ecosystem.ecosystem_service import EcosystemService


def _build_env(
    tmp_path: Path, monkeypatch, *, captured: List[Dict[str, Any]]
) -> tuple[TestClient, EcosystemService]:
    monkeypatch.setenv("USER_AUTH_SECRET", "demo-n8n-routing-secret-0123456789")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("N8N_ENABLED", "true")

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")

    def _fake_dispatch(*, workflow_type, payload, idempotency_key):
        captured.append(
            {
                "workflow_type": workflow_type.value,
                "payload": payload,
                "idempotency_key": idempotency_key,
            }
        )
        return True, {"accepted": True}, None

    svc = EcosystemService(data_loader=loader, n8n_dispatcher=_fake_dispatch)
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_ecosystem_service] = lambda: svc
    return TestClient(app), svc


def _register(client: TestClient, payload: dict) -> tuple[Dict[str, str], dict]:
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['token']}"}, data


def test_public_directory_never_exposes_real_test_emails(
    tmp_path: Path, monkeypatch
) -> None:
    captured: List[Dict[str, Any]] = []
    client, svc = _build_env(tmp_path, monkeypatch, captured=captured)
    svc.seed_demo_providers()

    resp = client.get("/api/v1/ecosystem/providers")
    assert resp.status_code == 200
    raw_text = resp.text
    for real_email in DEMO_PROVIDER_TEST_EMAILS.values():
        assert real_email not in raw_text

    for item in resp.json()["providers"]:
        p = item["provider"]
        assert p["contact_email"].endswith("@demo.logiconnect.invalid")


def test_controlled_rfq_routing_and_role_isolation_with_masked_logs(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    captured: List[Dict[str, Any]] = []
    client, svc = _build_env(tmp_path, monkeypatch, captured=captured)
    svc.seed_demo_providers()

    # Start in controlled RFQ-only test mode
    monkeypatch.setenv("DEMO_EMAIL_ROUTING_ENABLED", "true")
    monkeypatch.setenv("DEMO_EMAIL_EVENTS", "rfq")

    exp_hdr, exp_user = _register(
        client,
        {
            "name": "Meera Exporter",
            "email": "meera@coromandel-real.in",
            "password": "Password123",
            "company": "Coromandel Real Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
        },
    )

    shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_hdr,
        json={
            "shipment_id": "SHP-N8N-TEST-01",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Cold-Chain Spice Export",
            "origin": "Chennai, Tamil Nadu",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Singapore",
            "destination_port": "Singapore (SGSIN)",
            "cargo_name": "Fresh Spices",
            "cargo_type": "Perishable Cargo",
            "hs_code": "0904.11",
            "packages_count": 50,
            "gross_weight_kg": 1500,
            "container_type": "20ft Reefer",
        },
    )
    assert shp.status_code == 201, shp.text

    # Controlled RFQ to Demo Freight Forwarder 1 ONLY
    with caplog.at_level(logging.INFO, logger="app.ecosystem.ecosystem_service"):
        svc.create_service_request(
            ServiceRequestCreateRequest(
                shipment_id="SHP-N8N-TEST-01",
                service_category=ServiceCategory.FREIGHT_QUOTATION,
                provider_id="PRV-DEMO-FF01",
                required_service_date="2026-12-25",
                additional_instructions="Controlled RFQ test.",
            ),
            actor_user_id=exp_user["user"]["user_id"],
            actor_role="exporter",
        )

    assert len(captured) == 1
    assert captured[0]["payload"]["event_group"] == "rfq"
    assert captured[0]["payload"]["recipient_provider_id"] == "PRV-DEMO-FF01"
    assert captured[0]["payload"]["recipient_email"] == "darshangokul2010@gmail.com"
    assert captured[0]["payload"]["recipient_source"] == "demo_test_mapping"

    # Logs must mask full email address
    log_text = "\n".join(rec.message for rec in caplog.records)
    assert "PRV-DEMO-FF01" in log_text
    assert "da***@gmail.com" in log_text
    assert "darshangokul2010@gmail.com" not in log_text

    # Non-RFQ event (assignment) is blocked for demo provider while DEMO_EMAIL_EVENTS=rfq
    # (genuine registered exporter still receives its real-user confirmation)
    captured.clear()
    svc.assign_provider_direct(
        "SHP-N8N-TEST-01",
        ServiceAssignmentRequest(category=ProviderCategory.TRANSPORTER, provider_id="PRV-DEMO-TR01"),
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )
    assert all(not c["payload"]["is_demo_recipient"] for c in captured)
    assert "kirubasankar.s2024laids@sece.ac.in" not in {
        c["payload"]["recipient_email"] for c in captured
    }

    # Enable all events -> assignment, document, and milestone route strictly to assigned partners
    monkeypatch.setenv("DEMO_EMAIL_EVENTS", "all")
    captured.clear()
    svc.assign_provider_direct(
        "SHP-N8N-TEST-01",
        ServiceAssignmentRequest(category=ProviderCategory.CUSTOMS_BROKER, provider_id="PRV-DEMO-CB01"),
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )
    cb_assigns = [c for c in captured if c["payload"]["recipient_provider_id"] == "PRV-DEMO-CB01"]
    assert len(cb_assigns) == 1
    assert cb_assigns[0]["payload"]["event_group"] == "assignment"
    assert cb_assigns[0]["payload"]["recipient_email"] == "sanjay.sm2024laids@sece.ac.in"

    # Document upload shared with customs_broker + warehouse (only CB01 is assigned, WH01 is unassigned)
    captured.clear()
    svc.upload_document_binary(
        "SHP-N8N-TEST-01",
        document_type=EcosystemDocumentType.COMMERCIAL_INVOICE,
        file_name="invoice.pdf",
        content_type="application/pdf",
        data=b"%PDF-1.4\n%test\n",
        summary="Commercial invoice",
        shared_categories=[ProviderCategory.CUSTOMS_BROKER, ProviderCategory.WAREHOUSE],
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )
    doc_emails = {c["payload"]["recipient_email"] for c in captured}
    assert doc_emails == {"sanjay.sm2024laids@sece.ac.in"}
    assert "vishalkrishna.s2024lcse@sece.ac.in" not in doc_emails

    # Milestone update sends to exporter + assigned partners (TR01 + CB01), never unassigned FF02/WH01
    captured.clear()
    svc.update_milestone(
        "SHP-N8N-TEST-01",
        MilestoneUpdateRequest(stage=ShipmentMilestoneStage.CUSTOMS_CLEARED, notes="Customs cleared"),
        actor_user_id="USR-DEMO-CB01",
        actor_role="customs_broker",
    )
    ms_emails = {c["payload"]["recipient_email"] for c in captured}
    assert "meera@coromandel-real.in" in ms_emails
    assert "kirubasankar.s2024laids@sece.ac.in" in ms_emails
    assert "darshan.s2024laids@sece.ac.in" not in ms_emails
    assert "vishalkrishna.s2024lcse@sece.ac.in" not in ms_emails


def test_registered_provider_emails_never_overwritten_and_toggle_off_blocks_demo(
    tmp_path: Path, monkeypatch
) -> None:
    captured: List[Dict[str, Any]] = []
    client, svc = _build_env(tmp_path, monkeypatch, captured=captured)
    svc.seed_demo_providers()

    _, reg_ff = _register(
        client,
        {
            "name": "Real Forwarder",
            "email": "ops@realforwarder.com",
            "password": "Password123",
            "company": "Real Ocean Forwarders",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["SEA_FREIGHT"],
        },
    )

    # Toggle OFF: demo providers resolve to None, registered provider still resolves to real email
    monkeypatch.setenv("DEMO_EMAIL_ROUTING_ENABLED", "false")
    state = svc._load_state()
    demo_ff1 = next(p for p in state.providers if p.provider_id == "PRV-DEMO-FF01")
    real_prov = next(p for p in state.providers if p.provider_id == reg_ff["provider"]["provider_id"])

    assert resolve_provider_notification_email(demo_ff1) == (None, "demo_routing_disabled")
    assert resolve_provider_notification_email(real_prov) == ("ops@realforwarder.com", "registered_provider")


def test_demo_exporter_private_n8n_routing_all_events(
    tmp_path: Path, monkeypatch
) -> None:
    captured: List[Dict[str, Any]] = []
    client, svc = _build_env(tmp_path, monkeypatch, captured=captured)
    svc.seed_demo_providers()

    monkeypatch.setenv("DEMO_EMAIL_ROUTING_ENABLED", "true")
    monkeypatch.setenv("DEMO_EMAIL_EVENTS", "all")

    # Register Demo Exporter (demo@exporter.com)
    exp_hdr, exp_user = _register(
        client,
        {
            "name": "Demo Exporter",
            "email": "demo@exporter.com",
            "password": "Password123",
            "company": "Coromandel Demo Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
        },
    )
    assert DEMO_EXPORTER_TEST_EMAIL not in str(exp_user)

    shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_hdr,
        json={
            "shipment_id": "SHP-DEMO-EXP-01",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Demo Exporter Shipment",
            "origin": "Chennai, Tamil Nadu",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Singapore",
            "destination_port": "Singapore (SGSIN)",
            "cargo_name": "Fresh Spices",
            "cargo_type": "Perishable Cargo",
            "hs_code": "0904.11",
            "packages_count": 40,
            "gross_weight_kg": 1200,
            "container_type": "20ft Reefer",
        },
    )
    assert shp.status_code == 201, shp.text

    # 1. RFQ to FF01 -> FF01 gets RFQ, Demo Exporter does not
    req = svc.create_service_request(
        ServiceRequestCreateRequest(
            shipment_id="SHP-DEMO-EXP-01",
            service_category=ServiceCategory.FREIGHT_QUOTATION,
            provider_id="PRV-DEMO-FF01",
            required_service_date="2026-12-25",
            additional_instructions="Please quote",
        ),
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )

    # 2. Forwarder submits quotation -> Demo Exporter receives quotation notification
    captured.clear()
    q = svc.submit_quotation(
        QuotationCreateRequest(
            service_request_id=req.request_id,
            currency="USD",
            total_cost=1200,
            freight_charges=1200,
            transit_time_days=8,
            service_details="Direct sea reefer",
            validity_until="2027-01-15",
            terms="CIF Singapore",
        ),
        actor_user_id="USR-DEMO-FF01",
        actor_role="freight_forwarder",
    )
    exp_events = [c["payload"] for c in captured if c["payload"]["recipient_role"] == "exporter"]
    assert len(exp_events) == 1
    assert exp_events[0]["event_group"] == "quotation"
    assert exp_events[0]["recipient_email"] == DEMO_EXPORTER_TEST_EMAIL
    assert exp_events[0]["recipient_source"] == "demo_exporter_test_mapping"

    # 3. Exporter accepts quotation -> Demo Exporter receives quotation_accepted confirmation
    captured.clear()
    svc.accept_quotation(
        q.quotation_id,
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )
    assert any(
        c["payload"]["recipient_role"] == "exporter"
        and c["payload"]["category"] == "quotation_accepted"
        and c["payload"]["recipient_email"] == DEMO_EXPORTER_TEST_EMAIL
        for c in captured
    )

    # 4. Transporter assigned -> Demo Exporter receives assignment confirmation
    captured.clear()
    svc.assign_provider_direct(
        "SHP-DEMO-EXP-01",
        ServiceAssignmentRequest(category=ProviderCategory.TRANSPORTER, provider_id="PRV-DEMO-TR01"),
        actor_user_id=exp_user["user"]["user_id"],
        actor_role="exporter",
    )
    assert any(
        c["payload"]["recipient_role"] == "exporter"
        and c["payload"]["category"] == "assignment"
        and c["payload"]["recipient_email"] == DEMO_EXPORTER_TEST_EMAIL
        for c in captured
    )

    # 5. Forwarder uploads document -> Demo Exporter receives document-sharing notification
    captured.clear()
    svc.upload_document_binary(
        "SHP-DEMO-EXP-01",
        document_type=EcosystemDocumentType.FREIGHT_QUOTATION_DOC,
        file_name="quote.pdf",
        content_type="application/pdf",
        data=b"%PDF-1.4\n%test\n",
        summary="Forwarder quote PDF",
        actor_user_id="USR-DEMO-FF01",
        actor_role="freight_forwarder",
    )
    assert any(
        c["payload"]["recipient_role"] == "exporter"
        and c["payload"]["event_group"] == "document"
        and c["payload"]["recipient_email"] == DEMO_EXPORTER_TEST_EMAIL
        for c in captured
    )

    # 6. Milestone update -> Demo Exporter receives milestone notification
    captured.clear()
    svc.update_milestone(
        "SHP-DEMO-EXP-01",
        MilestoneUpdateRequest(stage=ShipmentMilestoneStage.BOOKING_CONFIRMED, notes="Space confirmed"),
        actor_user_id="USR-DEMO-FF01",
        actor_role="freight_forwarder",
    )
    assert any(
        c["payload"]["recipient_role"] == "exporter"
        and c["payload"]["event_group"] == "milestone"
        and c["payload"]["recipient_email"] == DEMO_EXPORTER_TEST_EMAIL
        for c in captured
    )

    # Confirm existing 5 provider mappings are unchanged
    assert DEMO_PROVIDER_TEST_EMAILS == {
        "PRV-DEMO-FF01": "darshangokul2010@gmail.com",
        "PRV-DEMO-FF02": "darshan.s2024laids@sece.ac.in",
        "PRV-DEMO-CB01": "sanjay.sm2024laids@sece.ac.in",
        "PRV-DEMO-TR01": "kirubasankar.s2024laids@sece.ac.in",
        "PRV-DEMO-WH01": "vishalkrishna.s2024lcse@sece.ac.in",
    }
