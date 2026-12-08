"""Permanent Stage 1 schema and demo dataset validation tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import (
    AvailabilityStatus,
    PartnerRecord,
    PartnerRecommendation,
    PartnerServiceType,
    PortRecord,
    PortRecommendation,
    PortType,
    RouteRecord,
    RouteRecommendation,
    ScoreBreakdown,
    ShipmentRequest,
    VerificationStatus,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load_records(filename: str) -> list[dict]:
    with (DATA_DIR / filename).open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return payload["records"]


def test_ports_dataset_positive_validation() -> None:
    """All demo ports validate, have unique IDs/codes, and distinguish sea vs air."""
    ports = [PortRecord(**row) for row in _load_records("ports.json")]

    assert len(ports) >= 2
    assert len({p.port_id for p in ports}) == len(ports)
    assert len({p.port_code for p in ports}) == len(ports)
    assert any(p.port_type == PortType.SEA for p in ports)
    assert any(p.port_type == PortType.AIR for p in ports)
    assert all(p.data_source == "demo" for p in ports)


def test_routes_dataset_positive_validation_and_referential_integrity() -> None:
    """All demo routes reference valid port IDs/codes and do not invent schedules."""
    ports = [PortRecord(**row) for row in _load_records("ports.json")]
    port_by_id = {p.port_id: p for p in ports}
    routes = [RouteRecord(**row) for row in _load_records("routes.json")]

    assert len(routes) >= 1
    assert len({r.route_id for r in routes}) == len(routes)

    for route in routes:
        assert route.origin_port_id in port_by_id
        assert route.destination_port_id in port_by_id
        origin_port = port_by_id[route.origin_port_id]
        dest_port = port_by_id[route.destination_port_id]

        assert origin_port.port_code == route.origin_port_code
        assert dest_port.port_code == route.destination_port_code
        assert origin_port.port_type.value == route.mode
        assert dest_port.port_type.value == route.mode

        for tp_id, tp_code in zip(route.transshipment_port_ids, route.transshipment_ports):
            assert tp_id in port_by_id
            assert port_by_id[tp_id].port_code == tp_code

        if not route.verified:
            assert route.estimated_transit_days_min is None
            assert route.estimated_transit_days_max is None
            assert route.service_frequency is None


def test_partners_dataset_positive_validation() -> None:
    """All demo partners cover all 4 roles, reference valid ports, and stay unverified."""
    ports = [PortRecord(**row) for row in _load_records("ports.json")]
    port_by_id = {p.port_id: p for p in ports}
    partners = [PartnerRecord(**row) for row in _load_records("partners.json")]

    assert len(partners) >= 4
    assert len({p.partner_id for p in partners}) == len(partners)
    assert {p.service_type for p in partners} == set(PartnerServiceType)

    for partner in partners:
        assert partner.is_fictional_demo is True
        assert partner.data_source == "demo"
        assert partner.verification_status == VerificationStatus.DEMO_UNVERIFIED
        assert partner.availability_status == AvailabilityStatus.UNVERIFIED
        assert "(Fictional Demo)" in partner.organization_name
        assert len(partner.service_areas) >= 1
        for pid, pcode in zip(partner.supported_port_ids, partner.supported_port_codes):
            assert pid in port_by_id
            assert port_by_id[pid].port_code == pcode


def test_shipment_request_positive_validation() -> None:
    """The canonical LogiTHON exporter scenario validates cleanly."""
    req = ShipmentRequest(
        exporter_id="EXP001",
        shipment_id="SHP001",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Electronic components",
        package_count=100,
        package_type="Cartons",
        total_weight_kg=5000,
        dimensions={"length_cm": 60, "width_cm": 40, "height_cm": 30},
        cargo_ready_date="2026-12-20",
        shipping_mode="sea",
    )

    assert req.exporter_id == "EXP001"
    assert req.shipment_id == "SHP001"
    assert req.dimensions is not None
    assert req.dimensions.unit_volume_cbm == pytest.approx(0.072)


def test_match_score_consistency_and_advisory_breakdown() -> None:
    """All recommendation schemas expose match_score consistently and mark scores advisory."""
    for model_cls in (PortRecommendation, RouteRecommendation, PartnerRecommendation):
        assert "match_score" in model_cls.model_fields
        assert "score" not in model_cls.model_fields

    breakdown = ScoreBreakdown(
        geographic_suitability=90.0,
        cargo_compatibility=85.0,
        service_coverage=80.0,
        route_connectivity=85.0,
        verification_status=30.0,
        availability=0.0,
        total_score=72.0,
        explanation="Demo heuristic breakdown",
    )
    assert breakdown.is_advisory is True
    assert "not a guarantee" in breakdown.scoring_disclaimer.lower()


@pytest.mark.parametrize(
    ("factory", "description"),
    [
        (
            lambda: ShipmentRequest(
                exporter_id="EXP001",
                shipment_id="SHP001",
                cargo_location=" a",
                destination="Singapore",
                product_description="Electronics",
            ),
            "padded short cargo_location",
        ),
        (
            lambda: ShipmentRequest(
                exporter_id="EXP001",
                shipment_id="SHP001",
                cargo_location="Chennai",
                destination="Singapore",
                product_description="Electronics",
                package_type="   ",
            ),
            "whitespace-only package_type",
        ),
        (
            lambda: PortRecord(
                port_id="P1",
                port_code="TST",
                name="Test Port",
                city="Chennai",
                state_or_region="TN",
                country="India",
                port_type="sea",
                latitude=95.0,
                longitude=80.0,
            ),
            "out-of-range latitude",
        ),
        (
            lambda: RouteRecord(
                route_id="R1",
                origin_port_id="P1",
                destination_port_id="P1",
                origin_port_code="AAA",
                destination_port_code="BBB",
                mode="sea",
                route_type="direct",
            ),
            "self-loop route origin equals destination",
        ),
        (
            lambda: RouteRecord(
                route_id="R2",
                origin_port_id="P1",
                destination_port_id="P2",
                origin_port_code="AAA",
                destination_port_code="BBB",
                mode="sea",
                route_type="direct",
                estimated_transit_days_min=10,
                estimated_transit_days_max=5,
            ),
            "transit max less than min",
        ),
    ],
)
def test_negative_validation_cases(factory, description: str) -> None:
    """Invalid schema inputs are rejected with Pydantic ValidationError."""
    with pytest.raises(ValidationError, match=r".*"):
        factory()
