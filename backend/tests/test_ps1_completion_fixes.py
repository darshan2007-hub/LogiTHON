"""Regression tests verifying LogiConnect PS1 Completion Fixes (Phases 1-8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader, get_ecosystem_service
from app.data_loader import LogisticsDataLoader
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.ecosystem import EcosystemService


def _auth(user_id: str, role: str) -> Dict[str, str]:
    token = create_signed_user_token(user_id=user_id, role=role)
    return {"Authorization": f"Bearer {token}"}


def _build_sqlite_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, LogisticsDataLoader, EcosystemService]:
    monkeypatch.setenv("USER_AUTH_SECRET", "ps1-completion-test-secret-0123456789")
    db_file = tmp_path / "logiconnect_test.sqlite3"
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    loader = LogisticsDataLoader(state_dir=tmp_path / "state")
    storage_cfg = DocumentStorageConfig.from_env()
    storage = LocalFilesystemDocumentStorage(base_dir=storage_cfg.storage_dir)
    service = EcosystemService(data_loader=loader, storage=storage, storage_config=storage_cfg)
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_ecosystem_service] = lambda: service
    return TestClient(app), loader, service


def test_phase1_binary_upload_download_validation_and_access_control(tmp_path: Path, monkeypatch) -> None:
    client, _loader, _svc = _build_sqlite_client(tmp_path, monkeypatch)

    # Register Exporter and unassigned third party
    exp = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Ravi Menon",
            "email": "ravi@spices.in",
            "password": "Password123!",
            "company": "Cochin Spices Ltd",
            "role": "exporter",
            "location": "Cochin",
            "country": "India",
        },
    ).json()["user"]

    outsider = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Other Forwarder",
            "email": "outsider@freight.in",
            "password": "Password123!",
            "company": "Outsider Freight Pvt Ltd",
            "role": "freight_forwarder",
            "location": "Mumbai",
            "country": "India",
        },
    ).json()["user"]

    shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=_auth(exp["user_id"], "exporter"),
        json={
            "shipment_id": "EXP-2026-BIN01",
            "shipment_name": "Pepper Export Lot",
            "transport_mode": "SEA_FREIGHT",
            "origin": "Cochin",
            "origin_port": "Cochin Port",
            "destination": "Rotterdam",
            "destination_port": "Rotterdam Port",
            "cargo_name": "Black Pepper",
            "cargo_type": "Spices",
            "gross_weight_kg": 8000,
            "container_type": "20ft Standard",
            "required_service_date": "2026-08-15",
        },
    )
    assert shp.status_code == 201

    # Invalid file extension / binary executable rejected cleanly
    bad = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-BIN01/documents/upload",
        headers=_auth(exp["user_id"], "exporter"),
        data={"document_type": "commercial_invoice", "summary": "Bad binary"},
        files={"file": ("malware.exe", b"MZ\x90\x00evil", "application/octet-stream")},
    )
    assert bad.status_code == 400

    # Valid PDF binary upload persists bytes and sets storage metadata
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n%%EOF\n"
    up1 = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-BIN01/documents/upload",
        headers=_auth(exp["user_id"], "exporter"),
        data={"document_type": "commercial_invoice", "summary": "Commercial Invoice v1"},
        files={"file": ("invoice_v1.pdf", pdf_bytes, "application/pdf")},
    )
    assert up1.status_code == 201
    doc1 = up1.json()
    assert doc1["version"] == 1
    assert doc1["file_format"] == "pdf"
    assert doc1["checksum_sha256"]
    assert doc1["storage_key"]

    # Second upload creates v2 and marks v1 SUPERSEDED
    pdf_bytes_v2 = b"%PDF-1.4\n% Updated Invoice v2\n%%EOF\n"
    up2 = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-BIN01/documents/upload",
        headers=_auth(exp["user_id"], "exporter"),
        data={"document_type": "commercial_invoice", "summary": "Corrected Invoice v2"},
        files={"file": ("invoice_v2.pdf", pdf_bytes_v2, "application/pdf")},
    )
    assert up2.status_code == 201
    doc2 = up2.json()
    assert doc2["version"] == 2
    assert doc2["previous_document_id"] == doc1["document_id"]

    # Authorized download returns exact stored binary bytes
    dl = client.get(
        f"/api/v1/ecosystem/documents/{doc2['document_id']}/download",
        headers=_auth(exp["user_id"], "exporter"),
    )
    assert dl.status_code == 200
    assert dl.content == pdf_bytes_v2
    assert "invoice_v2.pdf" in dl.headers.get("content-disposition", "")

    # Unauthorized non-participant receives 403 Forbidden
    unauth = client.get(
        f"/api/v1/ecosystem/documents/{doc2['document_id']}/download",
        headers=_auth(outsider["user_id"], "freight_forwarder"),
    )
    assert unauth.status_code == 403


def test_phase2_sqlite_orm_persistence_restart_recovery_and_json_import(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("USER_AUTH_SECRET", "ps1-completion-test-secret-0123456789")
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    fallback_json = state_dir / "ecosystem_state.json"

    # Pre-seed legacy JSON state to test safe one-time non-destructive import
    legacy_payload = {
        "users": [
            {
                "user_id": "USR-LEGACY-1",
                "email": "legacy@exporter.in",
                "password_hash": "00" * 32,
                "password_salt": "11" * 16,
                "name": "Legacy Owner",
                "company": "Legacy Exports",
                "role": "exporter",
            }
        ],
        "providers": [],
        "shipments": [],
    }
    fallback_json.write_text(json.dumps(legacy_payload), encoding="utf-8")

    db_file = tmp_path / "persist_test.sqlite3"
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")

    loader1 = LogisticsDataLoader(state_dir=state_dir)
    svc1 = EcosystemService(data_loader=loader1)

    # First read imports JSON non-destructively into SQLite tables
    assert fallback_json.exists()
    state1 = svc1._load_state()
    assert len(state1.users) == 1
    assert state1.users[0].user_id == "USR-LEGACY-1"
    # Fallback JSON file must NEVER be deleted or wiped
    assert json.loads(fallback_json.read_text(encoding="utf-8"))["users"][0]["user_id"] == "USR-LEGACY-1"

    # Write a new provider via API & destroy in-memory service/app
    app1 = create_app()
    app1.dependency_overrides[get_data_loader] = lambda: loader1
    app1.dependency_overrides[get_ecosystem_service] = lambda: svc1
    c1 = TestClient(app1)
    reg = c1.post(
        "/api/v1/auth/register",
        json={
            "name": "DB Provider",
            "email": "db@forwarder.in",
            "password": "Password123!",
            "company": "DB Freight Line",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
        },
    )
    assert reg.status_code == 201

    # Simulate process restart with brand new LogisticsDataLoader & EcosystemService pointing to same SQLite DB
    loader2 = LogisticsDataLoader(state_dir=state_dir)
    svc2 = EcosystemService(data_loader=loader2)
    app2 = create_app()
    app2.dependency_overrides[get_data_loader] = lambda: loader2
    app2.dependency_overrides[get_ecosystem_service] = lambda: svc2
    c2 = TestClient(app2)

    directory = c2.get("/api/v1/ecosystem/providers")
    assert directory.status_code == 200
    names = [item["provider"]["company_name"] for item in directory.json()["providers"]]
    assert "DB Freight Line" in names


def test_phase3_and_4_legacy_ops_persistence_and_doc_rejection_notifications(tmp_path: Path, monkeypatch) -> None:
    client, loader, _svc = _build_sqlite_client(tmp_path, monkeypatch)

    exp = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Exporter One",
            "email": "exp1@trade.in",
            "password": "Password123!",
            "company": "Alpha Exports",
            "role": "exporter",
        },
    ).json()["user"]
    cb = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Customs Desk",
            "email": "cb1@trade.in",
            "password": "Password123!",
            "company": "Clearance Pros",
            "role": "customs",
        },
    ).json()
    sl = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Ocean Liner",
            "email": "liner1@trade.in",
            "password": "Password123!",
            "company": "Nordic Seas Line",
            "role": "shipping_liner",
        },
    ).json()

    client.post(
        "/api/v1/ecosystem/shipments",
        headers=_auth(exp["user_id"], "exporter"),
        json={
            "shipment_id": "EXP-2026-OPS01",
            "shipment_name": "Turmeric Sea Cargo",
            "transport_mode": "SEA_FREIGHT",
            "origin": "Chennai",
            "origin_port": "Chennai Port",
            "destination": "Hamburg",
            "destination_port": "Hamburg Port",
            "cargo_name": "Turmeric Powder",
            "cargo_type": "Spices",
            "gross_weight_kg": 12000,
            "container_type": "20ft Standard",
            "required_service_date": "2026-09-01",
        },
    )
    # Assign Customs Broker & Shipping Line
    for cat, pid in (
        ("customs_broker", cb["provider"]["provider_id"]),
        ("shipping_line", sl["provider"]["provider_id"]),
    ):
        resp = client.post(
            "/api/v1/ecosystem/shipments/EXP-2026-OPS01/assign",
            headers=_auth(exp["user_id"], "exporter"),
            json={"category": cat, "provider_id": pid},
        )
        assert resp.status_code == 200

    # Exporter uploads invoice, Customs Broker rejects it with reason -> notification persists
    up = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-OPS01/documents/upload",
        headers=_auth(exp["user_id"], "exporter"),
        data={"document_type": "commercial_invoice", "summary": "Draft CI"},
        files={"file": ("ci_draft.pdf", b"%PDF-1.4\n% draft\n%%EOF", "application/pdf")},
    ).json()

    rej = client.post(
        f"/api/v1/ecosystem/documents/{up['document_id']}/review",
        headers=_auth(cb["user"]["user_id"], "customs_broker"),
        json={"status": "REJECTED", "review_note": "Missing IEC number & HS code signature"},
    )
    assert rej.status_code == 200
    assert rej.json()["rejection_reason"] == "Missing IEC number & HS code signature"
    assert len(rej.json()["review_history"]) == 1

    # Exporter sees rejection notification
    exp_overview = client.get(
        "/api/v1/ecosystem/overview",
        headers=_auth(exp["user_id"], "exporter"),
    ).json()
    assert any(
        n["category"] == "document_rejected" and "Missing IEC number" in n["message"]
        for n in exp_overview["notifications"]
    )

    # Customs clearance, Shipping Line Container, and Shipment Task persist in backend overview
    clr = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-OPS01/customs-clearance",
        headers=_auth(cb["user"]["user_id"], "customs_broker"),
        json={
            "declaration_ref": "SB-991100",
            "hs_code": "0910.30",
            "commercial_value": "USD 42,000",
            "status": "Clearance Approved",
            "notes": "LEO issued via ICEGATE",
        },
    )
    assert clr.status_code == 200

    cnt = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-OPS01/containers",
        headers=_auth(sl["user"]["user_id"], "shipping_line"),
        json={
            "booking_ref": "BK-SEA-888",
            "container_number": "MSCU4829104",
            "container_type": "40FT High Cube",
            "allocation_status": "Allocated",
            "gate_in_status": "Gate-In Confirmed",
        },
    )
    assert cnt.status_code == 201

    tsk = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-OPS01/tasks",
        headers=_auth(exp["user_id"], "exporter"),
        json={"title": "Verify Stuffing Seal", "assigned_role": "shipping_liner", "priority": "High"},
    )
    assert tsk.status_code == 201
    task_id = tsk.json()["task_id"]

    upd = client.patch(
        f"/api/v1/ecosystem/tasks/{task_id}",
        headers=_auth(exp["user_id"], "exporter"),
        json={"status": "Completed"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "Completed"

    # Reload via fresh service on same SQLite DB
    fresh_svc = EcosystemService(data_loader=loader)
    ov2 = fresh_svc.get_overview_for_actor(actor_user_id=exp["user_id"], actor_role="exporter")
    assert len(ov2.customs_clearances) == 1
    assert ov2.customs_clearances[0].declaration_ref == "SB-991100"
    assert len(ov2.container_allocations) == 1
    assert ov2.container_allocations[0].container_number == "MSCU4829104"
    assert len(ov2.shipment_tasks) == 1
    assert ov2.shipment_tasks[0].status == "Completed"


def test_phase5_6_7_8_admin_verification_reviews_mode_separation_and_health(tmp_path: Path, monkeypatch) -> None:
    client, _loader, svc = _build_sqlite_client(tmp_path, monkeypatch)

    # Public admin self-registration is strictly blocked
    pub_admin = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Fake Admin",
            "email": "fake@admin.com",
            "password": "Password123!",
            "company": "Hackers",
            "role": "admin",
        },
    )
    assert pub_admin.status_code == 403

    # Internal admin account creation works & reviews provider verification
    admin_user = svc.create_admin_user_internal(
        email="governance@logiconnect.io",
        password="AdminSecretPassword1!",
        name="Chief Governance Officer",
    )
    exp = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Exporter Review",
            "email": "exprev@trade.in",
            "password": "Password123!",
            "company": "Madurai Textiles",
            "role": "exporter",
        },
    ).json()["user"]
    ff = client.post(
        "/api/v1/auth/register",
        json={
            "name": "FF Desk",
            "email": "ff@carrier.in",
            "password": "Password123!",
            "company": "Coral Marine Forwarders",
            "role": "freight_forwarder",
            "supported_modes": ["SEA_FREIGHT", "AIR_FREIGHT"],
        },
    ).json()
    prov_id = ff["provider"]["provider_id"]
    assert ff["provider"]["verification_status"] == "pending_verification"

    # Non-admin blocked from admin endpoints
    non_admin = client.get("/api/v1/admin/providers", headers=_auth(exp["user_id"], "exporter"))
    assert non_admin.status_code == 403

    # Provider submits verification credentials
    sub = client.post(
        "/api/v1/ecosystem/providers/me/verification",
        headers=_auth(ff["user"]["user_id"], "freight_forwarder"),
        json={
            "registration_number": "CIN-U63010TN2020PTC",
            "tax_id": "33AAACC1234F1Z5",
            "verification_notes": "MTO license uploaded",
            "document_references": ["MTO-2026.pdf"],
        },
    )
    assert sub.status_code == 200
    assert sub.json()["registration_number"] == "CIN-U63010TN2020PTC"

    # Admin approves verification
    approve = client.post(
        f"/api/v1/admin/providers/{prov_id}/verify",
        headers=_auth(admin_user.user_id, "admin"),
        json={"decision": "verified", "notes": "MTO & GST validated."},
    )
    assert approve.status_code == 200
    assert approve.json()["verification_status"] == "verified"
    assert len(approve.json()["verification_history"]) == 2

    # Provider Review + Duplicate Review Protection (Phase 6)
    rev1 = client.post(
        f"/api/v1/ecosystem/providers/{prov_id}/reviews",
        headers=_auth(exp["user_id"], "exporter"),
        json={"rating": 5.0, "comment": "Smooth Hamburg FCL coordination."},
    )
    assert rev1.status_code == 201
    assert rev1.json()["review_count"] == 1
    dup = client.post(
        f"/api/v1/ecosystem/providers/{prov_id}/reviews",
        headers=_auth(exp["user_id"], "exporter"),
        json={"rating": 4.0, "comment": "Duplicate attempt"},
    )
    assert dup.status_code == 400

    # Sea vs Air document mode isolation (Phase 7): SEA_FREIGHT rejects MAWB, allows optional HBL without forcing MBL
    sea_shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=_auth(exp["user_id"], "exporter"),
        json={
            "shipment_id": "EXP-2026-SEA09",
            "shipment_name": "Sea MBL/HBL Test",
            "transport_mode": "SEA_FREIGHT",
            "origin": "Chennai",
            "origin_port": "Chennai",
            "destination": "Rotterdam",
            "destination_port": "Rotterdam",
            "cargo_name": "Textiles",
            "cargo_type": "Textiles",
            "gross_weight_kg": 9000,
            "container_type": "20ft Standard",
            "required_service_date": "2026-09-05",
        },
    )
    assert sea_shp.status_code == 201
    client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-SEA09/assign",
        headers=_auth(exp["user_id"], "exporter"),
        json={"category": "freight_forwarder", "provider_id": prov_id},
    )
    # Advance Sea shipment to BOOKING_CONFIRMED so HBL unlocks independently of MBL
    client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-SEA09/milestones",
        headers=_auth(ff["user"]["user_id"], "freight_forwarder"),
        json={"stage": "BOOKING_CONFIRMED", "notes": "Vessel slot confirmed"},
    )
    hbl_ok = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-SEA09/documents/upload",
        headers=_auth(ff["user"]["user_id"], "freight_forwarder"),
        data={"document_type": "house_bill_of_lading", "summary": "HBL only without MBL"},
        files={"file": ("hbl.pdf", b"%PDF-1.4\n% HBL\n%%EOF", "application/pdf")},
    )
    assert hbl_ok.status_code == 201

    mawb_on_sea = client.post(
        "/api/v1/ecosystem/shipments/EXP-2026-SEA09/documents/upload",
        headers=_auth(ff["user"]["user_id"], "freight_forwarder"),
        data={"document_type": "mawb", "summary": "Invalid air doc on sea shipment"},
        files={"file": ("mawb.pdf", b"%PDF-1.4\n% MAWB\n%%EOF", "application/pdf")},
    )
    assert mawb_on_sea.status_code == 400

    # Integration health readiness (Phase 8)
    health = client.get("/api/v1/integrations/status")
    assert health.status_code == 200
    categories = {item["category"]: item for item in health.json()["integrations"]}
    assert categories["database"]["status"] == "connected"
    assert categories["storage"]["status"] == "connected"
    assert categories["carrier_api"]["status"] == "manual_fallback"
