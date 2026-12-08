"""Unit tests for app.shipment_analyzer."""

from __future__ import annotations

from datetime import date

import pytest

from app.schemas import (
    FreightCalculationConfig,
    ShipmentRequest,
    ShipmentValidationConfig,
    ShippingMode,
)
from app.shipment_analyzer import ShipmentAnalyzer


def test_analyze_canonical_chennai_to_singapore_shipment() -> None:
    """100 cartons (60x40x30 cm), 5000 kg, sea: 7.2 CBM -> 7.2 RT, never 7200 kg chargeable weight."""
    analyzer = ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False)
    request = ShipmentRequest(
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

    analysis = analyzer.analyze(request)

    assert analysis.cargo_category == "electronics"
    assert analysis.recommended_mode == "sea"
    assert analysis.dimensions_scope == "per_package"
    assert analysis.total_weight_kg == pytest.approx(5000.0)
    assert analysis.total_weight_tonnes == pytest.approx(5.0)
    assert analysis.total_volume_cbm == pytest.approx(7.2)

    # Air conversion checked separately (never 7,200 kg)
    assert analysis.air_volumetric_weight_kg == pytest.approx(1200.02)
    assert analysis.air_chargeable_weight_kg == pytest.approx(5000.0)
    assert analysis.air_chargeable_weight_kg != pytest.approx(7200.0)

    # Sea LCL W/M: 5 MT vs 7.2 CBM -> 7.2 revenue tonnes
    assert analysis.sea_revenue_tonnes == pytest.approx(7.2)
    assert analysis.sea_wm_basis is not None
    assert "Measurement-governed" in analysis.sea_wm_basis

    assert analysis.load_type_hint is not None
    assert analysis.load_type_hint.startswith("Advisory only:")
    assert "LCL" in analysis.load_type_hint
    assert analysis.missing_information == []
    assert analysis.is_complete_for_planning is True
    assert analysis.warnings == []


def test_sea_weight_governed_wm_and_advisory_fcl_hints() -> None:
    """Dense cargo is weight-governed for sea W/M; >=15 CBM yields advisory FCL hint."""
    analyzer = ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False)

    dense_req = ShipmentRequest(
        exporter_id="EXP010",
        shipment_id="SHP010",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Machinery steel valves",
        package_count=10,
        package_type="Crates",
        total_weight_kg=8000,
        dimensions={"length_cm": 100, "width_cm": 100, "height_cm": 50, "scope": "per_package"},
        cargo_ready_date=date(2026, 12, 20),
        shipping_mode=ShippingMode.SEA,
    )
    dense_analysis = analyzer.analyze(dense_req)
    assert dense_analysis.total_volume_cbm == pytest.approx(5.0)
    assert dense_analysis.total_weight_tonnes == pytest.approx(8.0)
    assert dense_analysis.sea_revenue_tonnes == pytest.approx(8.0)
    assert dense_analysis.sea_wm_basis is not None
    assert "Weight-governed" in dense_analysis.sea_wm_basis

    fcl_req = ShipmentRequest(
        exporter_id="EXP011",
        shipment_id="SHP011",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Textile cartons",
        package_count=100,
        package_type="Cartons",
        total_weight_kg=6000,
        dimensions={"length_cm": 2000, "width_cm": 100, "height_cm": 100, "scope": "total_shipment"},
        cargo_ready_date=date(2026, 12, 20),
        shipping_mode=ShippingMode.SEA,
    )
    fcl_analysis = analyzer.analyze(fcl_req)
    assert fcl_analysis.dimensions_scope == "total_shipment"
    assert fcl_analysis.total_volume_cbm == pytest.approx(20.0)
    assert fcl_analysis.load_type_hint is not None
    assert "Advisory only:" in fcl_analysis.load_type_hint
    assert "not a guaranteed fit" in fcl_analysis.load_type_hint


