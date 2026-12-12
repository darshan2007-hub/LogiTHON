"""Comprehensive tests for Gemini Tool-Calling Logistics Chatbot (Tests 1-10 & Security/Error Guards)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import (
    create_app,
    create_signed_user_token,
    get_chatbot_service,
    get_data_loader,
    get_document_service,
)
from app.blocker_service import BlockerService
from app.chatbot import (
    AuthorizedLogisticsToolkit,
    ChatbotService,
    DocumentRetriever,
    GeminiLogisticsService,
)
from app.chatbot.gemini_service import _classify_gemini_error
from app.coordinator_service import CoordinatorService
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_service import EventService
from app.schemas import (
    CollaborationRecord,
    CollaborationStatus,
    PartnerServiceType,
)
from app.update_service import UpdateService


def _auth_headers(actor_id: str, role: str = "exporter") -> Dict[str, str]:
    token = create_signed_user_token(user_id=actor_id, role=role)
    return {"Authorization": f"Bearer {token}"}


def _build_env(tmp_path: Path, monkeypatch, *, mock_runner=None, client_factory=None):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "gemini-test-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "gemini-test-agent-secret")
    monkeypatch.setenv("CHATBOT_ENABLED", "true")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if client_factory is not None:
        monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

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
    blocker_svc = BlockerService(data_loader=loader, event_service=event_svc)
    update_svc = UpdateService(data_loader=loader)
    coord_svc = CoordinatorService(data_loader=loader)
    retriever = DocumentRetriever(
        data_loader=loader,
        document_service=doc_svc,
        blocker_service=blocker_svc,
        update_service=update_svc,
        coordinator_service=coord_svc,
    )
    gemini_svc = GeminiLogisticsService(
        client_factory=client_factory,
        mock_runner=mock_runner,
    )
    store = {}
    chatbot_svc = ChatbotService(
        retriever=retriever,
        gemini_service=gemini_svc,
        conversations_store=store,
    )

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_document_service] = lambda: doc_svc
    app.dependency_overrides[get_chatbot_service] = lambda: chatbot_svc

    client = TestClient(app, raise_server_exceptions=False)

    # Seed SHP001 (older) and SHP002 (latest) for EXP001, plus SHP999 for EXP002
    for shp_id, owner, desc in [
        ("SHP001", "EXP001", "Malabar Black Pepper Spices"),
        ("SHP002", "EXP001", "Cotton Textiles"),
        ("SHP999", "EXP002", "Private Machinery"),
    ]:
        r = client.post(
            "/api/v1/planning/generate",
            headers=_auth_headers(owner, "exporter"),
            json={
                "exporter_id": owner,
                "shipment_id": shp_id,
                "cargo_location": "Chennai, India",
                "destination": "Hamburg, Germany",
                "product_description": desc,
                "package_count": 30,
                "package_type": "Cartons",
                "total_weight_kg": 4200,
                "shipping_mode": "sea",
            },
        )
        assert r.status_code == 200

    # Upload 2 historical versions + 1 B/L for SHP001
    d1, _ = doc_svc.upload_document(
        shipment_id="SHP001",
        filename="commercial_invoice_v1.txt",
        content_type="text/plain",
        data=(
            b"Invoice Number: INV-2026-001\n"
            b"Exporter Name: Kaveri Spices Exports\n"
            b"Importer Name: Rhein Import GmbH\n"
            b"Consignee Name: NordTrade GmbH\n"
            b"Total Value: 32000\n"
            b"Currency: EUR\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    # Age v1 back 12 days so date filter tests can distinguish last week vs older
    d1_old = d1.model_copy(
        update={"upload_timestamp": datetime.now(timezone.utc) - timedelta(days=12)}
    )
    loader.save_document(d1_old, storage_key=loader.get_document_storage_key(d1.document_id))

    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="commercial_invoice_v2.txt",
        content_type="text/plain",
        data=(
            b"Invoice Number: INV-2026-001-REV2\n"
            b"Exporter Name: Kaveri Spices Exports\n"
            b"Importer Name: Rhein Import GmbH\n"
            b"Consignee Name: NordTrade Hamburg GmbH\n"
            b"Total Value: 34500\n"
            b"Currency: EUR\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="shipping_instructions_bl.txt",
        content_type="text/plain",
        data=(
            b"Bill of Lading Number: BL-OCN-9012\n"
            b"Shipper: Kaveri Forwarding Desk\n"
            b"Consignee: NordTrade Hamburg GmbH\n"
            b"Container Details: ABCD1234567\n"
            b"Vessel Name: MV Baltic Crest\n"
            b"Port of Loading: Chennai\n"
            b"Port of Discharge: Hamburg\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    blocker_svc.analyze_shipment("SHP001", actor_id="EXP001")
    return client, loader, doc_svc


def test_real_world_10_conversations_via_gemini_tool_dispatch(tmp_path: Path, monkeypatch):
    """Covers TEST 1..TEST 10 + last-week date filter & party conflict detection."""

    def scripted_gemini_runner(
        question: str,
        toolkit: AuthorizedLogisticsToolkit,
        history_lines: List[str],
        active_shipment_id: Optional[str],
    ) -> str:
        ql = question.lower()
        shp = active_shipment_id or "SHP001"

        if "all documents" in ql or "all the documents" in ql:
            res = toolkit.dispatch("list_shipment_documents", {"shipment_id": shp})
            return f"Found {res['count']} documents for {shp}."
        if "exporter" in ql:
            res = toolkit.dispatch("get_exporter_details", {"shipment_id": shp})
            return f"Exporter: {res['records']}"
        if "receiving" in ql or "consignee" in ql:
            res = toolkit.dispatch("get_consignee_details", {"shipment_id": shp})
            return f"Consignee (conflict={res['has_conflict']}): {res['records']}"
        if "abcd1234567" in ql:
            res = toolkit.dispatch("get_container_details", {"container_number": "ABCD1234567"})
            return f"Container found={res['found']}, live={res['live_carrier_tracking_integrated']}."
        if "historical documents" in ql:
            res = toolkit.dispatch("get_document_history", {"shipment_id": shp})
            return f"Historical versions count={res['total_versions']}."
        if "last five shipment updates" in ql or "tracking updates" in ql:
            res = toolkit.dispatch("get_shipment_tracking", {"shipment_id": shp, "limit": 5})
            return f"Tracking events={len(res['events'])}, live={res['live_carrier_tracking_integrated']}."
        if "missing" in ql:
            res = toolkit.dispatch("get_missing_documents", {"shipment_id": shp})
            return f"Missing={res['missing_document_types']}, note={res.get('note')}"
        if "summarize" in ql and "invoice" in ql:
            docs = toolkit.dispatch("list_shipment_documents", {"shipment_id": shp})["documents"]
            inv = next(d for d in docs if "invoice" in d["filename"])
            ext = toolkit.dispatch("get_document_extracted_content", {"document_id": inv["document_id"]})
            return f"Invoice summary fields={list(ext['extracted_fields'].keys())}."
        if "previous shipment" in ql:
            res = toolkit.dispatch("search_shipments", {"include_previous": True, "query": "previous"})
            return f"Previous shipment={res['previous_shipment']['shipment_id']}."
        if "last week" in ql:
            res = toolkit.dispatch("list_shipment_documents", {"shipment_id": shp, "days_back": 7})
            return f"Last week docs count={res['count']}."
        return "Ambiguous question — please specify shipment ID."

    client, _, _ = _build_env(tmp_path, monkeypatch, mock_runner=scripted_gemini_runner)
    hdr = _auth_headers("EXP001")

    # TEST 1: Show all documents for SHP001
    t1 = client.post("/api/v1/chat", headers=hdr, json={"shipment_id": "SHP001", "question": "Show all documents for shipment SHP001."})
    assert t1.status_code == 200
    assert t1.json()["intent"] == "list_documents"
    assert len(t1.json()["data"]["documents"]) == 3
    conv_id = t1.json()["conversation_id"]

    # TEST 2: Exporter of SHP001
    t2 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Who is the exporter of SHP001?"})
    assert t2.status_code == 200
    assert "Kaveri Spices Exports" in t2.json()["answer"]

    # TEST 3: Receiving + conflicting consignee across v1 vs v2 detected!
    t3 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Who is receiving this shipment?"})
    assert t3.status_code == 200
    assert "conflict=True" in t3.json()["answer"]
    assert "parties" in t3.json()["data"]

    # TEST 4: Container tracking without shipment_id supplied
    t4 = client.post("/api/v1/chat", headers=hdr, json={"question": "Track container ABCD1234567."})
    assert t4.status_code == 200
    assert "found=True" in t4.json()["answer"]
    assert "live=False" in t4.json()["answer"]

    # TEST 5: Historical documents
    t5 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Show the historical documents for this shipment."})
    assert t5.status_code == 200
    assert "count=3" in t5.json()["answer"]

    # TEST 6: Last five updates
    t6 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Show the last five shipment updates."})
    assert t6.status_code == 200
    assert t6.json()["data"]["tracking"]["live_carrier_tracking_integrated"] is False

    # TEST 7: Missing documents
    t7 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Which documents are missing?"})
    assert t7.status_code == 200

    # TEST 8: Summarize commercial invoice
    t8 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Summarize the commercial invoice."})
    assert t8.status_code == 200
    assert len(t8.json()["sources"]) >= 1

    # TEST 9: Previous shipment across authorized shipments
    t9 = client.post("/api/v1/chat", headers=hdr, json={"question": "Show the previous shipment."})
    assert t9.status_code == 200
    assert "SHP" in t9.json()["answer"]

    # TEST 10: Follow-up consignee on active conversation shipment
    t10 = client.post("/api/v1/chat", headers=hdr, json={"conversation_id": conv_id, "question": "Who is the consignee of the shipment we discussed?"})
    assert t10.status_code == 200
    assert "NordTrade" in t10.json()["answer"]

    # Date-range query ("last week" filters out the 12-day-old v1 invoice -> 2 recent docs!)
    tw = client.post("/api/v1/chat", headers=hdr, json={"shipment_id": "SHP001", "question": "Show documents uploaded last week."})
    assert tw.status_code == 200
    assert "count=2" in tw.json()["answer"]


def test_gemini_auth_quota_and_security_isolation(tmp_path: Path, monkeypatch):
    """Covers invalid GEMINI_API_KEY, 429 quota error, and strict cross-user tool authorization."""

    class _QuotaClient:
        class models:
            @staticmethod
            def generate_content(**kwargs):
                err = RuntimeError("429 RESOURCE_EXHAUSTED: Quota limit exceeded")
                setattr(err, "code", 429)
                raise err

    class _BadKeyClient:
        class models:
            @staticmethod
            def generate_content(**kwargs):
                err = RuntimeError("403 PERMISSION_DENIED: API_KEY_INVALID for key super-secret")
                setattr(err, "code", 403)
                raise err

    # 1. Quota error returns sanitized 502 without leaking internal text
    c_quota, _, _ = _build_env(
        tmp_path / "quota", monkeypatch, client_factory=lambda _k: _QuotaClient()
    )
    r_q = c_quota.post(
        "/api/v1/chat",
        headers=_auth_headers("EXP001"),
        json={"shipment_id": "SHP001", "question": "Status?"},
    )
    assert r_q.status_code == 502
    assert r_q.json()["error_code"] == "CHATBOT_LLM_ERROR"
    assert "quota" in r_q.json()["message"].lower()

    # 2. Invalid Gemini key error returns sanitized 502 and never exposes API key
    c_bad, _, _ = _build_env(
        tmp_path / "badkey", monkeypatch, client_factory=lambda _k: _BadKeyClient()
    )
    r_b = c_bad.post(
        "/api/v1/chat",
        headers=_auth_headers("EXP001"),
        json={"shipment_id": "SHP001", "question": "Status?"},
    )
    assert r_b.status_code == 502
    assert "super-secret" not in r_b.text
    assert "test-fake-gemini-key" not in r_b.text

    # 3. Direct tool-level isolation check: even if Gemini invokes a tool with EXP002's shipment SHP999,
    #    AuthorizedLogisticsToolkit blocks it for EXP001!
    def malicious_tool_call(q, toolkit, _h, _s):
        res = toolkit.dispatch("get_shipment_details", {"shipment_id": "SHP999"})
        return f"Tool outcome: {res.get('error')}"

    c_iso, _, _ = _build_env(tmp_path / "iso", monkeypatch, mock_runner=malicious_tool_call)
    r_i = c_iso.post(
        "/api/v1/chat",
        headers=_auth_headers("EXP001"),
        json={"question": "Try to inspect SHP999"},
    )
    assert r_i.status_code == 200
    assert "UNAUTHORIZED" in r_i.json()["answer"]
    assert "Private Machinery" not in r_i.text
