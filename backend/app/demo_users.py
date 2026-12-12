"""Seeded demo user store and authentication helpers for development/demo login."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.config import BACKEND_ROOT
from app.schemas import StakeholderRole


class DemoLoginRequest(BaseModel):
    """Request payload for POST /auth/demo-login (client cannot supply role)."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=200)


class DemoLoginResponse(BaseModel):
    """Response payload containing a server-signed JWT and server-authoritative user profile."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_id: str
    email: str
    name: str
    company: str
    role: StakeholderRole
    avatar_initials: str


class DemoUserRecord(BaseModel):
    """Persisted demo user record with server-side role and PBKDF2 password hash."""

    user_id: str
    email: str
    name: str
    company: str
    role: StakeholderRole
    avatar_initials: str
    salt: str
    password_hash: str


# (user_id, email, name, company, role, avatar_initials)
SEEDED_DEMO_USER_SPECS: List[Tuple[str, str, str, str, StakeholderRole, str]] = [
    (
        "USR-EXPORTER-01",
        "demo@exporter.com",
        "Ananya Sundaram",
        "Kaveri Spices & Botanicals Pvt. Ltd.",
        StakeholderRole.EXPORTER,
        "AS",
    ),
    (
        "USR-FF-A",
        "demo@forwarder.com",
        "Arjun Deshmukh",
        "NordicBridge Logistics Pvt. Ltd.",
        StakeholderRole.FREIGHT_FORWARDER,
        "NB",
    ),
    (
        "USR-CB-1",
        "demo@customs.com",
        "Priya Venkatesh",
        "Chennai Port Clearances",
        StakeholderRole.CUSTOMS_BROKER,
        "PV",
    ),
    (
        "USR-OCB-1",
        "origin-customs@customs.com",
        "Arvind Rajagopal",
        "Chennai Origin Customs House",
        StakeholderRole.ORIGIN_CUSTOMS_BROKER,
        "AR",
    ),
    (
        "USR-DCB-1",
        "dest-customs@customs.com",
        "Katrin Muller",
        "Hamburg Elbe Customs Brokers",
        StakeholderRole.DESTINATION_CUSTOMS_BROKER,
        "KM",
    ),
    (
        "USR-SL-1",
        "demo@shippingline.com",
        "Elena Varghese",
        "Pacific Meridian Shipping Line",
        StakeholderRole.SHIPPING_LINE,
        "EV",
    ),
    (
        "USR-TR-1",
        "demo@transporter.com",
        "Karthik Murugan",
        "Southern Highway Haulage",
        StakeholderRole.TRANSPORTER,
        "KM",
    ),
    (
        "USR-WH-1",
        "demo@warehouse.com",
        "Hendrik Van Der Berg",
        "Chennai ICD & Rotterdam Hub",
        StakeholderRole.WAREHOUSE,
        "HV",
    ),
    (
        "USR-IMP-1",
        "demo@importer.com",
        "Lukas Weber",
        "Rheinland Botanicals GmbH",
        StakeholderRole.IMPORTER,
        "LW",
    ),
    # Secondary demo personas used in ecosystem directory workflows
    (
        "USR-FF-A",
        "forwarder-a@forwarder.com",
        "Arjun Deshmukh",
        "NordicBridge Logistics Pvt. Ltd.",
        StakeholderRole.FREIGHT_FORWARDER,
        "NB",
    ),
    (
        "USR-FF-B",
        "forwarder-b@forwarder.com",
        "Meera Nair",
        "Coromandel Global Freight",
        StakeholderRole.FREIGHT_FORWARDER,
        "CG",
    ),
    (
        "USR-FF-C",
        "forwarder-c@forwarder.com",
        "Vikram Menon",
        "Apex Meridian Shipping & Forwarding",
        StakeholderRole.FREIGHT_FORWARDER,
        "AM",
    ),
    (
        "USR-CB-2",
        "customs-b@customs.com",
        "Suresh Kulkarni",
        "Bharati Port Clearances LLP",
        StakeholderRole.CUSTOMS_BROKER,
        "BP",
    ),
    (
        "USR-TR-2",
        "transporter-b@transporter.com",
        "Rohan Patwardhan",
        "WestCoast Container Movers",
        StakeholderRole.TRANSPORTER,
        "WC",
    ),
    (
        "USR-SL-2",
        "liner-b@shippingline.com",
        "Elena Varghese",
        "EuroAsia Container Express",
        StakeholderRole.SHIPPING_LINE,
        "EA",
    ),
    (
        "USR-WH-2",
        "warehouse-eu@warehouse.com",
        "Hendrik Van Der Berg",
        "Rotterdam Maasvlakte Distribution Hub",
        StakeholderRole.WAREHOUSE,
        "RM",
    ),
    (
        "USR-AIR-1",
        "demo@airline.com",
        "Ananya Krishnan",
        "IndoSky Air Cargo Operations",
        StakeholderRole.AIRLINE,
        "AK",
    ),
    (
        "USR-GHA-1",
        "demo@groundhandler.com",
        "Prakash Nair",
        "Chennai Air Cargo Terminal GHA",
        StakeholderRole.GROUND_HANDLER,
        "PN",
    ),
    (
        "USR-DA-1",
        "demo@destagent.com",
        "Stefan Becker",
        "Frankfurt Air & Port Destination Agent",
        StakeholderRole.DESTINATION_AGENT,
        "SB",
    ),
    (
        "USR-ADM-1",
        "demo@admin.com",
        "Platform Administrator",
        "LogiConnect Operations Desk",
        StakeholderRole.ADMIN,
        "AD",
    ),
]


def _default_state_dir() -> Path:
    raw = os.getenv("STATE_DIR", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else BACKEND_ROOT / p
    data_raw = os.getenv("DATA_DIR", "").strip() or "data"
    data_path = Path(data_raw)
    if not data_path.is_absolute():
        data_path = BACKEND_ROOT / data_path
    return data_path / "state"


def get_demo_users_store_path(state_dir: Optional[Path] = None) -> Path:
    base = state_dir if state_dir is not None else _default_state_dir()
    return Path(base) / "demo_users.json"


def hash_demo_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        100_000,
    ).hex()
    return actual_salt, digest


def verify_demo_password(password: str, salt: str, expected_hash: str) -> bool:
    _, candidate = hash_demo_password(password, salt=salt)
    return hmac.compare_digest(candidate, expected_hash)


def build_seeded_demo_users(password: Optional[str] = None) -> List[DemoUserRecord]:
    raw_password = password if password is not None else os.getenv("DEMO_USER_PASSWORD", "demo1234")
    records: List[DemoUserRecord] = []
    for user_id, email, name, company, role, initials in SEEDED_DEMO_USER_SPECS:
        salt, pw_hash = hash_demo_password(raw_password)
        records.append(
            DemoUserRecord(
                user_id=user_id,
                email=email.strip().lower(),
                name=name,
                company=company,
                role=role,
                avatar_initials=initials,
                salt=salt,
                password_hash=pw_hash,
            )
        )
    return records


def seed_demo_users(
    state_dir: Optional[Path] = None,
    password: Optional[str] = None,
) -> List[DemoUserRecord]:
    """Persist seeded demo users (one per StakeholderRole plus demo personas) to demo_users.json."""
    target = get_demo_users_store_path(state_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    records = build_seeded_demo_users(password=password)
    payload = [r.model_dump(mode="json") for r in records]
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(target)
    return records


def load_demo_users(state_dir: Optional[Path] = None) -> List[DemoUserRecord]:
    target = get_demo_users_store_path(state_dir)
    if not target.exists():
        return seed_demo_users(state_dir=state_dir)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return seed_demo_users(state_dir=state_dir)
    return [DemoUserRecord.model_validate(item) for item in raw]


def authenticate_demo_user(
    email: str,
    password: str,
    state_dir: Optional[Path] = None,
) -> Optional[DemoUserRecord]:
    clean_email = email.strip().lower()
    if not clean_email or not password:
        return None
    for user in load_demo_users(state_dir=state_dir):
        if user.email.lower() == clean_email and verify_demo_password(
            password, user.salt, user.password_hash
        ):
            return user
    return None
