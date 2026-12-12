"""End-to-end tests for AWS S3 presigned upload, confirm, download, delete, and RBAC."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader, get_document_service
from app.config import BACKEND_ROOT
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import S3DocumentStorage
from app.schemas import (
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    PartnerServiceType,
    StakeholderRole,
)

USER_SECRET = "s3-doc-test-secret"


class _FakeS3Client:
    """In-memory boto3 S3 client double for deterministic S3 workflow tests."""

    def __init__(self) -> None:
        self.objects: Dict[tuple[str, str], Dict[str, Any]] = {}

    def put_object(self, **kwargs: Any) -> Dict[str, Any]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        body = kwargs["Body"]
        sse = kwargs.get("ServerSideEncryption", "")
        ct = kwargs.get("ContentType", "application/octet-stream")
        self.objects[(bucket, key)] = {
            "Body": body,
            "ServerSideEncryption": sse,
            "ContentType": ct,
            "ETag": '"fake-etag-123"',
        }
        return {"ETag": '"fake-etag-123"'}

    def head_object(self, **kwargs: Any) -> Dict[str, Any]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        obj = self.objects.get((bucket, key))
        if obj is None:
            raise RuntimeError("404 Not Found")
        return {
            "ContentLength": len(obj["Body"]),
            "ContentType": obj["ContentType"],
            "ETag": obj["ETag"],
        }

    def get_object(self, **kwargs: Any) -> Dict[str, Any]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        obj = self.objects.get((bucket, key))
        if obj is None:
            raise RuntimeError("NoSuchKey")
        return {"Body": io.BytesIO(obj["Body"]), "ContentType": obj["ContentType"]}

    def delete_object(self, **kwargs: Any) -> Dict[str, Any]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        self.objects.pop((bucket, key), None)
        return {}

    def generate_presigned_url(
        self, *, ClientMethod: str, Params: Dict[str, Any], ExpiresIn: int
    ) -> str:
        bucket = Params["Bucket"]
        key = Params["Key"]
        return f"https://{bucket}.s3.ap-south-1.amazonaws.com/{key}?op={ClientMethod}&X-Amz-Expires={ExpiresIn}"


def _bearer(user_id: str, role: StakeholderRole) -> Dict[str, str]:
    tok = create_signed_user_token(user_id, role=role, secret=USER_SECRET)
    return {"Authorization": f"Bearer {tok}"}


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("USER_AUTH_SECRET", USER_SECRET)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_USER_IMPERSONATION", "false")
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")

    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    loader = LogisticsDataLoader(
        backend="json",
        data_dir=BACKEND_ROOT / "data",
        state_dir=state_dir,
    )
    fake_s3 = _FakeS3Client()
    s3_storage = S3DocumentStorage(
        bucket="logiconnect-test-bucket",
        region="ap-south-1",
        sse_mode="AES256",
        presign_upload_ttl_seconds=300,
        presign_download_ttl_seconds=120,
        client=fake_s3,
    )
    doc_service = DocumentService(data_loader=loader, storage=s3_storage)

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_document_service] = lambda: doc_service
    return TestClient(app), loader, fake_s3


def test_exporter_upload_to_s3_and_forwarder_presigned_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, loader, fake_s3 = _setup_env(tmp_path, monkeypatch)
    exp_headers = _bearer("USR-EXP-S3", StakeholderRole.EXPORTER)
    ff_headers = _bearer("USR-FF-S3", StakeholderRole.FREIGHT_FORWARDER)
    stranger_headers = _bearer("USR-STRANGER", StakeholderRole.EXPORTER)

    # 1. Exporter generates shipment plan
    plan_res = client.post(
        "/api/v1/planning/generate",
        headers=exp_headers,
        json={
            "exporter_id": "USR-EXP-S3",
            "shipment_id": "SHP-S3-001",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronics",
            "package_count": 20,
            "package_type": "Cartons",
            "total_weight_kg": 1000,
            "shipping_mode": "sea",
            "include_llm_summary": False,
        },
    )
    assert plan_res.status_code == 200

    # 2. Invite & accept Freight Forwarder
    inv_res = client.post(
        "/api/v1/planning/collaborations/invite",
        headers=exp_headers,
        json=CollaborationInviteRequest(
            shipment_id="SHP-S3-001",
            partner_id="PTR-FF-001",
            partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
            partner_user_id="USR-FF-S3",
            invited_by="USR-EXP-S3",
        ).model_dump(mode="json"),
    )
    assert inv_res.status_code == 201
    collab_id = inv_res.json()["collaboration_id"]

    resp_res = client.post(
        "/api/v1/planning/collaborations/respond",
        headers=ff_headers,
        json=CollaborationRespondRequest(
            collaboration_id=collab_id,
            partner_id="PTR-FF-001",
            partner_user_id="USR-FF-S3",
            response="accepted",
        ).model_dump(mode="json"),
    )
    assert resp_res.status_code == 200

    # 3. Exporter requests presigned S3 upload URL
    invoice_bytes = b"COMMERCIAL INVOICE\nInvoice Number: INV-S3-900\nShipment: SHP-S3-001\n"
    presign_res = client.post(
        "/api/v1/shipments/SHP-S3-001/documents/presign",
        headers=exp_headers,
        json={
            "filename": "invoice_s3.txt",
            "content_type": "text/plain",
            "file_size": len(invoice_bytes),
            "document_type": "COMMERCIAL_INVOICE",
        },
    )
    assert presign_res.status_code == 200
    presign_body = presign_res.json()
    assert presign_body["method"] == "PUT"
    assert presign_body["expires_in_seconds"] == 300
    assert presign_body["headers"]["x-amz-server-side-encryption"] == "AES256"
    object_key = presign_body["object_key"]

    # 4. Simulate browser PUT directly to S3
    fake_s3.put_object(
        Bucket="logiconnect-test-bucket",
        Key=object_key,
        Body=invoice_bytes,
        ContentType="text/plain",
        ServerSideEncryption="AES256",
    )

    # 5. Exporter confirms S3 upload -> metadata saved in DB & event published
    confirm_res = client.post(
        "/api/v1/shipments/SHP-S3-001/documents/confirm",
        headers=exp_headers,
        json={
            "object_key": object_key,
            "filename": "invoice_s3.txt",
            "content_type": "text/plain",
            "file_size": len(invoice_bytes),
            "document_type": "COMMERCIAL_INVOICE",
            "auto_process": True,
        },
    )
    assert confirm_res.status_code == 201
    doc_meta = confirm_res.json()
    doc_id = doc_meta["document_id"]
    assert loader.get_document_storage_key(doc_id) == object_key

    # Confirm DOCUMENT_UPLOADED event was published for notification pipeline
    events = loader.list_events(shipment_id="SHP-S3-001")
    assert any(ev.event_type.value == "DOCUMENT_UPLOADED" for ev in events)

    # 6. Assigned Forwarder requests short-lived download URL
    dl_res = client.get(f"/api/v1/documents/{doc_id}/download-url", headers=ff_headers)
    assert dl_res.status_code == 200
    dl_body = dl_res.json()
    assert dl_body["expires_in_seconds"] == 120
    assert "X-Amz-Expires=120" in dl_body["download_url"]
    assert object_key in dl_body["download_url"]

    # 7. Unauthorized user blocked from presign, download-url, and delete
    assert (
        client.get(f"/api/v1/documents/{doc_id}/download-url", headers=stranger_headers).status_code
        == 403
    )
    assert (
        client.delete(f"/api/v1/documents/{doc_id}", headers=stranger_headers).status_code == 403
    )

    # 8. Exporter deletes document -> removed from both S3 and DB
    del_res = client.delete(f"/api/v1/documents/{doc_id}", headers=exp_headers)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True
    assert ("logiconnect-test-bucket", object_key) not in fake_s3.objects


def test_corrupt_s3_upload_is_rejected_and_cleaned_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _loader, fake_s3 = _setup_env(tmp_path, monkeypatch)
    exp_headers = _bearer("USR-EXP-BAD", StakeholderRole.EXPORTER)

    client.post(
        "/api/v1/planning/generate",
        headers=exp_headers,
        json={
            "exporter_id": "USR-EXP-BAD",
            "shipment_id": "SHP-S3-BAD",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronics",
            "package_count": 10,
            "package_type": "Cartons",
            "total_weight_kg": 500,
            "shipping_mode": "sea",
            "include_llm_summary": False,
        },
    )

    fake_pdf_bytes = b"NOT_A_REAL_PDF"
    presign_res = client.post(
        "/api/v1/shipments/SHP-S3-BAD/documents/presign",
        headers=exp_headers,
        json={
            "filename": "spoofed.pdf",
            "content_type": "application/pdf",
            "file_size": len(fake_pdf_bytes),
        },
    )
    assert presign_res.status_code == 200
    object_key = presign_res.json()["object_key"]

    fake_s3.put_object(
        Bucket="logiconnect-test-bucket",
        Key=object_key,
        Body=fake_pdf_bytes,
        ContentType="application/pdf",
        ServerSideEncryption="AES256",
    )

    confirm_res = client.post(
        "/api/v1/shipments/SHP-S3-BAD/documents/confirm",
        headers=exp_headers,
        json={
            "object_key": object_key,
            "filename": "spoofed.pdf",
            "content_type": "application/pdf",
            "file_size": len(fake_pdf_bytes),
        },
    )
    assert confirm_res.status_code == 400
    # Orphaned invalid S3 object must be deleted automatically
    assert ("logiconnect-test-bucket", object_key) not in fake_s3.objects
