"""Unit and orchestration tests for app.planning_agent."""

from __future__ import annotations

from datetime import date

import pytest

from app.data_loader import LogisticsDataLoader
from app.planning_agent import LogisticsPlanningAgent, PlanningAgentError
from app.schemas import (
    AvailabilityStatus,
    DataSourceType,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentRequest,
    ShipmentValidationConfig,
    ShippingMode,
    VerificationStatus,
)
from app.shipment_analyzer import ShipmentAnalyzer


def test_chennai_to_singapore_sea_shipment_plan() -> None:
    """Case 1, 9, 10, 11, 16: End-to-end Chennai -> Singapore sea plan with all safeguards."""
    agent = LogisticsPlanningAgent(
        data_loader=LogisticsDataLoader(backend="json"),
        analyzer=ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False),
        llm_enabled=False,
    )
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
        cargo_ready_date=date(2026, 12, 20),
        shipping_mode=ShippingMode.SEA,
    )

    plan = agent.generate_plan(req)

    assert isinstance(plan, LogisticsPlanResponse)
    assert plan.shipment_id == "SHP001"
    assert plan.planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED
    assert plan.data_source == DataSourceType.DEMO
    assert plan.shipment_analysis.cargo_category == "electronics"
    assert plan.shipment_analysis.recommended_mode == "sea"
    assert plan.shipment_analysis.total_volume_cbm == pytest.approx(7.2)
    assert plan.shipment_analysis.sea_revenue_tonnes == pytest.approx(7.2)

    assert len(plan.origin_port_recommendations) >= 2
    assert len(plan.destination_port_recommendations) == 1
    assert len(plan.route_recommendations) == 3

    # Case 9: unverified route schedules remain null
    for route in plan.route_recommendations:
        assert route.verified is False
        assert route.estimated_transit_days_min is None
        assert route.estimated_transit_days_max is None
        assert route.service_frequency is None

    # Case 10: fictional partners remain clearly marked
    groups = plan.partner_recommendations
    all_partners = (
        groups.freight_forwarders
        + groups.origin_customs_brokers
        + groups.destination_customs_brokers
        + groups.transporters
    )
    assert len(all_partners) >= 4
    for partner in all_partners:
        assert partner.is_fictional_demo is True
        assert partner.verification_status == VerificationStatus.DEMO_UNVERIFIED
        assert partner.availability_status == AvailabilityStatus.UNVERIFIED

    # Case 11: match scores remain advisory
    for rec in [
        *plan.origin_port_recommendations,
        *plan.destination_port_recommendations,
        *plan.route_recommendations,
        *all_partners,
    ]:
        assert rec.score_breakdown.is_advisory is True
        assert "not a guarantee" in rec.score_breakdown.scoring_disclaimer.lower()

    # Case 16: clean JSON roundtrip
    json_str = plan.model_dump_json()
    reloaded = LogisticsPlanResponse.model_validate_json(json_str)
    assert reloaded.shipment_id == "SHP001"


def test_valid_air_shipment_plan() -> None:
    """Case 2: Urgent light pharma cargo routes via Chennai Air (MAA) -> Singapore Changi (SIN)."""
    agent = LogisticsPlanningAgent(
        data_loader=LogisticsDataLoader(backend="json"),
        analyzer=ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False),
        llm_enabled=False,
    )
    req = ShipmentRequest(
        exporter_id="EXP002",
        shipment_id="SHP002",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Diagnostic pharmaceutical kits",
        package_count=10,
        package_type="Cartons",
        total_weight_kg=120,
        dimensions={"length_cm": 50, "width_cm": 40, "height_cm": 30},
        cargo_ready_date=date(2026, 12, 15),
        urgency="urgent",
        temperature_controlled=True,
    )

    plan = agent.generate_plan(req)
    assert plan.planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED
    assert plan.shipment_analysis.recommended_mode == "air"
    assert [p.port_code for p in plan.origin_port_recommendations] == ["MAA"]
    assert [p.port_code for p in plan.destination_port_recommendations] == ["SIN"]
    assert [r.route_id for r in plan.route_recommendations] == ["RTE-MAA-SIN-AIR-01"]


