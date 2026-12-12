"""Transparent, advisory recommendation scoring engine for ports, routes, and partners."""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import (
    AvailabilityStatus,
    PartnerRecord,
    PortRecord,
    RouteRecord,
    RouteType,
    ScoreBreakdown,
    VerificationStatus,
)


class PortScoringWeights(BaseModel):
    """Configurable weights for port suitability scoring (automatically normalized)."""

    model_config = ConfigDict(extra="forbid")

    geographic_suitability: float = Field(default=0.30, ge=0.0)
    cargo_compatibility: float = Field(default=0.25, ge=0.0)
    service_coverage: float = Field(default=0.20, ge=0.0)
    route_connectivity: float = Field(default=0.15, ge=0.0)
    verification_status: float = Field(default=0.10, ge=0.0)
    availability: float = Field(default=0.00, ge=0.0)


class RouteScoringWeights(BaseModel):
    """Configurable weights for route suitability scoring (automatically normalized)."""

    model_config = ConfigDict(extra="forbid")

    route_connectivity: float = Field(default=0.40, ge=0.0)
    service_coverage: float = Field(default=0.25, ge=0.0)
    geographic_suitability: float = Field(default=0.15, ge=0.0)
    cargo_compatibility: float = Field(default=0.10, ge=0.0)
    verification_status: float = Field(default=0.10, ge=0.0)
    availability: float = Field(default=0.00, ge=0.0)


class PartnerScoringWeights(BaseModel):
    """Configurable weights for logistics partner scoring (automatically normalized)."""

    model_config = ConfigDict(extra="forbid")

    geographic_suitability: float = Field(default=0.30, ge=0.0)
    cargo_compatibility: float = Field(default=0.25, ge=0.0)
    service_coverage: float = Field(default=0.20, ge=0.0)
    verification_status: float = Field(default=0.15, ge=0.0)
    availability: float = Field(default=0.10, ge=0.0)
    route_connectivity: float = Field(default=0.00, ge=0.0)


def _clamp_100(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)


def _clamp_confidence(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 2)


def _normalize_weights(weight_map: Dict[str, float]) -> Dict[str, float]:
    total = sum(weight_map.values())
    if total <= 0:
        raise ValueError("At least one scoring weight must be greater than zero.")
    return {k: round(v / total, 4) for k, v in weight_map.items()}


