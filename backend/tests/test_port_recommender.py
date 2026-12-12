"""Unit tests for app.port_recommender."""

from __future__ import annotations

from app.data_loader import LogisticsDataLoader
from app.port_recommender import PortRecommender
from app.schemas import PortType


def test_chennai_to_singapore_sea_port_recommendations() -> None:
    """Finds Chennai-area origin seaports and Port of Singapore as destination."""
    recommender = PortRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_ports(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="sea",
        cargo_category="electronics",
        load_type_hint="Advisory only: LCL",
    )

    origin_codes = [p.port_code for p in result.origin_ports]
    dest_codes = [p.port_code for p in result.destination_ports]

    assert "INMAA" in origin_codes
    assert any(code in origin_codes for code in ("INENR", "INKAT"))
    assert all(p.port_type == PortType.SEA for p in result.origin_ports)
    assert all(p.distance_km is not None for p in result.origin_ports)
    assert result.origin_ports[0].port_code == "INMAA"

    assert dest_codes == ["SGSIN"]
    assert result.destination_ports[0].port_name == "Port of Singapore"
    assert result.destination_ports[0].data_source == "demo"
    assert result.destination_ports[0].verified is False


def test_air_mode_filtering_returns_airports_only() -> None:
    recommender = PortRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_ports(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="air",
        cargo_category="electronics",
    )

    assert [p.port_code for p in result.origin_ports] == ["MAA"]
    assert [p.port_code for p in result.destination_ports] == ["SIN"]
    assert all(p.port_type == PortType.AIR for p in result.origin_ports + result.destination_ports)


def test_unsupported_cargo_types_and_hazardous_filtering() -> None:
    recommender = PortRecommender(LogisticsDataLoader(backend="json"))

    unsupported = recommender.recommend_ports(
        cargo_location="Chennai, India",
        destination="Singapore",
        mode="sea",
        cargo_category="live_animals",
    )
    assert unsupported.origin_ports == []
    assert unsupported.destination_ports == []
    assert any("live_animals" in w for w in unsupported.warnings)

    # Chennai sea ports do not list hazardous_cargo in services, unlike Nhava Sheva (INNSA)
    dg_chennai = recommender.recommend_origin_ports(
        cargo_location="Chennai, India",
        mode="sea",
        cargo_category="electronics",
        hazardous=True,
    )
    assert dg_chennai[0] == []
    assert any("hazardous" in w.lower() for w in dg_chennai[1])


def test_no_matching_ports_for_unknown_location() -> None:
    recommender = PortRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_ports(
        cargo_location="Reykjavik, Iceland",
        destination="Auckland, New Zealand",
        mode="sea",
        cargo_category="electronics",
    )
    assert result.origin_ports == []
    assert result.destination_ports == []
    assert len(result.warnings) >= 2


def test_missing_geographic_coordinates_states_limitation() -> None:
    """When city coordinates are unavailable, distance_km is None and limitation is stated."""
    recommender = PortRecommender(LogisticsDataLoader(backend="json"))

    # Tamil Nadu matches Chennai/Ennore/Kattupalli by region name, but 'Coimbatore' has no coordinates
    origins, warnings = recommender.recommend_origin_ports(
        cargo_location="Coimbatore, Tamil Nadu, India",
        mode="sea",
        cargo_category="electronics",
    )
    assert len(origins) >= 1
    assert all(p.distance_km is None for p in origins)
    assert any("geographic suitability could not be established" in w.lower() for w in warnings)
    assert "geographic suitability could not be established" in origins[0].reason.lower()

    empty_origins, empty_warnings = recommender.recommend_origin_ports(
        cargo_location="",
        mode="sea",
        cargo_category="electronics",
    )
    assert empty_origins == []
    assert any("geographic suitability could not be established" in w.lower() for w in empty_warnings)
