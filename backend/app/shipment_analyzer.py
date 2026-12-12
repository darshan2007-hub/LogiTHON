"""Shipment analysis module for cargo classification, metrics, mode selection, and clarification checks."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Literal, Optional, Tuple

from app.schemas import (
    FreightCalculationConfig,
    ShipmentAnalysis,
    ShipmentRequest,
    ShipmentValidationConfig,
    ShippingMode,
)

# Canonical cargo categories matching ports.json and partners.json vocabularies
CARGO_CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "electronics": ("electronic", "semiconductor", "pcb", "circuit", "sensor", "chip", "gadget", "laptop"),
    "pharma": ("pharma", "pharmaceutical", "medicine", "vaccine", "medical", "diagnostic"),
    "perishables": ("perishable", "fresh", "fruit", "vegetable", "seafood", "dairy", "flower", "frozen"),
    "automotive": ("auto", "automotive", "vehicle", "car", "engine", "spare part", "tyre", "tire"),
    "textiles": ("textile", "garment", "apparel", "fabric", "cotton", "clothing", "leather"),
    "chemicals": ("chemical", "solvent", "resin", "polymer", "acid", "fertilizer", "paint"),
    "machinery": ("machinery", "machine", "turbine", "compressor", "cnc", "pump", "generator"),
    "industrial_equipment": ("industrial", "steel", "pipe", "equipment", "valve", "hardware"),
}


class ShipmentAnalysisError(Exception):
    """Raised when shipment analysis encounters unrecoverable input errors."""


@dataclass
class _FreightMetrics:
    dimensions_scope: Optional[Literal["per_package", "total_shipment"]]
    total_weight_tonnes: Optional[float]
    total_volume_cbm: Optional[float]
    air_volumetric_weight_kg: Optional[float]
    air_chargeable_weight_kg: Optional[float]
    sea_revenue_tonnes: Optional[float]
    sea_wm_basis: Optional[str]
    freight_calculation_note: str
    load_type_hint: Optional[str]
    warnings: List[str]


class ShipmentAnalyzer:
    """Analyzes exporter shipment requests using deterministic, configurable logistics rules."""

    def __init__(
        self,
        validation_config: Optional[ShipmentValidationConfig] = None,
        freight_config: Optional[FreightCalculationConfig] = None,
        reference_date: Optional[date] = None,
        llm_enabled: Optional[bool] = None,
    ) -> None:
        self.validation_config = validation_config or ShipmentValidationConfig()
        self.freight_config = freight_config or FreightCalculationConfig()
        self.reference_date = reference_date
        if llm_enabled is None:
            self.llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        else:
            self.llm_enabled = llm_enabled

    def classify_cargo(self, product_description: str) -> str:
        """Map a plain-text product description to a canonical cargo category."""
        lowered = product_description.lower()
        for category, keywords in CARGO_CATEGORY_KEYWORDS.items():
            if any(
                re.search(rf"\b{re.escape(keyword)}(?:s|es)?\b", lowered)
                for keyword in keywords
            ):
                return category

        # Optional LLM fallback ONLY for classifying ambiguous descriptions
        if self.llm_enabled:
            inferred = self._classify_cargo_with_llm(product_description)
            if inferred in CARGO_CATEGORY_KEYWORDS or inferred == "general_cargo":
                return inferred

        return "general_cargo"

    def _classify_cargo_with_llm(self, product_description: str) -> Optional[str]:
        """Optional OpenAI-compatible classifier; returns None if unavailable or unconfigured."""
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            return None
        try:
            from openai import OpenAI  # type: ignore import-not-found
        except ImportError:
            return None

        allowed = list(CARGO_CATEGORY_KEYWORDS.keys()) + ["general_cargo"]
        try:
            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            )
            response = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                max_tokens=20,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Classify the cargo description into exactly one category from: "
                            + ", ".join(allowed)
                            + ". Reply with only the category identifier."
                        ),
                    },
                    {"role": "user", "content": product_description},
                ],
            )
            choice = (response.choices[0].message.content or "").strip().lower()
            return choice if choice in allowed else None
        except Exception:
            return None

    def _compute_total_volume_cbm(
        self, request: ShipmentRequest
    ) -> Tuple[Optional[float], Optional[Literal["per_package", "total_shipment"]], List[str]]:
        """Compute total shipment volume in CBM while respecting dimension scope."""
        if request.dimensions is None:
            return None, None, []

        scope = request.dimensions.scope
        warnings: List[str] = []
        if scope == "total_shipment":
            return round(request.dimensions.unit_volume_cbm, 4), scope, warnings

        # scope == "per_package"
        if request.package_count is None:
            warnings.append(
                "Dimensions are marked 'per_package', but package_count is missing; total volume could not be calculated."
            )
            return None, scope, warnings

        total_cbm = round(request.dimensions.unit_volume_cbm * request.package_count, 4)
        return total_cbm, scope, warnings

    def _calculate_freight_metrics(
        self,
        request: ShipmentRequest,
        recommended_mode: Literal["sea", "air"],
        total_volume_cbm: Optional[float],
        dimensions_scope: Optional[Literal["per_package", "total_shipment"]],
    ) -> _FreightMetrics:
        """Compute separate air volumetric/chargeable weight and sea W/M revenue tonnes."""
        cfg = self.freight_config
        warnings: List[str] = []

        total_weight_tonnes: Optional[float] = None
        if request.total_weight_kg is not None:
            total_weight_tonnes = round(request.total_weight_kg / 1000.0, 4)

        # 1) Air freight volumetric & chargeable weight (calculated separately using configured factor)
        air_volumetric_weight_kg: Optional[float] = None
        if total_volume_cbm is not None:
            air_volumetric_weight_kg = round(
                total_volume_cbm * cfg.air_volumetric_factor_kg_per_cbm, 2
            )

        air_chargeable_weight_kg: Optional[float] = None
        if request.total_weight_kg is not None and air_volumetric_weight_kg is not None:
            air_chargeable_weight_kg = round(
                max(request.total_weight_kg, air_volumetric_weight_kg), 2
            )
        elif request.total_weight_kg is not None:
            air_chargeable_weight_kg = round(request.total_weight_kg, 2)
        elif air_volumetric_weight_kg is not None:
            air_chargeable_weight_kg = air_volumetric_weight_kg

        # 2) Sea LCL Weight/Measurement (W/M) calculation in metric/revenue tonnes
        sea_revenue_tonnes: Optional[float] = None
        sea_wm_basis: Optional[str] = None
        if total_weight_tonnes is not None and total_volume_cbm is not None:
            volume_tonnes_equiv = total_volume_cbm / cfg.sea_cbm_per_metric_tonne
            sea_revenue_tonnes = round(max(total_weight_tonnes, volume_tonnes_equiv), 4)
            if volume_tonnes_equiv > total_weight_tonnes:
                sea_wm_basis = (
                    f"Measurement-governed ({total_volume_cbm:.2f} CBM vs {total_weight_tonnes:.2f} MT; "
                    f"{cfg.sea_cbm_per_metric_tonne:g} CBM = 1 MT W/M convention)"
                )
            elif total_weight_tonnes > volume_tonnes_equiv:
                sea_wm_basis = (
                    f"Weight-governed ({total_weight_tonnes:.2f} MT vs {total_volume_cbm:.2f} CBM; "
                    f"{cfg.sea_cbm_per_metric_tonne:g} CBM = 1 MT W/M convention)"
                )
            else:
                sea_wm_basis = (
                    f"Equal weight and measurement ({total_weight_tonnes:.2f} MT = {total_volume_cbm:.2f} CBM)"
                )
        elif total_volume_cbm is not None:
            sea_revenue_tonnes = round(total_volume_cbm / cfg.sea_cbm_per_metric_tonne, 4)
            sea_wm_basis = (
                f"Indicative measurement only ({total_volume_cbm:.2f} CBM; weight missing)"
            )
        elif total_weight_tonnes is not None:
            sea_revenue_tonnes = total_weight_tonnes
            sea_wm_basis = (
                f"Indicative weight only ({total_weight_tonnes:.2f} MT; volume missing)"
            )

        # 3) Advisory load-type / consolidation hints (never guaranteed container fit)
        load_type_hint: Optional[str] = None
        if recommended_mode == "air":
            load_type_hint = (
                "Advisory only: Air cargo (loose cartons or ULD consolidation); "
                "confirm airline dimensional limits and chargeable weight rules with forwarder."
            )
        else:
            if total_volume_cbm is not None:
                if total_volume_cbm < cfg.lcl_advisory_max_cbm:
                    load_type_hint = (
                        f"Advisory only: LCL (Less than Container Load) candidate (~{total_volume_cbm:.2f} CBM); "
                        "confirm consolidation vs dedicated container suitability with forwarder."
                    )
                elif total_volume_cbm <= cfg.fcl_20ft_advisory_max_cbm:
                    load_type_hint = (
                        f"Advisory only: 20ft FCL container candidate (~{total_volume_cbm:.2f} CBM); "
                        "not a guaranteed fit—confirm internal container dimensions, stackability, and payload limits."
                    )
                else:
                    load_type_hint = (
                        f"Advisory only: 40ft FCL container candidate (~{total_volume_cbm:.2f} CBM); "
                        "not a guaranteed fit—confirm carton stowage and weight limits with forwarder."
                    )
            elif request.total_weight_kg is not None:
                load_type_hint = (
                    "Advisory only: Sea LCL/FCL candidate; provide package dimensions to refine CBM and container sizing."
                )

        freight_calculation_note = (
            f"Configured factors: air volumetric = {cfg.air_volumetric_factor_kg_per_cbm:g} kg/CBM; "
            f"sea LCL W/M = {cfg.sea_cbm_per_metric_tonne:g} CBM per metric tonne. "
            "Values are indicative and subject to carrier/consolidator tariff rules."
        )

        return _FreightMetrics(
            dimensions_scope=dimensions_scope,
            total_weight_tonnes=total_weight_tonnes,
            total_volume_cbm=total_volume_cbm,
            air_volumetric_weight_kg=air_volumetric_weight_kg,
            air_chargeable_weight_kg=air_chargeable_weight_kg,
            sea_revenue_tonnes=sea_revenue_tonnes,
            sea_wm_basis=sea_wm_basis,
            freight_calculation_note=freight_calculation_note,
            load_type_hint=load_type_hint,
            warnings=warnings,
        )

    def _determine_shipping_mode(
        self,
        request: ShipmentRequest,
        cargo_category: str,
        estimated_volume_cbm: Optional[float],
    ) -> Tuple[Literal["sea", "air"], str, List[str]]:
        warnings: List[str] = []
        requested_mode = request.shipping_mode

        if requested_mode in (ShippingMode.SEA, ShippingMode.AIR):
            chosen: Literal["sea", "air"] = requested_mode.value  # type: ignore[assignment]
            if chosen == "sea" and request.urgency == "urgent":
                warnings.append(
                    "Urgent shipment requested with sea freight; verify whether transit expectations require air freight."
                )
            if chosen == "sea" and cargo_category == "perishables" and not request.temperature_controlled:
                warnings.append(
                    "Perishable cargo on sea freight typically requires temperature_controlled (reefer) handling."
                )
            if chosen == "air" and request.total_weight_kg is not None and request.total_weight_kg >= 2000.0:
                warnings.append(
                    f"Air freight selected for {request.total_weight_kg:,.0f} kg; sea freight may be substantially more cost-effective."
                )
            if chosen == "air" and request.hazardous:
                warnings.append(
                    "Hazardous cargo on air freight is subject to strict IATA Dangerous Goods regulations."
                )
            reason = f"Using exporter-specified '{chosen}' shipping mode."
            return chosen, reason, warnings

        # Rule-based recommendation when shipping_mode is None or 'auto'
        weight = request.total_weight_kg
        if request.urgency == "urgent" and (weight is None or weight <= 1500.0):
            return (
                "air",
                "Recommended 'air' mode due to urgent delivery priority and manageable shipment weight.",
                warnings,
            )
        if cargo_category in {"perishables", "pharma"} and (weight is None or weight <= 1000.0):
            return (
                "air",
                f"Recommended 'air' mode for time/temperature-sensitive '{cargo_category}' cargo.",
                warnings,
            )
        if weight is not None and weight <= 150.0 and (estimated_volume_cbm is None or estimated_volume_cbm <= 1.0):
            return (
                "air",
                "Recommended 'air' mode for small parcel-scale weight (<= 150 kg) and low volume.",
                warnings,
            )

        reason_parts = ["Recommended 'sea' mode"]
        if weight is not None:
            reason_parts.append(f"for {weight:,.0f} kg shipment weight")
        if estimated_volume_cbm is not None:
            reason_parts.append(f"({estimated_volume_cbm:.2f} CBM)")
        reason_parts.append("under standard delivery urgency.")
        return "sea", " ".join(reason_parts), warnings

    def _collect_missing_information(
        self,
        request: ShipmentRequest,
        *,
        total_volume_cbm: Optional[float] = None,
    ) -> Tuple[List[str], List[str], bool]:
        missing: List[str] = []
        questions: List[str] = []
        cfg = self.validation_config

        optional_checks = [
            (
                "package_count",
                request.package_count is None,
                cfg.require_package_count,
                "How many packages/units are in this shipment?",
            ),
            (
                "package_type",
                request.package_type is None,
                cfg.require_package_type,
                "What packaging type is used (e.g., Cartons, Pallets, Crates)?",
            ),
            (
                "total_weight_kg",
                request.total_weight_kg is None,
                cfg.require_total_weight_kg,
                "What is the total gross weight of the shipment in kg?",
            ),
            (
                "dimensions",
                request.dimensions is None,
                cfg.require_dimensions,
                "What are the dimensions (length, width, height in cm), and are they per package or total shipment?",
            ),
            (
                "cargo_ready_date",
                request.cargo_ready_date is None,
                cfg.require_cargo_ready_date,
                "When will the cargo be ready for pickup (YYYY-MM-DD)?",
            ),
            (
                "shipping_mode",
                request.shipping_mode is None,
                cfg.require_shipping_mode,
                "Do you prefer 'sea' or 'air' freight, or should the agent decide?",
            ),
        ]

        missing_required = False
        for field_name, is_missing, is_required, prompt in optional_checks:
            if is_missing:
                missing.append(field_name)
                questions.append(prompt)
                if is_required:
                    missing_required = True

        if request.total_weight_kg is None and total_volume_cbm is None:
            is_complete = False
        else:
            is_complete = not missing_required

        return missing, questions, is_complete

    def analyze(self, request: ShipmentRequest) -> ShipmentAnalysis:
        """Analyze a ShipmentRequest and produce structured cargo, mode, and gap insights."""
        if not request.cargo_location or not request.destination:
            raise ShipmentAnalysisError("Origin cargo_location and destination are required.")

        cargo_category = self.classify_cargo(request.product_description)

        total_volume_cbm, dimensions_scope, volume_warnings = self._compute_total_volume_cbm(request)

        recommended_mode, mode_reason, mode_warnings = self._determine_shipping_mode(
            request=request,
            cargo_category=cargo_category,
            estimated_volume_cbm=total_volume_cbm,
        )

        metrics = self._calculate_freight_metrics(
            request=request,
            recommended_mode=recommended_mode,
            total_volume_cbm=total_volume_cbm,
            dimensions_scope=dimensions_scope,
        )

        warnings: List[str] = [*volume_warnings, *mode_warnings, *metrics.warnings]

        today = self.reference_date or date.today()
        if request.cargo_ready_date is not None and request.cargo_ready_date < today:
            warnings.append(
                f"cargo_ready_date ({request.cargo_ready_date.isoformat()}) is earlier than {today.isoformat()}."
            )

        if request.hazardous:
            warnings.append(
                "Hazardous/DG cargo flagged; verify MSDS and dangerous-goods acceptance with carriers and ports."
            )
        if request.temperature_controlled:
            warnings.append(
                "Temperature-controlled handling requested; confirm cold-chain facility availability."
            )

        missing_info, clarification_questions, is_complete = self._collect_missing_information(
            request, total_volume_cbm=total_volume_cbm
        )

        return ShipmentAnalysis(
            cargo_type=request.product_description,
            cargo_category=cargo_category,
            shipping_mode=request.shipping_mode,
            recommended_mode=recommended_mode,
            mode_recommendation_reason=mode_reason,
            package_count=request.package_count,
            package_type=request.package_type,
            dimensions_scope=metrics.dimensions_scope,
            total_weight_kg=request.total_weight_kg,
            total_weight_tonnes=metrics.total_weight_tonnes,
            total_volume_cbm=metrics.total_volume_cbm,
            air_volumetric_weight_kg=metrics.air_volumetric_weight_kg,
            air_chargeable_weight_kg=metrics.air_chargeable_weight_kg,
            sea_revenue_tonnes=metrics.sea_revenue_tonnes,
            sea_wm_basis=metrics.sea_wm_basis,
            freight_calculation_note=metrics.freight_calculation_note,
            load_type_hint=metrics.load_type_hint,
            cargo_ready_date=request.cargo_ready_date,
            missing_information=missing_info,
            clarification_questions=clarification_questions,
            is_complete_for_planning=is_complete,
            warnings=warnings,
        )
