"""Unit tests for app.recommendation_scorer."""

from __future__ import annotations

import pytest

from app.recommendation_scorer import (
    PartnerScoringWeights,
    PortScoringWeights,
    RecommendationScorer,
    RouteScoringWeights,
)
from app.schemas import (
    AvailabilityStatus,
    ContactInfo,
    PartnerRecord,
    PartnerServiceType,
    PortRecord,
    PortType,
    RouteRecord,
    RouteType,
    VerificationStatus,
)


def test_score_normalization_and_transparent_breakdown() -> None:
    """Custom unnormalized weights are normalized to 1.0 and total_score stays in [0, 100]."""
    scorer = RecommendationScorer(
        port_weights=PortScoringWeights(
            geographic_suitability=3.0,
            cargo_compatibility=3.0,
            service_coverage=2.0,
            route_connectivity=1.0,
            verification_status=1.0,
        ),
        route_weights=RouteScoringWeights(),
        partner_weights=PartnerScoringWeights(),
    )
    port = PortRecord(
        port_id="PORT-TEST",
        port_code="TST",
        name="Test Verified Port",
        city="Chennai",
        state_or_region="Tamil Nadu",
        country="India",
        port_type=PortType.SEA,
        latitude=13.08,
        longitude=80.29,
        supported_cargo_types=["electronics"],
        services=["FCL", "LCL"],
        verified=True,
        data_source="verified",
    )

    breakdown, confidence = scorer.score_port(
        port=port,
        geographic_score=120.0,  # intentionally > 100 to verify clamping
        cargo_score=90.0,
        mode_and_service_score=80.0,
        connectivity_score=70.0,
        reason_notes=["close proximity", "supports electronics"],
        has_distance=True,
    )

    assert sum(breakdown.weights.values()) == pytest.approx(1.0, abs=1e-3)
    assert breakdown.geographic_suitability == 100.0
    assert 0.0 <= breakdown.total_score <= 100.0
    assert breakdown.is_advisory is True
    assert "not a guarantee" in breakdown.scoring_disclaimer.lower()
    assert "close proximity" in breakdown.explanation
    assert confidence == pytest.approx(0.95)


def test_fictional_demo_partner_never_receives_verified_or_availability_credit() -> None:
    """Even if misconfigured flags are passed, is_fictional_demo=True receives 0 verification/availability credit."""
    scorer = RecommendationScorer()

    fictional_partner = PartnerRecord(
        partner_id="PTR-DEMO",
        organization_name="Fake Verified Co (Fictional Demo)",
        service_type=PartnerServiceType.FREIGHT_FORWARDER,
        service_areas=["Chennai"],
        supported_port_ids=["PORT-INMAA"],
        supported_port_codes=["INMAA"],
        supported_cargo_types=["electronics"],
        certifications=["FIATA"],
        verification_status=VerificationStatus.VERIFIED,
        contact_info=ContactInfo(email="demo@example.com"),
        availability_status=AvailabilityStatus.AVAILABLE,
        is_fictional_demo=True,
        data_source="demo",
    )
    verified_partner = fictional_partner.model_copy(
        update={
            "partner_id": "PTR-REAL",
            "organization_name": "Verified Partner Ltd",
            "is_fictional_demo": False,
            "data_source": "verified",
        }
    )

    demo_bd, demo_conf = scorer.score_partner(
        partner=fictional_partner,
        geographic_score=90.0,
        cargo_score=100.0,
        service_coverage_score=85.0,
        reason_notes=["demo record"],
    )
    real_bd, real_conf = scorer.score_partner(
        partner=verified_partner,
        geographic_score=90.0,
        cargo_score=100.0,
        service_coverage_score=85.0,
        reason_notes=["verified record"],
    )

    assert demo_bd.verification_status == 0.0
    assert demo_bd.availability == 0.0
    assert real_bd.verification_status == 100.0
    assert real_bd.availability == 100.0
    assert real_bd.total_score > demo_bd.total_score
    assert real_conf > demo_conf


def test_unverified_route_receives_zero_verification_score() -> None:
    scorer = RecommendationScorer()
    route = RouteRecord(
        route_id="RTE-DEMO",
        origin_port_id="PORT-INMAA",
        destination_port_id="PORT-SGSIN",
        origin_port_code="INMAA",
        destination_port_code="SGSIN",
        mode="sea",
        route_type=RouteType.DIRECT,
        verified=False,
        data_source="demo",
    )
    breakdown, confidence = scorer.score_route(
        route=route,
        connectivity_score=95.0,
        service_coverage_score=60.0,
        geographic_score=95.0,
        cargo_score=95.0,
        reason_notes=["demo direct route"],
    )
    assert breakdown.verification_status == 0.0
    assert 0.0 <= breakdown.total_score <= 100.0
    assert confidence < 0.6