class RecommendationScorer:
    """Computes normalized 0-100 advisory match scores and transparent breakdowns."""

    def __init__(
        self,
        port_weights: Optional[PortScoringWeights] = None,
        route_weights: Optional[RouteScoringWeights] = None,
        partner_weights: Optional[PartnerScoringWeights] = None,
    ) -> None:
        self.port_weights = port_weights or PortScoringWeights()
        self.route_weights = route_weights or RouteScoringWeights()
        self.partner_weights = partner_weights or PartnerScoringWeights()

    @staticmethod
    def _verification_score_for_record(
        verified: bool,
        data_source: str,
        verification_status: Optional[VerificationStatus] = None,
        is_fictional_demo: bool = False,
    ) -> float:
        """Never reward fictional or demo records with verified-status credit."""
        if is_fictional_demo or data_source == "demo":
            return 0.0
        if verification_status is not None:
            if verification_status == VerificationStatus.VERIFIED and verified:
                return 100.0
            if verification_status == VerificationStatus.PENDING:
                return 40.0
            return 0.0
        return 100.0 if verified else 0.0

    @staticmethod
    def _availability_score(
        availability_status: AvailabilityStatus,
        data_source: str,
        is_fictional_demo: bool = False,
    ) -> float:
        """Reward availability only when verified from a non-demo source."""
        if is_fictional_demo or data_source == "demo":
            return 0.0
        if availability_status == AvailabilityStatus.AVAILABLE:
            return 100.0
        if availability_status == AvailabilityStatus.LIMITED:
            return 50.0
        return 0.0

    def _build_breakdown(
        self,
        components: Dict[str, float],
        raw_weights: Dict[str, float],
        explanation: str,
    ) -> ScoreBreakdown:
        norm_weights = _normalize_weights(raw_weights)
        clamped = {k: _clamp_100(v) for k, v in components.items()}
        total = _clamp_100(sum(clamped[k] * norm_weights[k] for k in norm_weights))
        return ScoreBreakdown(
            geographic_suitability=clamped["geographic_suitability"],
            cargo_compatibility=clamped["cargo_compatibility"],
            service_coverage=clamped["service_coverage"],
            route_connectivity=clamped["route_connectivity"],
            verification_status=clamped["verification_status"],
            availability=clamped["availability"],
            total_score=total,
            weights=norm_weights,
            explanation=explanation,
            is_advisory=True,
        )

    def score_port(
        self,
        port: PortRecord,
        *,
        geographic_score: float,
        cargo_score: float,
        mode_and_service_score: float,
        connectivity_score: float,
        reason_notes: List[str],
        has_distance: bool,
    ) -> tuple[ScoreBreakdown, float]:
        """Score a candidate port and return (ScoreBreakdown, data_confidence)."""
        verif_score = self._verification_score_for_record(
            verified=port.verified,
            data_source=port.data_source,
        )
        components = {
            "geographic_suitability": geographic_score,
            "cargo_compatibility": cargo_score,
            "service_coverage": mode_and_service_score,
            "route_connectivity": connectivity_score,
            "verification_status": verif_score,
            "availability": 0.0,
        }
        explanation = "; ".join(reason_notes)
        breakdown = self._build_breakdown(
            components=components,
            raw_weights=self.port_weights.model_dump(),
            explanation=explanation,
        )

        # Data confidence reflects data completeness + verification, never a booking guarantee
        confidence = 0.35
        if has_distance:
            confidence += 0.20
        if port.supported_cargo_types and port.services:
            confidence += 0.15
        if port.verified and port.data_source == "verified":
            confidence += 0.25
        return breakdown, _clamp_confidence(confidence)

    def score_route(
        self,
        route: RouteRecord,
        *,
        connectivity_score: float,
        service_coverage_score: float,
        geographic_score: float,
        cargo_score: float,
        reason_notes: List[str],
    ) -> tuple[ScoreBreakdown, float]:
        """Score a candidate route and return (ScoreBreakdown, data_confidence)."""
        verif_score = self._verification_score_for_record(
            verified=route.verified,
            data_source=route.data_source,
        )
        components = {
            "geographic_suitability": geographic_score,
            "cargo_compatibility": cargo_score,
            "service_coverage": service_coverage_score,
            "route_connectivity": connectivity_score,
            "verification_status": verif_score,
            "availability": 0.0,
        }
        breakdown = self._build_breakdown(
            components=components,
            raw_weights=self.route_weights.model_dump(),
            explanation="; ".join(reason_notes),
        )

        confidence = 0.35
        if route.route_type == RouteType.DIRECT:
            confidence += 0.10
        if route.estimated_transit_days_min is not None and route.estimated_transit_days_max is not None:
            confidence += 0.15
        if route.service_frequency is not None:
            confidence += 0.10
        if route.verified and route.data_source == "verified":
            confidence += 0.25
        return breakdown, _clamp_confidence(confidence)

    def score_partner(
        self,
        partner: PartnerRecord,
        *,
        geographic_score: float,
        cargo_score: float,
        service_coverage_score: float,
        reason_notes: List[str],
    ) -> tuple[ScoreBreakdown, float]:
        """Score a candidate partner and return (ScoreBreakdown, data_confidence)."""
        verif_score = self._verification_score_for_record(
            verified=(partner.verification_status == VerificationStatus.VERIFIED),
            data_source=partner.data_source,
            verification_status=partner.verification_status,
            is_fictional_demo=partner.is_fictional_demo,
        )
        avail_score = self._availability_score(
            availability_status=partner.availability_status,
            data_source=partner.data_source,
            is_fictional_demo=partner.is_fictional_demo,
        )
        components = {
            "geographic_suitability": geographic_score,
            "cargo_compatibility": cargo_score,
            "service_coverage": service_coverage_score,
            "route_connectivity": 0.0,
            "verification_status": verif_score,
            "availability": avail_score,
        }
        breakdown = self._build_breakdown(
            components=components,
            raw_weights=self.partner_weights.model_dump(),
            explanation="; ".join(reason_notes),
        )

        confidence = 0.30
        if partner.supported_port_ids:
            confidence += 0.15
        if partner.certifications:
            confidence += 0.10
        if (
            not partner.is_fictional_demo
            and partner.data_source == "verified"
            and partner.verification_status == VerificationStatus.VERIFIED
        ):
            confidence += 0.30
        if (
            not partner.is_fictional_demo
            and partner.data_source == "verified"
            and partner.availability_status in {AvailabilityStatus.AVAILABLE, AvailabilityStatus.LIMITED}
        ):
            confidence += 0.10
        return breakdown, _clamp_confidence(confidence)