def test_no_matching_origin_or_destination_ports_and_routes() -> None:
    """Cases 4, 5, 6: Handles missing origin ports, missing destination ports, and no routes cleanly."""
    agent = LogisticsPlanningAgent(llm_enabled=False)

    # Case 4: no matching origin ports
    no_origin_req = ShipmentRequest(
        exporter_id="EXP003",
        shipment_id="SHP003",
        cargo_location="Reykjavik, Iceland",
        destination="Singapore",
        product_description="Electronic components",
        total_weight_kg=1000,
        shipping_mode=ShippingMode.SEA,
    )
    no_origin_plan = agent.generate_plan(no_origin_req)
    assert no_origin_plan.planning_status == PlanningStatus.NO_VIABLE_OPTIONS
    assert no_origin_plan.origin_port_recommendations == []
    assert no_origin_plan.route_recommendations == []

    # Case 5: no matching destination ports
    no_dest_req = ShipmentRequest(
        exporter_id="EXP004",
        shipment_id="SHP004",
        cargo_location="Chennai, India",
        destination="Auckland, New Zealand",
        product_description="Electronic components",
        total_weight_kg=1000,
        shipping_mode=ShippingMode.SEA,
    )
    no_dest_plan = agent.generate_plan(no_dest_req)
    assert no_dest_plan.planning_status == PlanningStatus.NO_VIABLE_OPTIONS
    assert len(no_dest_plan.origin_port_recommendations) >= 1
    assert no_dest_plan.destination_port_recommendations == []
    assert no_dest_plan.route_recommendations == []

    # Case 6: valid origin (INMAA) and valid destination (AEJEA), but no direct/transshipment route
    no_route_req = ShipmentRequest(
        exporter_id="EXP005",
        shipment_id="SHP005",
        cargo_location="Chennai, India",
        destination="Dubai, UAE",
        product_description="Electronic components",
        total_weight_kg=3000,
        shipping_mode=ShippingMode.SEA,
    )
    no_route_plan = agent.generate_plan(no_route_req)
    assert len(no_route_plan.origin_port_recommendations) >= 1
    assert [p.port_code for p in no_route_plan.destination_port_recommendations] == ["AEJEA"]
    assert no_route_plan.route_recommendations == []
    assert any("No matching sea routes" in w for w in no_route_plan.warnings)


def test_no_matching_partners_and_missing_coordinates_and_clarification() -> None:
    """Cases 7, 8: Unsupported cargo yields 0 partners; missing coordinates leave distance_km null."""
    agent = LogisticsPlanningAgent(
        analyzer=ShipmentAnalyzer(
            validation_config=ShipmentValidationConfig(require_total_weight_kg=True),
            llm_enabled=False,
        ),
        llm_enabled=False,
    )

    # Case 8: missing coordinates (Coimbatore, Tamil Nadu) and missing weight -> NEEDS_CLARIFICATION
    missing_geo_req = ShipmentRequest(
        exporter_id="EXP006",
        shipment_id="SHP006",
        cargo_location="Coimbatore, Tamil Nadu, India",
        destination="Singapore",
        product_description="Electronic components",
        shipping_mode=ShippingMode.SEA,
    )
    geo_plan = agent.generate_plan(missing_geo_req)
    assert geo_plan.planning_status == PlanningStatus.NEEDS_CLARIFICATION
    assert "total_weight_kg" in geo_plan.shipment_analysis.missing_information
    assert all(p.distance_km is None for p in geo_plan.origin_port_recommendations)
    assert any("geographic suitability could not be established" in w.lower() for w in geo_plan.warnings)

    # Case 7: hazardous electronics from Chennai -> no origin ports support DG and chemicals/hazardous filter
    no_partner_req = ShipmentRequest(
        exporter_id="EXP007",
        shipment_id="SHP007",
        cargo_location="Reykjavik, Iceland",
        destination="Auckland, New Zealand",
        product_description="Industrial chemicals",
        total_weight_kg=2000,
        shipping_mode=ShippingMode.SEA,
    )
    no_partner_plan = agent.generate_plan(no_partner_req)
    groups = no_partner_plan.partner_recommendations
    assert groups.freight_forwarders == []
    assert groups.origin_customs_brokers == []
    assert groups.destination_customs_brokers == []
    assert groups.transporters == []


def test_unexpected_internal_error_raises_planning_agent_error() -> None:
    """Unexpected failures surface explicitly as PlanningAgentError instead of being swallowed."""

    class BrokenAnalyzer(ShipmentAnalyzer):
        def analyze(self, request: ShipmentRequest):  # type: ignore[override]
            raise RuntimeError("boom")

    agent = LogisticsPlanningAgent(analyzer=BrokenAnalyzer(), llm_enabled=False)
    req = ShipmentRequest(
        exporter_id="EXP008",
        shipment_id="SHP008",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Electronic components",
    )
    with pytest.raises(PlanningAgentError, match="Unexpected error"):
        agent.generate_plan(req)
