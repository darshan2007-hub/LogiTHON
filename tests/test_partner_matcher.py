"""Unit tests for app.partner_matcher."""

from __future__ import annotations

from app.data_loader import LogisticsDataLoader
from app.partner_matcher import PartnerMatcher
from app.schemas import AvailabilityStatus, VerificationStatus


def test_chennai_to_singapore_sea_partners_all_roles() -> None:
    """Discovers partners across all 4 required roles for Chennai -> Singapore electronics."""
    matcher = PartnerMatcher(LogisticsDataLoader(backend="json"))
    result = matcher.match_partners(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="sea",
        cargo_category="electronics",
        origin_port_ids=["PORT-INMAA", "PORT-INENR", "PORT-INKAT"],
        destination_port_ids=["PORT-SGSIN"],
    )

    groups = result.partners
    assert len(groups.freight_forwarders) >= 1
    assert len(groups.origin_customs_brokers) >= 1
    assert len(groups.destination_customs_brokers) >= 1
    assert len(groups.transporters) >= 1

    # Fictional demo transparency across every matched partner
    all_recs = (
        groups.freight_forwarders
        + groups.origin_customs_brokers
        + groups.destination_customs_brokers
        + groups.transporters
    )
    for rec in all_recs:
        assert rec.is_fictional_demo is True
        assert rec.data_source == "demo"
        assert rec.verification_status == VerificationStatus.DEMO_UNVERIFIED
        assert rec.availability_status == AvailabilityStatus.UNVERIFIED
        assert rec.score_breakdown.verification_status == 0.0
        assert rec.score_breakdown.availability == 0.0
        assert "fictional demo" in rec.reason.lower()

    assert any("fictional demo records" in w.lower() for w in result.warnings)


def test_air_mode_partner_matching_prefers_iata_certified() -> None:
    matcher = PartnerMatcher(LogisticsDataLoader(backend="json"))
    result = matcher.match_partners(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="air",
        cargo_category="electronics",
        origin_port_ids=["PORT-MAA-AIR"],
        destination_port_ids=["PORT-SIN-AIR"],
    )
    ff = result.partners.freight_forwarders
    assert len(ff) >= 1
    assert ff[0].partner_id == "PTR-FF-003"
    assert "IATA" in ff[0].certifications


def test_no_matching_partners_for_unsupported_cargo_or_corridor() -> None:
    matcher = PartnerMatcher(LogisticsDataLoader(backend="json"))

    unsupported = matcher.match_partners(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="sea",
        cargo_category="live_animals",
        origin_port_ids=["PORT-INMAA"],
        destination_port_ids=["PORT-SGSIN"],
    )
    assert unsupported.partners.freight_forwarders == []
    assert unsupported.partners.origin_customs_brokers == []
    assert unsupported.partners.destination_customs_brokers == []
    assert unsupported.partners.transporters == []
    assert len(unsupported.warnings) == 4

    unserved_corridor = matcher.match_partners(
        cargo_location="Reykjavik, Iceland",
        destination="Auckland, New Zealand",
        mode="sea",
        cargo_category="electronics",
    )
    assert unserved_corridor.partners.freight_forwarders == []
    assert unserved_corridor.partners.transporters == []
