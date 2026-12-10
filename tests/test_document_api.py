"""API integration tests for Stage 7 Document Agent endpoints and security guards."""

from __future__ import annotations

import io
from pathlib import Path

import docx
import openpyxl
import pymupdf
from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_data_loader,
    get_document_service,
)
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_service import EventService
from app.schemas import CollaborationRecord, CollaborationStatus, PartnerServiceType


def _build_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "doc-api-secret")
    monkeypatch.setenv("USER_AUTH_SECRET", "user-session-secret")
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs", max_document_size_mb=1.0)
    event_svc = EventService(data_loader=loader)
    doc_svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=cfg,
        event_service=event_svc,
    )

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_document_service] = lambda: doc_svc
    client = TestClient(app, raise_server_exceptions=False)

    # Seed SHP001 owned by EXP001
    resp = client.post(
        "/api/v1/planning/generate",
        headers=_auth_headers("EXP001"),
        json={
            "exporter_id": "EXP001",
            "shipment_id": "SHP001",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronic components",
            "package_count": 100,
            "package_type": "Cartons",
            "total_weight_kg": 5000,
            "shipping_mode": "sea",
        },
    )
    assert resp.status_code == 200
    return client, loader, cfg


def _auth_headers(actor_id: str) -> dict[str, str]:
    token = create_signed_user_token(actor_id, secret="user-session-secret")
    return {
        "Authorization": f"Bearer {token}",
    }


def _make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in [
        "COMMERCIAL INVOICE",
        "Invoice Number: INV-API-001",
        "Invoice Date: 2026-12-10",
        "Exporter Name: Chennai Tech Exports",
        "Exporter Address: 99 Anna Salai, Chennai 600002",
        "Consignee Name: Singapore Systems Pte Ltd",
        "Cargo Description: Electronic components",
        "Gross Weight: 5000 kg",
        "Total Value: 30000",
        "Currency: USD",
    ]:
        page.insert_text((72, y), line)
        y += 18
    out = doc.tobytes()
    doc.close()
    return out


