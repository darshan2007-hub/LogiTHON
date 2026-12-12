"""Route recommendation module for matching and ranking shipping corridors."""

from __future__ import annotations

from typing import Dict, List, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import LogisticsDataLoader
from app.recommendation_scorer import RecommendationScorer
from app.schemas import PortRecord, PortType, RouteRecommendation, RouteRecord, RouteType


class InvalidPortReferenceError(ValueError):
    """Raised when an invalid or unknown port_id is supplied to RouteRecommender."""


class RouteSearchResult(BaseModel):
    """Ranked route recommendations and diagnostic warnings."""

    model_config = ConfigDict(extra="forbid")

    routes: List[RouteRecommendation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class RouteRecommender:
    """Finds and scores direct and transshipment routes without inventing schedules."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        scorer: Optional[RecommendationScorer] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.scorer = scorer or RecommendationScorer()

    @staticmethod
    def _validate_route_against_ports(
        route: RouteRecord, port_by_id: Dict[str, PortRecord]
    ) -> Optional[str]:
        origin = port_by_id.get(route.origin_port_id)
        if origin is None:
            return f"Route '{route.route_id}' references unknown origin_port_id '{route.origin_port_id}'."

        dest = port_by_id.get(route.destination_port_id)
        if dest is None:
            return f"Route '{route.route_id}' references unknown destination_port_id '{route.destination_port_id}'."

        if origin.port_code != route.origin_port_code or dest.port_code != route.destination_port_code:
            return f"Route '{route.route_id}' has mismatched port_code vs ports catalog."

        origin_valid = origin.port_type.value == route.mode or origin.port_type == PortType.MULTIMODAL
        dest_valid = dest.port_type.value == route.mode or dest.port_type == PortType.MULTIMODAL
        if not origin_valid or not dest_valid:
            return f"Route '{route.route_id}' mode '{route.mode}' mismatches endpoint port types."

        for tp_id, tp_code in zip(route.transshipment_port_ids, route.transshipment_ports):
            tp = port_by_id.get(tp_id)
            if tp is None or tp.port_code != tp_code:
                return f"Route '{route.route_id}' references invalid transshipment port '{tp_id}'."

        return None

    def recommend_routes(
        self,
        origin_port_ids: Sequence[str],
        destination_port_ids: Sequence[str],
        mode: Literal["sea", "air"],
        *,
        cargo_category: str = "general_cargo",
        validate_port_ids: bool = True,
        top_k: int = 5,
    ) -> RouteSearchResult:
        """Find, validate, and rank shipping routes between candidate origin and destination ports."""
        ports = self.data_loader.load_ports()
        port_by_id: Dict[str, PortRecord] = {p.port_id: p for p in ports}
        warnings: List[str] = []

        if validate_port_ids:
            invalid_origins = [pid for pid in origin_port_ids if pid not in port_by_id]
            invalid_dests = [pid for pid in destination_port_ids if pid not in port_by_id]
            if invalid_origins or invalid_dests:
                raise InvalidPortReferenceError(
                    f"Invalid port_id reference(s): origin={invalid_origins}, destination={invalid_dests}"
                )

        if not origin_port_ids or not destination_port_ids:
            warnings.append("Cannot search routes without at least one origin and destination port.")
            return RouteSearchResult(routes=[], warnings=warnings)

        origin_set = set(origin_port_ids)
        dest_set = set(destination_port_ids)
        routes = self.data_loader.load_routes()

        recommendations: List[RouteRecommendation] = []
        for route in routes:
            if route.mode != mode:
                continue
            if route.origin_port_id not in origin_set or route.destination_port_id not in dest_set:
                continue

            integrity_error = self._validate_route_against_ports(route, port_by_id)
            if integrity_error is not None:
                warnings.append(integrity_error)
                continue

            origin_port = port_by_id[route.origin_port_id]
            dest_port = port_by_id[route.destination_port_id]

            # Connectivity score: direct routes rank higher than multi-hop transshipment routes
            if route.route_type == RouteType.DIRECT:
                connectivity_score = 95.0
                conn_note = f"Direct {mode} corridor ({route.origin_port_code} -> {route.destination_port_code})"
            else:
                hops = (
                    route.transshipment_count
                    if route.transshipment_count is not None
                    else len(route.transshipment_port_ids)
                )
                connectivity_score = max(30.0, 75.0 - max(0, hops - 1) * 15.0)
                via = ", ".join(route.transshipment_ports) or "unspecified hub"
                conn_note = f"Transshipment {mode} corridor via {via} ({hops} hop(s))"

            # Service & schedule completeness (only reward verified schedule data)
            has_verified_transit = (
                route.verified
                and route.data_source == "verified"
                and route.estimated_transit_days_min is not None
                and route.estimated_transit_days_max is not None
            )
            has_verified_freq = (
                route.verified and route.data_source == "verified" and route.service_frequency is not None
            )
            service_coverage_score = 60.0
            if has_verified_transit:
                service_coverage_score += 25.0
            if has_verified_freq:
                service_coverage_score += 15.0

            origin_rank_idx = list(origin_port_ids).index(route.origin_port_id)
            dest_rank_idx = list(destination_port_ids).index(route.destination_port_id)
            geographic_score = max(55.0, 95.0 - (origin_rank_idx + dest_rank_idx) * 10.0)

            cat_l = cargo_category.lower()
            origin_supports = cat_l in {c.lower() for c in origin_port.supported_cargo_types}
            dest_supports = cat_l in {c.lower() for c in dest_port.supported_cargo_types}
            if origin_supports and dest_supports:
                cargo_score = 95.0
            elif origin_supports or dest_supports:
                cargo_score = 65.0
            else:
                cargo_score = 30.0

            route_warnings: List[str] = []
            if not route.verified or route.data_source == "demo":
                route_warnings.append(
                    "Unverified demo route: vessel/flight schedule, transit time, and freight rates are not verified."
                )

            # Never expose unverified transit times or frequencies as verified facts
            is_verified_source = route.verified and route.data_source == "verified"
            transit_min = route.estimated_transit_days_min if is_verified_source else None
            transit_max = route.estimated_transit_days_max if is_verified_source else None
            service_freq = route.service_frequency if is_verified_source else None

            if transit_min is None or transit_max is None:
                schedule_note = "transit time unverified (null)"
            else:
                schedule_note = f"verified transit {transit_min}-{transit_max} days"

            reason_notes = [
                conn_note,
                schedule_note,
                f"endpoints {origin_port.name} -> {dest_port.name}",
            ]
            if route.data_source == "demo" or not route.verified:
                reason_notes.append("demo corridor record (no live schedule)")

            breakdown, confidence = self.scorer.score_route(
                route=route,
                connectivity_score=connectivity_score,
                service_coverage_score=service_coverage_score,
                geographic_score=geographic_score,
                cargo_score=cargo_score,
                reason_notes=reason_notes,
            )

            recommendations.append(
                RouteRecommendation(
                    route_id=route.route_id,
                    origin_port_id=route.origin_port_id,
                    destination_port_id=route.destination_port_id,
                    origin_port_code=route.origin_port_code,
                    destination_port_code=route.destination_port_code,
                    mode=route.mode,
                    route_type=route.route_type,
                    transshipment_port_ids=list(route.transshipment_port_ids),
                    transshipment_ports=list(route.transshipment_ports),
                    transshipment_count=route.transshipment_count,
                    estimated_transit_days_min=transit_min,
                    estimated_transit_days_max=transit_max,
                    service_frequency=service_freq,
                    match_score=breakdown.total_score,
                    confidence=confidence,
                    score_breakdown=breakdown,
                    reason="; ".join(reason_notes),
                    warnings=route_warnings,
                    verified=route.verified,
                    data_source=route.data_source,
                )
            )

        if not recommendations:
            warnings.append(
                f"No matching {mode} routes found between origin ports {list(origin_port_ids)} "
                f"and destination ports {list(destination_port_ids)}."
            )
            return RouteSearchResult(routes=[], warnings=warnings)

        recommendations.sort(
            key=lambda item: (
                -item.match_score,
                0 if item.route_type == RouteType.DIRECT else 1,
                item.route_id,
            )
        )
        return RouteSearchResult(routes=recommendations[:top_k], warnings=warnings)
