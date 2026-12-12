"""Comprehensive tests for n8n Cloud Automation, Voice Commands, Document Validation, Channels & Recovery."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any, Dict, List

import httpx
from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_data_loader,
    get_document_service,
    get_n8n_service,
)
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_service import EventService
from app.n8n import N8nAutomationService
from app.update_service import UpdateService


def _auth_headers(actor_id: str, role: str = "exporter") -> Dict[str, str]:
    token = create_signed_user_token(user_id=actor_id, role=role)
    return {"Authorization": f"Bearer {token}"}


class _FakeHttpxTransport(httpx.BaseTransport):
    def __init__(self, *, fail_urls: Optional[set] = None) -> None:
        self.fail_urls = fail_urls or set()
        self.recorded_posts: List[Dict[str, Any]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        self.recorded_posts.append(
            {
                "url": url,
                "headers": dict(request.headers),
                "body": body,
            }
        )
        if any(f in url for f in self.fail_urls):
            raise httpx.ConnectError("Simulated n8n Cloud network unreachable", request=request)
        return httpx.Response(200, json={"workflow": "accepted", "execution": "n8n-cloud-ok"})


from typing import Optional  # noqa: E402


def _setup_n8n_env(
    tmp_path: Path,
    monkeypatch,
    *,
    fail_urls: Optional[set] = None,
):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "n8n-test-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "n8n-test-agent-secret")
    monkeypatch.setenv("N8N_ENABLED", "true")
    monkeypatch.setenv("N8N_BASE_URL", "https://demo-tenant.app.n8n.cloud")
    monkeypatch.setenv("N8N_VOICE_WEBHOOK_URL", "https://demo-tenant.app.n8n.cloud/webhook/voice-command")
    monkeypatch.setenv("N8N_DOCUMENT_WEBHOOK_URL", "https://demo-tenant.app.n8n.cloud/webhook/document-upload")
    monkeypatch.setenv("N8N_SHIPMENT_WEBHOOK_URL", "https://demo-tenant.app.n8n.cloud/webhook/shipment-update")
    monkeypatch.setenv("N8N_ERROR_WEBHOOK_URL", "https://demo-tenant.app.n8n.cloud/webhook/error-notification")
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "super-secure-shared-secret-999")
    monkeypatch.setenv("N8N_REQUEST_TIMEOUT", "15000")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs", max_document_size_mb=2.0)
    event_svc = EventService(data_loader=loader)
    doc_svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=cfg,
        event_service=event_svc,
    )
    update_svc = UpdateService(data_loader=loader)

    transport = _FakeHttpxTransport(fail_urls=fail_urls)
    http_client = httpx.Client(transport=transport)
    n8n_svc = N8nAutomationService(
        data_loader=loader,
        document_service=doc_svc,
        update_service=update_svc,
        event_service=event_svc,
        http_client=http_client,
        executions_store_path=tmp_path / "state" / "n8n_executions.json",
    )

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_document_service] = lambda: doc_svc
    app.dependency_overrides[get_n8n_service] = lambda: n8n_svc

    client = TestClient(app, raise_server_exceptions=False)

    # Seed shipment "1025" owned by EXP001 and "SHP-OTHER" owned by EXP002
    for shp_id, owner in [("1025", "EXP001"), ("SHP-OTHER", "EXP002")]:
        r = client.post(
            "/api/v1/planning/generate",
            headers=_auth_headers(owner, "exporter"),
            json={
                "exporter_id": owner,
                "shipment_id": shp_id,
                "cargo_location": "Chennai, India",
                "destination": "Hamburg, Germany",
                "product_description": "Precision Valves",
                "package_count": 20,
                "package_type": "Cartons",
                "total_weight_kg": 3000,
                "shipping_mode": "sea",
            },
        )
        assert r.status_code == 200

    return client, loader, doc_svc, n8n_svc, transport


def test_voice_commands_approval_clarification_and_not_found(tmp_path: Path, monkeypatch):
    client, _, _, _, transport = _setup_n8n_env(tmp_path, monkeypatch)
    hdr = _auth_headers("EXP001")

    # 1. Config endpoint never exposes raw secrets or URLs
    cfg_resp = client.get("/api/v1/automation/config", headers=hdr)
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["voice_ready"] is True
    assert "super-secure-shared-secret" not in cfg_resp.text
    assert "demo-tenant.app.n8n.cloud" not in cfg_resp.text

    # 2. Invalid/ambiguous voice command asks for clarification
    amb = client.post(
        "/api/v1/automation/voice",
        headers=hdr,
        json={"transcript": "Check status please"},
    )
    assert amb.status_code == 200
    assert amb.json()["status"] == "needs_clarification"
    assert amb.json()["n8n_dispatched"] is False

    # 3. Shipment not found blocks safely and triggers error webhook
    nf = client.post(
        "/api/v1/automation/voice",
        headers=hdr,
        json={"transcript": "Check shipment 99999 status"},
    )
    assert nf.status_code == 200
    assert nf.json()["status"] == "blocked_validation"
    assert nf.json()["error_report"]["category"] == "shipment_not_found"

    # 4. Valid voice command requesting customer notification pauses for human approval first
    step1 = client.post(
        "/api/v1/automation/voice",
        headers=hdr,
        json={
            "transcript": "Check shipment 1025 and notify the customer about its delivery status",
            "customer_email": "buyer@nordtrade.de",
            "customer_phone": "+4915123456789",
            "channels": ["in_app", "gmail", "whatsapp"],
        },
    )
    assert step1.status_code == 200
    assert step1.json()["status"] == "pending_approval"
    exec_id = step1.json()["execution_id"]

    # Confirm execution -> sends authenticated webhook with HMAC & shared secret
    step2 = client.post(
        "/api/v1/automation/voice",
        headers=hdr,
        json={
            "transcript": "Confirm",
            "execution_id": exec_id,
            "confirmed": True,
            "channels": ["in_app", "gmail", "whatsapp"],
        },
    )
    assert step2.status_code == 200
    assert step2.json()["status"] == "dispatched"
    assert step2.json()["n8n_dispatched"] is True
    voice_posts = [p for p in transport.recorded_posts if "voice-command" in p["url"]]
    assert len(voice_posts) == 1
    assert voice_posts[0]["headers"]["x-n8n-webhook-secret"] == "super-secure-shared-secret-999"
    assert voice_posts[0]["headers"]["x-webhook-signature"].startswith("sha256=")


def test_document_upload_missing_duplicate_and_signed_reference(tmp_path: Path, monkeypatch):
    client, _, doc_svc, _, transport = _setup_n8n_env(tmp_path, monkeypatch)
    hdr = _auth_headers("EXP001")

    # Upload clean Commercial Invoice
    clean_bytes = (
        b"Invoice Number: INV-1025\n"
        b"Invoice Date: 2026-12-01\n"
        b"Exporter Name: Kaveri Valves\n"
        b"Exporter Address: Chennai, India\n"
        b"Consignee Name: NordTrade GmbH\n"
        b"Consignee Address: Hamburg, Germany\n"
        b"Cargo Description: Precision Valves\n"
        b"Quantity: 20\n"
        b"Unit: pcs\n"
        b"Gross Weight: 3000\n"
        b"Net Weight: 2800\n"
        b"Total Value: 25000\n"
        b"Currency: EUR\n"
        b"Country of Origin: India\n"
    )
    doc_clean, _ = doc_svc.upload_document(
        shipment_id="1025",
        filename="commercial_invoice.txt",
        content_type="text/plain",
        data=clean_bytes,
        uploaded_by="EXP001",
        auto_process=True,
    )
    r_ok = client.post(
        f"/api/v1/automation/documents/{doc_clean.document_id}/process",
        headers=hdr,
        json={"notify_channels": ["in_app"]},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["validation_passed"] is True
    assert r_ok.json()["status"] == "dispatched"
    assert "/api/v1/documents/" in r_ok.json()["signed_document_url"]

    # Duplicate upload detection blocks invalid update
    doc_dup, _ = doc_svc.upload_document(
        shipment_id="1025",
        filename="commercial_invoice_copy.txt",
        content_type="text/plain",
        data=clean_bytes,
        uploaded_by="EXP001",
        auto_process=True,
    )
    r_dup = client.post(
        f"/api/v1/automation/documents/{doc_dup.document_id}/process",
        headers=hdr,
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["duplicate_detected"] is True
    assert r_dup.json()["status"] == "blocked_validation"

    # Missing document fields blocks downstream promotion safely
    doc_missing, _ = doc_svc.upload_document(
        shipment_id="1025",
        filename="commercial_invoice_incomplete.txt",
        content_type="text/plain",
        data=b"Invoice Number: INV-BAD\n",
        uploaded_by="EXP001",
        auto_process=True,
    )
    r_miss = client.post(
        f"/api/v1/automation/documents/{doc_missing.document_id}/process",
        headers=hdr,
    )
    assert r_miss.status_code == 200
    assert r_miss.json()["validation_passed"] is False
    assert len(r_miss.json()["missing_fields"]) > 0
    assert any("error-notification" in p["url"] for p in transport.recorded_posts)


def test_gmail_whatsapp_failures_webhook_auth_and_recovery(tmp_path: Path, monkeypatch):
    # Start with n8n shipment webhook failing initially to test failure + recovery!
    client, loader, _, _, transport = _setup_n8n_env(
        tmp_path, monkeypatch, fail_urls={"shipment-update"}
    )
    hdr = _auth_headers("EXP001")

    # 1. Unauthorized user action rejected
    r_unauth = client.post(
        "/api/v1/automation/shipments/SHP-OTHER/notify",
        headers=hdr,
        json={"channels": ["in_app"], "event_summary": "Unauthorized check"},
    )
    assert r_unauth.status_code == 403

    # 2. Invalid customer email stops Gmail trigger cleanly
    r_bad_email = client.post(
        "/api/v1/automation/shipments/1025/notify",
        headers=hdr,
        json={
            "channels": ["in_app", "gmail"],
            "event_summary": "Customs cleared",
            "customer_email": "not-an-email",
        },
    )
    assert r_bad_email.status_code == 200
    assert r_bad_email.json()["status"] == "blocked_validation"
    assert r_bad_email.json()["error_report"]["failed_channel"] == "gmail"

    # 3. Valid shipment update hits simulated n8n connection failure -> recorded as FAILED + in-app alert
    r_fail = client.post(
        "/api/v1/automation/shipments/1025/notify",
        headers=hdr,
        json={
            "channels": ["in_app", "gmail", "whatsapp"],
            "event_summary": "Vessel departed Chennai Port",
            "customer_email": "ops@nordtrade.de",
            "customer_phone": "+4915123456789",
        },
    )
    assert r_fail.status_code == 200
    assert r_fail.json()["status"] == "failed"
    exec_id = r_fail.json()["execution_id"]

    # Check existing In-App notifications were created via UpdateService
    notifs = loader.list_notifications("1025")
    assert len(notifs) >= 1

    # 4. Recover execution after restoring n8n connectivity
    transport.fail_urls.clear()
    r_rec = client.post(
        f"/api/v1/automation/executions/{exec_id}/recover",
        headers=hdr,
        json={"approved": True, "note": "n8n connection restored; retry dispatch"},
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["status"] == "recovered"
    assert r_rec.json()["attempt_count"] == 2

    # 5. Incoming n8n callback rejects invalid secret (403)
    bad_cb = client.post(
        "/api/v1/automation/webhooks/n8n/callback",
        headers={"X-N8N-Webhook-Secret": "wrong-secret"},
        json={
            "execution_id": exec_id,
            "workflow_type": "shipment_update",
            "status": "completed",
        },
    )
    assert bad_cb.status_code == 403

    # 6. Gmail & WhatsApp channel failure callbacks trigger error report safely
    body_bytes = json.dumps(
        {
            "execution_id": exec_id,
            "workflow_type": "shipment_update",
            "shipment_id": "1025",
            "status": "failed",
            "whatsapp_status": "failed",
            "whatsapp_error": "Recipient not opted into WhatsApp Business template",
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(b"super-secure-shared-secret-999", body_bytes, hashlib.sha256).hexdigest()
    wa_cb = client.post(
        "/api/v1/automation/webhooks/n8n/callback",
        headers={"X-Webhook-Signature": sig, "Content-Type": "application/json"},
        content=body_bytes,
    )
    assert wa_cb.status_code == 200
    assert wa_cb.json()["error_report"]["category"] == "whatsapp_failure"
    assert wa_cb.json()["notification_delivery_status"]["whatsapp"] == "failed"