def test_upload_process_extract_validate_download_and_security_controls(
    tmp_path: Path, monkeypatch
) -> None:
    client, _loader, _cfg = _build_env(tmp_path, monkeypatch)
    pdf_bytes = _make_pdf_bytes()

    # 1) Unauthenticated upload rejected (401)
    unauth = client.post(
        "/api/v1/shipments/SHP001/documents",
        files={"file": ("invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert unauth.status_code == 401

    # 2) Unauthorized actor (EXP-OTHER) rejected (403)
    unauthz = client.post(
        "/api/v1/shipments/SHP001/documents",
        headers=_auth_headers("EXP-OTHER"),
        files={"file": ("invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert unauthz.status_code == 403
    assert unauthz.json()["error_code"] == "UNAUTHORIZED_SHIPMENT_ACCESS"

    # 3) Path traversal upload rejected (400)
    traversal = client.post(
        "/api/v1/shipments/SHP001/documents",
        headers=_auth_headers("EXP001"),
        files={"file": ("../../etc/passwd.pdf", pdf_bytes, "application/pdf")},
    )
    assert traversal.status_code == 400
    assert traversal.json()["error_code"] == "INVALID_DOCUMENT_UPLOAD"

    # 4) Valid PDF upload by EXP001 (201) & ensure internal storage path is NOT exposed
    up = client.post(
        "/api/v1/shipments/SHP001/documents",
        headers=_auth_headers("EXP001"),
        files={"file": ("commercial_invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    meta = up.json()
    doc_id = meta["document_id"]
    assert meta["processing_status"] == "uploaded"
    assert meta["malware_scan_status"] == "not_performed"
    assert "storage_key" not in meta
    assert "storage_path" not in meta

    # 5) Trigger Document Agent processing
    proc = client.post(f"/api/v1/documents/{doc_id}/process", headers=_auth_headers("EXP001"))
    assert proc.status_code == 200
    proc_body = proc.json()
    assert proc_body["document"]["document_type"] == "COMMERCIAL_INVOICE"
    assert proc_body["document"]["processing_status"] == "validation_passed"

    # 6) Retrieve list, metadata, extraction, and validation endpoints
    assert client.get("/api/v1/shipments/SHP001/documents", headers=_auth_headers("EXP001")).json()["count"] == 1
    assert client.get(f"/api/v1/documents/{doc_id}", headers=_auth_headers("EXP001")).status_code == 200
    ext = client.get(f"/api/v1/documents/{doc_id}/extraction", headers=_auth_headers("EXP001")).json()
    assert ext["fields"]["invoice_number"]["value"] == "INV-API-001"
    val = client.get(f"/api/v1/documents/{doc_id}/validation", headers=_auth_headers("EXP001")).json()
    assert val["passed"] is True

    # 7) Download authorized vs unauthorized
    assert client.get(f"/api/v1/documents/{doc_id}/download", headers=_auth_headers("EXP-OTHER")).status_code == 403
    dl = client.get(f"/api/v1/documents/{doc_id}/download", headers=_auth_headers("EXP001"))
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.headers["cache-control"] == "no-store"
    assert dl.headers["content-security-policy"] == "sandbox"
    assert 'filename="commercial_invoice.pdf"' in dl.headers["content-disposition"]


def test_docx_xlsx_checklist_and_review_endpoints(tmp_path: Path, monkeypatch) -> None:
    client, _loader, _cfg = _build_env(tmp_path, monkeypatch)

    # Configure explicit document checklist requiring COMMERCIAL_INVOICE + PACKING_LIST
    req_resp = client.post(
        "/api/v1/shipments/SHP001/document-requirements",
        headers=_auth_headers("EXP001"),
        json={"required_document_types": ["COMMERCIAL_INVOICE", "PACKING_LIST"]},
    )
    assert req_resp.status_code == 200
    assert req_resp.json()["missing_document_types"] == ["COMMERCIAL_INVOICE", "PACKING_LIST"]

    # Upload & auto-process DOCX Packing List
    d = docx.Document()
    d.add_paragraph("PACKING LIST")
    d.add_paragraph("Packing List Number: PL-DOCX-01")
    d.add_paragraph("Cargo Description: Electronic components")
    d.add_paragraph("Package Count: 90")  # mismatch with 100
    d.add_paragraph("Gross Weight: 5000 kg")
    docx_buf = io.BytesIO()
    d.save(docx_buf)

    up_docx = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=true",
        headers=_auth_headers("EXP001"),
        files={
            "file": (
                "packing_list.docx",
                docx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert up_docx.status_code == 201
    docx_id = up_docx.json()["document_id"]
    assert up_docx.json()["processing_status"] == "validation_failed"

    # Human reviewer corrects package_count -> 100 and approves
    rev = client.patch(
        f"/api/v1/documents/{docx_id}/review",
        headers=_auth_headers("EXP001"),
        json={
            "decisions": [
                {"field_name": "package_count", "action": "corrected", "corrected_value": 100}
            ],
            "overall_approval": "approved",
            "review_note": "Confirmed 100 cartons.",
        },
    )
    assert rev.status_code == 200
    assert rev.json()["document"]["processing_status"] == "validation_passed"

    # Checklist now reports only COMMERCIAL_INVOICE missing
    chk = client.get(
        "/api/v1/shipments/SHP001/document-requirements",
        headers=_auth_headers("EXP001"),
    )
    assert chk.status_code == 200
    assert chk.json()["missing_document_types"] == ["COMMERCIAL_INVOICE"]

    # Also test XLSX upload
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Certificate of Origin"
    ws["A2"] = "Certificate Number"
    ws["B2"] = "COO-11"
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    up_xlsx = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=true",
        headers=_auth_headers("EXP001"),
        files={
            "file": (
                "origin.xlsx",
                xlsx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up_xlsx.status_code == 201
    assert up_xlsx.json()["file_format"] == "xlsx"


def test_identity_spoofing_and_cross_shipment_authorization_controls(
    tmp_path: Path, monkeypatch
) -> None:
    """Stage 7.1 security audit: reject actor spoofing, token mixing, and cross-shipment access."""
    client, loader, _cfg = _build_env(tmp_path, monkeypatch)

    # Seed a second shipment owned by EXP002
    resp2 = client.post(
        "/api/v1/planning/generate",
        headers=_auth_headers("EXP002"),
        json={
            "exporter_id": "EXP002",
            "shipment_id": "SHP002",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Auto spare parts",
            "package_count": 20,
            "package_type": "Pallets",
            "total_weight_kg": 1000,
            "shipping_mode": "sea",
        },
    )
    assert resp2.status_code == 200

    pdf_bytes = _make_pdf_bytes()
    up1 = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=true",
        headers=_auth_headers("EXP001"),
        files={"file": ("invoice_shp1.pdf", pdf_bytes, "application/pdf")},
    )
    assert up1.status_code == 201
    doc1_id = up1.json()["document_id"]

    # 1) Spoofing X-Authenticated-Actor alongside a valid EXP002 token MUST be rejected (403)
    spoof_headers = {
        **_auth_headers("EXP002"),
        "X-Authenticated-Actor": "EXP001",
    }
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=spoof_headers).status_code == 403
    assert client.get("/api/v1/shipments/SHP001/documents", headers=spoof_headers).status_code == 403

    # 2) Internal agent token MUST NOT allow impersonating an exporter via X-Authenticated-Actor (401)
    internal_spoof = {
        "X-Internal-Agent-Token": "doc-api-secret",
        "X-Authenticated-Actor": "EXP001",
    }
    assert client.get("/api/v1/shipments/SHP001/documents", headers=internal_spoof).status_code == 401
    # Nor via X-Authenticated-Agent with a non-AgentName exporter ID (401)
    internal_bad_agent = {
        "X-Internal-Agent-Token": "doc-api-secret",
        "X-Authenticated-Agent": "EXP001",
    }
    assert client.get("/api/v1/shipments/SHP001/documents", headers=internal_bad_agent).status_code == 401

    # 3) Forged or tampered Bearer token rejected (401)
    tampered_headers = {"Authorization": _auth_headers("EXP001")["Authorization"][:-4] + "ZZZZ"}
    assert client.get("/api/v1/shipments/SHP001/documents", headers=tampered_headers).status_code == 401

    # 4) Valid EXP002 exporter cannot access SHP001's document_id across any endpoint (403)
    exp2_headers = _auth_headers("EXP002")
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=exp2_headers).status_code == 403
    assert client.get(f"/api/v1/documents/{doc1_id}/extraction", headers=exp2_headers).status_code == 403
    assert client.get(f"/api/v1/documents/{doc1_id}/validation", headers=exp2_headers).status_code == 403
    assert client.post(f"/api/v1/documents/{doc1_id}/process", headers=exp2_headers).status_code == 403
    assert client.get(f"/api/v1/documents/{doc1_id}/download", headers=exp2_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/documents/{doc1_id}/review",
            headers=exp2_headers,
            json={"decisions": [], "overall_approval": "approved"},
        ).status_code
        == 403
    )

    # 5) End-user Bearer token cannot forge internal agent event publishing on POST /api/v1/events (401)
    ev_spoof = client.post(
        "/api/v1/events",
        headers=_auth_headers("EXP001"),
        json={
            "shipment_id": "SHP001",
            "event_type": "DOCUMENT_VALIDATION_PASSED",
            "source_agent": "document_agent",
            "idempotency_key": "forged-doc-event",
            "payload": {"summary": "forged", "data_source": "demo"},
        },
    )
    assert ev_spoof.status_code == 401

    # 6) INVITED partner cannot access SHP001 documents until collaboration is ACCEPTED
    collab_invited = loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-TEST-1",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT001",
            partner_user_id="USR-PRT-001",
            partner_name="Demo Forwarder",
            partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
            requested_responsibility="Freight forwarding and export coordination",
            invited_by="EXP001",
            status=CollaborationStatus.INVITED,
        )
    )
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=_auth_headers("USR-PRT-001")).status_code == 403
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=_auth_headers("PRT001")).status_code == 403

    loader.save_collaboration(
        collab_invited.model_copy(update={"status": CollaborationStatus.ACCEPTED})
    )
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=_auth_headers("PRT001")).status_code == 403
    assert client.get(f"/api/v1/documents/{doc1_id}", headers=_auth_headers("USR-PRT-001")).status_code == 200