def test_air_calculations_and_configurable_conversion_factor() -> None:
    """Air chargeable weight uses max(gross, volumetric) and respects configurable factor."""
    default_analyzer = ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False)

    # Bulky light air shipment: 2.0 CBM, 120 kg -> volumetric 333.34 kg > 120 kg
    bulky_air_req = ShipmentRequest(
        exporter_id="EXP002",
        shipment_id="SHP002",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Diagnostic medical kits",
        package_count=20,
        package_type="Cartons",
        total_weight_kg=120,
        dimensions={"length_cm": 50, "width_cm": 50, "height_cm": 40},
        cargo_ready_date=date(2026, 12, 15),
        urgency="urgent",
    )
    default_air = default_analyzer.analyze(bulky_air_req)
    assert default_air.recommended_mode == "air"
    assert default_air.total_volume_cbm == pytest.approx(2.0)
    assert default_air.air_volumetric_weight_kg == pytest.approx(333.34)
    assert default_air.air_chargeable_weight_kg == pytest.approx(333.34)

    # Express courier 5000 cm3/kg convention -> 200 kg/CBM
    express_analyzer = ShipmentAnalyzer(
        freight_config=FreightCalculationConfig(air_volumetric_factor_kg_per_cbm=200.0),
        reference_date=date(2026, 12, 8),
        llm_enabled=False,
    )
    express_air = express_analyzer.analyze(bulky_air_req)
    assert express_air.air_volumetric_weight_kg == pytest.approx(400.0)
    assert express_air.air_chargeable_weight_kg == pytest.approx(400.0)


def test_per_package_dimensions_without_package_count_edge_case() -> None:
    """When per_package dimensions lack package_count, volume is omitted with a clear warning."""
    analyzer = ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False)
    req = ShipmentRequest(
        exporter_id="EXP012",
        shipment_id="SHP012",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Electronic sensors",
        total_weight_kg=300,
        dimensions={"length_cm": 60, "width_cm": 40, "height_cm": 30, "scope": "per_package"},
        shipping_mode=ShippingMode.SEA,
    )
    analysis = analyzer.analyze(req)

    assert analysis.total_volume_cbm is None
    assert analysis.air_volumetric_weight_kg is None
    assert analysis.air_chargeable_weight_kg == pytest.approx(300.0)
    assert analysis.sea_revenue_tonnes == pytest.approx(0.3)
    assert any("package_count is missing" in w for w in analysis.warnings)


def test_missing_information_and_configurable_validation() -> None:
    strict_config = ShipmentValidationConfig(
        require_package_count=True,
        require_total_weight_kg=True,
        require_cargo_ready_date=True,
    )
    analyzer = ShipmentAnalyzer(validation_config=strict_config, llm_enabled=False)

    minimal_req = ShipmentRequest(
        exporter_id="EXP004",
        shipment_id="SHP004",
        cargo_location="Chennai, India",
        destination="Singapore",
        product_description="Cotton garments",
    )
    analysis = analyzer.analyze(minimal_req)

    assert analysis.cargo_category == "textiles"
    assert analysis.is_complete_for_planning is False
    assert set(analysis.missing_information) == {
        "package_count",
        "package_type",
        "total_weight_kg",
        "dimensions",
        "cargo_ready_date",
        "shipping_mode",
    }
    assert len(analysis.clarification_questions) == 6


def test_warnings_for_past_ready_date_heavy_air_and_dg() -> None:
    analyzer = ShipmentAnalyzer(reference_date=date(2026, 12, 8), llm_enabled=False)
    req = ShipmentRequest(
        exporter_id="EXP005",
        shipment_id="SHP005",
        cargo_location="Mumbai, India",
        destination="Dubai, UAE",
        product_description="Industrial solvent drums",
        total_weight_kg=2500,
        cargo_ready_date=date(2026, 12, 1),
        shipping_mode=ShippingMode.AIR,
        hazardous=True,
    )
    analysis = analyzer.analyze(req)

    assert analysis.cargo_category == "chemicals"
    assert any("cost-effective" in w for w in analysis.warnings)
    assert any("IATA Dangerous Goods" in w for w in analysis.warnings)
    assert any("earlier than" in w for w in analysis.warnings)
    assert any("MSDS" in w for w in analysis.warnings)
