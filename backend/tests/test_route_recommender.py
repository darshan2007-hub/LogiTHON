"""Unit tests for app.route_recommender."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.data_loader import LogisticsDataLoader
from app.route_recommender import InvalidPortReferenceError, RouteRecommender
from app.schemas import RouteType


def test_chennai_to_singapore_sea_routes_direct_and_transshipment() -> None:
    """Returns direct and transshipment sea corridors with null unverified schedules."""
    recommender = RouteRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_routes(
        origin_port_ids=["PORT-INMAA", "PORT-INKAT", "PORT-INENR"],
        destination_port_ids=["PORT-SGSIN"],
        mode="sea",
        cargo_category="electronics",
    )

    route_ids = [r.route_id for r in result.routes]
    assert route_ids == ["RTE-INMAA-SGSIN-01", "RTE-INKAT-SGSIN-01", "RTE-INENR-SGSIN-01"]

    # Direct routes outrank transshipment route
    assert result.routes[0].route_type == RouteType.DIRECT
    assert result.routes[-1].route_type == RouteType.TRANSSHIPMENT
    assert result.routes[-1].transshipment_ports == ["MYPKG"]

    # Unverified demo routes never invent transit times or frequencies
    for rec in result.routes:
        assert rec.verified is False
        assert rec.data_source == "demo"
        assert rec.estimated_transit_days_min is None
        assert rec.estimated_transit_days_max is None
        assert rec.service_frequency is None
        assert any("not verified" in w.lower() for w in rec.warnings)


def test_air_mode_route_filtering() -> None:
    recommender = RouteRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_routes(
        origin_port_ids=["PORT-MAA-AIR"],
        destination_port_ids=["PORT-SIN-AIR"],
        mode="air",
        cargo_category="electronics",
    )
    assert len(result.routes) == 1
    assert result.routes[0].route_id == "RTE-MAA-SIN-AIR-01"
    assert result.routes[0].mode == "air"


def test_no_matching_routes() -> None:
    recommender = RouteRecommender(LogisticsDataLoader(backend="json"))
    result = recommender.recommend_routes(
        origin_port_ids=["PORT-INNSA"],
        destination_port_ids=["PORT-SGSIN"],
        mode="sea",
        cargo_category="electronics",
    )
    assert result.routes == []
    assert any("No matching sea routes" in w for w in result.warnings)


def test_invalid_port_references_raise_and_corrupt_dataset_routes_skipped(tmp_path: Path) -> None:
    recommender = RouteRecommender(LogisticsDataLoader(backend="json"))

    with pytest.raises(InvalidPortReferenceError, match="Invalid port_id"):
        recommender.recommend_routes(
            origin_port_ids=["PORT-DOES-NOT-EXIST"],
            destination_port_ids=["PORT-SGSIN"],
            mode="sea",
        )

    # Copy valid ports/partners, inject a route referencing a missing port_id
    src_data = Path(__file__).resolve().parent.parent / "data"
    (tmp_path / "ports.json").write_text((src_data / "ports.json").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "partners.json").write_text((src_data / "partners.json").read_text(encoding="utf-8"), encoding="utf-8")
    corrupt_routes = {
        "records": [
            {
                "route_id": "RTE-BROKEN-01",
                "origin_port_id": "PORT-INMAA",
                "destination_port_id": "PORT-UNKNOWN",
                "origin_port_code": "INMAA",
                "destination_port_code": "UNK",
                "mode": "sea",
                "route_type": "direct",
                "transshipment_port_ids": [],
                "transshipment_ports": [],
                "transshipment_count": 0,
                "verified": False,
                "data_source": "demo",
            }
        ]
    }
    (tmp_path / "routes.json").write_text(json.dumps(corrupt_routes), encoding="utf-8")

    corrupt_recommender = RouteRecommender(LogisticsDataLoader(backend="json", data_dir=tmp_path))
    result = corrupt_recommender.recommend_routes(
        origin_port_ids=["PORT-INMAA"],
        destination_port_ids=["PORT-UNKNOWN"],
        mode="sea",
        validate_port_ids=False,
    )
    assert result.routes == []
    assert any("unknown destination_port_id" in w for w in result.warnings)
