"""Tests for seeded demo users and POST /auth/demo-login JWT issuance."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader, verify_signed_user_token
from app.config import BACKEND_ROOT
from app.data_loader import LogisticsDataLoader
from app.demo_users import seed_demo_users
from app.schemas import StakeholderRole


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


def test_seed_demo_users_covers_every_stakeholder_role(tmp_path: Path) -> None:
    records = seed_demo_users(state_dir=tmp_path)
    seeded_roles = {r.role for r in records}
    for role in StakeholderRole:
        assert role in seeded_roles, f"Missing seeded demo user for role {role.value}"


def test_demo_login_disabled_by_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ALLOW_DEMO_LOGIN", raising=False)
    monkeypatch.setenv("USER_AUTH_SECRET", "demo-test-secret")
    seed_demo_users(state_dir=tmp_path / "state")
    client = _make_client(tmp_path)

    res = client.post(
        "/auth/demo-login",
        json={"email": "demo@exporter.com", "password": "demo1234"},
    )
    assert res.status_code == 403


def test_demo_login_rejects_client_supplied_role(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ALLOW_DEMO_LOGIN", "true")
    monkeypatch.setenv("USER_AUTH_SECRET", "demo-test-secret")
    seed_demo_users(state_dir=tmp_path / "state")
    client = _make_client(tmp_path)

    res = client.post(
        "/auth/demo-login",
        json={
            "email": "demo@exporter.com",
            "password": "demo1234",
            "role": "freight_forwarder",
        },
    )
    assert res.status_code == 422


def test_demo_login_issues_verified_jwt_with_server_role(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ALLOW_DEMO_LOGIN", "true")
    monkeypatch.setenv("USER_AUTH_SECRET", "demo-test-secret")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_USER_IMPERSONATION", "false")
    seed_demo_users(state_dir=tmp_path / "state")
    client = _make_client(tmp_path)

    bad = client.post(
        "/auth/demo-login",
        json={"email": "demo@exporter.com", "password": "wrong-password"},
    )
    assert bad.status_code == 401

    res = client.post(
        "/auth/demo-login",
        json={"email": "demo@forwarder.com", "password": "demo1234"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "freight_forwarder"
    assert body["user_id"] == "USR-FF-A"

    claims = verify_signed_user_token(body["access_token"], secret="demo-test-secret")
    assert claims["sub"] == "USR-FF-A"
    assert claims["role"] == "freight_forwarder"

    # Also works on /api/v1/auth/demo-login and authenticates protected endpoints in production mode
    exp_res = client.post(
        "/api/v1/auth/demo-login",
        json={"email": "demo@exporter.com", "password": "demo1234"},
    )
    assert exp_res.status_code == 200
    exp_token = exp_res.json()["access_token"]

    plan_res = client.post(
        "/api/v1/planning/generate",
        headers={"Authorization": f"Bearer {exp_token}"},
        json={
            "exporter_id": "USR-EXPORTER-01",
            "shipment_id": "SHP-DEMO-001",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronic components",
            "package_count": 100,
            "package_type": "Cartons",
            "total_weight_kg": 5000,
            "cargo_ready_date": "2026-12-20",
            "shipping_mode": "sea",
            "include_llm_summary": False,
        },
    )
    assert plan_res.status_code == 200
    assert plan_res.json()["shipment_id"] == "SHP-DEMO-001"
