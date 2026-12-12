"""Tests for document corrected-version uploads and version history endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader
from app.config import BACKEND_ROOT
from app.data_loader import LogisticsDataLoader
from app.schemas import StakeholderRole

USER_SECRET = "doc-versions-test-secret"


def _bearer(user_id: str, role: StakeholderRole = StakeholderRole.EXPORTER) -> dict[str, str]:
    tok = create_signed_user_token(user_id, role=role, secret=USER_SECRET)
    return {"Authorization": f"Bearer {tok}"}


def _make_client(tmp_path: Path) -> TestClient:
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    loader = LogisticsDataLoader(
        backend="json",
        data_dir=BACKEND_ROOT / "data",
        state_dir=state_dir,
    )
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def test_upload_corrected_document_version_and_history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_USER_IMPERSONATION", "false")

    client = _make_client(tmp_path)
    headers = _bearer("USR-EXP-V1", StakeholderRole.EXPORTER)

    plan_res = client.post(
        "/api/v1/planning/generate",
        headers=headers,
        json={
            "exporter_id": "USR-EXP-V1",
            "shipment_id": "SHP-VER-01",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Spices export",
            "package_count": 50,
            "package_type": "Cartons",
            "total_weight_kg": 1500,
            "cargo_ready_date": "2026-12-20",
            "shipping_mode": "sea",
            "include_llm_summary": False,
        },
    )
    assert plan_res.status_code == 200

    # Upload initial v1 document (multipart)
    v1_content = b"COMMERCIAL INVOICE\nInvoice Number: INV-100\nShipment: SHP-VER-01\n"
    up1 = client.post(
        "/api/v1/shipments/SHP-VER-01/documents?auto_process=true",
        headers=headers,
        files={"file": ("invoice_v1.txt", v1_content, "text/plain")},
    )
    assert up1.status_code == 201
    v1_doc = up1.json()
    assert v1_doc["version"] == 1
    v1_id = v1_doc["document_id"]

    # Upload corrected v2 version via POST /api/v1/documents/{document_id}/versions
    v2_content = (
        b"COMMERCIAL INVOICE\n"
        b"Invoice Number: INV-100-REV2\n"
        b"Exporter: Kaveri Spices Pvt Ltd\n"
        b"Shipment: SHP-VER-01\n"
        b"Total Value: USD 12500\n"
    )
    up2 = client.post(
        f"/api/v1/documents/{v1_id}/versions?auto_process=true",
        headers=headers,
        files={"file": ("invoice_v2.txt", v2_content, "text/plain")},
    )
    assert up2.status_code == 201
    v2_doc = up2.json()
    assert v2_doc["version"] == 2
    assert v2_doc["previous_version_id"] == v1_id
    assert v2_doc["version_group_id"] == (v1_doc.get("version_group_id") or v1_id)

    # Fetch version history (newest first)
    hist = client.get(f"/api/v1/documents/{v2_doc['document_id']}/versions", headers=headers)
    assert hist.status_code == 200
    versions = hist.json()["versions"]
    assert [v["version"] for v in versions] == [2, 1]
    assert [v["original_filename"] for v in versions] == ["invoice_v2.txt", "invoice_v1.txt"]

    # Unrelated user cannot view version history
    other_headers = _bearer("USR-OTHER", StakeholderRole.EXPORTER)
    forbidden = client.get(
        f"/api/v1/documents/{v2_doc['document_id']}/versions", headers=other_headers
    )
    assert forbidden.status_code == 403
