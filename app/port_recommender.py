"""Port recommendation module for discovering and ranking origin and destination ports."""

from __future__ import annotations

import math
import re
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import LogisticsDataLoader
from app.recommendation_scorer import RecommendationScorer
from app.schemas import PortRecommendation, PortRecord, PortType, RouteRecord

# Reference coordinates for well-known demo cities when caller does not supply lat/lon
REFERENCE_CITY_COORDINATES: Dict[str, Tuple[float, float]] = {
    "chennai": (13.0827, 80.2707),
    "ennore": (13.2146, 80.3203),
    "kattupalli": (13.3077, 80.3446),
    "sriperumbudur": (12.9675, 79.9419),
    "mumbai": (19.0760, 72.8777),
    "navi mumbai": (19.0330, 73.0297),
    "singapore": (1.3521, 103.8198),
    "port klang": (3.0005, 101.3917),
    "dubai": (25.2048, 55.2708),
}

CONNECTIVITY_TIER_BASE: Dict[str, float] = {
    "hub": 85.0,
    "major": 72.0,
    "regional": 55.0,
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 coordinates in kilometers."""
    radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(d_lambda / 2.0) ** 2)
    )
    a = max(0.0, min(1.0, a))
    return round(2.0 * radius_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)), 2)


def _tokenize_location(location: str) -> List[str]:
    return [part.strip().lower() for part in re.split(r"[,;/]+", location) if part.strip()]


class PortSearchResult(BaseModel):
    """Combined origin and destination port recommendations with diagnostic warnings."""

    model_config = ConfigDict(extra="forbid")

    origin_ports: List[PortRecommendation] = Field(default_factory=list)
    destination_ports: List[PortRecommendation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class PortRecommender:
    """Finds and ranks suitable origin and destination ports from structured port data."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        scorer: Optional[RecommendationScorer] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.scorer = scorer or RecommendationScorer()

    @staticmethod
    def _resolve_coordinates(
        location: str, explicit_coords: Optional[Tuple[float, float]]
    ) -> Optional[Tuple[float, float]]:
        if explicit_coords is not None:
            lat, lon = explicit_coords
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                return (lat, lon)
            return None

        tokens = _tokenize_location(location)
        for token in tokens:
            if token in REFERENCE_CITY_COORDINATES:
                return REFERENCE_CITY_COORDINATES[token]
        return None

    @staticmethod
    def _has_valid_port_coordinates(port: PortRecord) -> bool:
        return (
            -90.0 <= port.latitude <= 90.0
            and -180.0 <= port.longitude <= 180.0
            and not (port.latitude == 0.0 and port.longitude == 0.0)
        )

    @staticmethod
    def _matches_location_text(port: PortRecord, tokens: List[str]) -> str:
        """Return match granularity: 'city', 'region', 'country', or 'none'."""
        city_l = port.city.lower()
        region_l = port.state_or_region.lower()
        country_l = port.country.lower()
        name_l = port.name.lower()

        for tok in tokens:
            if tok == city_l or tok in name_l:
                return "city"
        for tok in tokens:
            if tok == region_l:
                return "region"
        for tok in tokens:
            if tok == country_l:
                return "country"
        return "none"

    @staticmethod
    def _evaluate_cargo_compatibility(
        port: PortRecord,
        cargo_category: str,
        hazardous: bool = False,
        temperature_controlled: bool = False,
    ) -> Tuple[float, List[str]]:
        supported = {c.lower() for c in port.supported_cargo_types}
        services = {s.lower() for s in port.services}
        category_l = cargo_category.lower()

        if category_l in supported:
            score = 95.0
            notes = [f"Supports '{cargo_category}' cargo"]
        elif category_l == "general_cargo" and "general_cargo" in supported:
            score = 90.0
            notes = ["Supports general cargo"]
        else:
            return 0.0, [f"Does not list '{cargo_category}' in supported_cargo_types"]

        if hazardous:
            if "hazardous_cargo" in services:
                notes.append("supports hazardous cargo handling")
            else:
                return 0.0, [f"Port '{port.port_code}' does not list hazardous_cargo service"]

        if temperature_controlled:
            if "cold_chain" in services:
                notes.append("supports cold_chain handling")
            else:
                score = max(30.0, score - 45.0)
                notes.append("cold_chain service not explicitly listed")

        return score, notes

    @staticmethod
    def _evaluate_mode_and_services(
        port: PortRecord,
        mode: Literal["sea", "air"],
        load_type_hint: Optional[str] = None,
    ) -> Tuple[float, List[str]]:
        services_l = {s.lower() for s in port.services}
        score = 80.0
        notes = [f"Port type '{port.port_type.value}' matches '{mode}' mode"]

        if mode == "sea":
            if load_type_hint and "LCL" in load_type_hint:
                if "lcl" in services_l:
                    score += 15.0
                    notes.append("offers LCL consolidation service")
                elif "fcl" in services_l:
                    score += 5.0
                    notes.append("lists FCL (LCL service not explicitly listed)")
            elif "fcl" in services_l:
                score += 12.0
                notes.append("offers FCL terminal services")
        else:
            if "air_cargo" in services_l:
                score += 15.0
                notes.append("offers dedicated air_cargo terminal")

        if "customs_clearance" in services_l:
            score += 5.0
            notes.append("has on-site customs clearance")

        return min(100.0, score), notes

    @staticmethod
    def _evaluate_connectivity(
        port: PortRecord,
        routes: Sequence[RouteRecord],
        mode: Literal["sea", "air"],
        role: Literal["origin", "destination"],
    ) -> Tuple[float, List[str]]:
        base = CONNECTIVITY_TIER_BASE.get(port.connectivity_tier, 60.0)
        matching_routes = [
            r
            for r in routes
            if r.mode == mode
            and (
                (role == "origin" and r.origin_port_id == port.port_id)
                or (role == "destination" and r.destination_port_id == port.port_id)
            )
        ]
        if matching_routes:
            boost = min(15.0, 7.5 * len(matching_routes))
            return min(100.0, base + boost), [
                f"{port.connectivity_tier} tier with {len(matching_routes)} cataloged {mode} route(s)"
            ]
        return max(40.0, base - 15.0), [
            f"{port.connectivity_tier} tier; no direct cataloged {mode} route record attached"
        ]

    def _recommend_side(
        self,
        *,
        location: str,
        role: Literal["origin", "destination"],
        mode: Literal["sea", "air"],
        cargo_category: str,
        explicit_coords: Optional[Tuple[float, float]],
        hazardous: bool,
        temperature_controlled: bool,
        load_type_hint: Optional[str],
        max_distance_km: float,
        top_k: int,
    ) -> Tuple[List[PortRecommendation], List[str]]:
        warnings: List[str] = []
        if not location or not location.strip():
            warnings.append(
                f"Missing {role} location; geographic suitability could not be established."
            )
            return [], warnings

        ports = self.data_loader.load_ports()
        routes = self.data_loader.load_routes()
        tokens = _tokenize_location(location)
        location_coords = self._resolve_coordinates(location, explicit_coords)

        if location_coords is None:
            warnings.append(
                f"Geographic coordinates or location data are unavailable for {role} '{location}'; "
                "geographic suitability could not be established from distance."
            )

        mode_ports = [
            p
            for p in ports
            if p.port_type.value == mode or p.port_type == PortType.MULTIMODAL
        ]
        if not mode_ports:
            warnings.append(f"No {mode} ports exist in the structured port dataset.")
            return [], warnings

        candidates: List[PortRecommendation] = []
        same_country_candidates: List[PortRecommendation] = []
        cargo_rejected = 0

        for port in mode_ports:
            text_match = self._matches_location_text(port, tokens)
            has_port_coords = self._has_valid_port_coordinates(port)

            distance_km: Optional[float] = None
            if location_coords is not None and has_port_coords:
                distance_km = haversine_km(
                    location_coords[0],
                    location_coords[1],
                    port.latitude,
                    port.longitude,
                )
                if distance_km > max_distance_km:
                    continue
                # Score decays smoothly with distance within max_distance_km
                geo_score = max(20.0, 100.0 - (distance_km / max_distance_km) * 70.0)
                geo_reason = f"~{distance_km:.1f} km from {location}"
            else:
                if text_match == "none":
                    continue
                if text_match == "city":
                    geo_score = 70.0
                elif text_match == "region":
                    geo_score = 55.0
                else:
                    geo_score = 40.0
                geo_reason = (
                    f"Matched by {text_match} name only; geographic coordinates or location data are "
                    "unavailable so distance-based geographic suitability could not be established"
                )

            cargo_score, cargo_notes = self._evaluate_cargo_compatibility(
                port=port,
                cargo_category=cargo_category,
                hazardous=hazardous,
                temperature_controlled=temperature_controlled,
            )
            if cargo_score == 0.0:
                cargo_rejected += 1
                continue

            mode_score, mode_notes = self._evaluate_mode_and_services(
                port=port,
                mode=mode,
                load_type_hint=load_type_hint,
            )
            conn_score, conn_notes = self._evaluate_connectivity(
                port=port,
                routes=routes,
                mode=mode,
                role=role,
            )

            reason_notes = [geo_reason, *cargo_notes, *mode_notes, *conn_notes]
            if port.data_source == "demo" or not port.verified:
                reason_notes.append("sourced from demo dataset (unverified)")

            breakdown, confidence = self.scorer.score_port(
                port=port,
                geographic_score=geo_score,
                cargo_score=cargo_score,
                mode_and_service_score=mode_score,
                connectivity_score=conn_score,
                reason_notes=reason_notes,
                has_distance=(distance_km is not None),
            )

            rec = PortRecommendation(
                port_id=port.port_id,
                port_code=port.port_code,
                port_name=port.name,
                city=port.city,
                country=port.country,
                port_type=port.port_type,
                distance_km=distance_km,
                supported_services=list(port.services),
                match_score=breakdown.total_score,
                confidence=confidence,
                score_breakdown=breakdown,
                reason="; ".join(reason_notes),
                verified=port.verified,
                data_source=port.data_source,
            )
            candidates.append(rec)
            if text_match != "none":
                same_country_candidates.append(rec)

        if same_country_candidates:
            candidates = same_country_candidates

        if not candidates:
            if cargo_rejected > 0:
                warnings.append(
                    f"No {role} {mode} ports near '{location}' support cargo category '{cargo_category}'"
                    + (" with requested hazardous handling." if hazardous else ".")
                )
            else:
                warnings.append(
                    f"No matching {role} {mode} ports found for '{location}' in the structured dataset."
                )
            return [], warnings

        candidates.sort(
            key=lambda item: (
                -item.match_score,
                item.distance_km if item.distance_km is not None else float("inf"),
                item.port_id,
            )
        )
        return candidates[:top_k], warnings

    def recommend_origin_ports(
        self,
        cargo_location: str,
        mode: Literal["sea", "air"],
        cargo_category: str = "general_cargo",
        *,
        origin_coordinates: Optional[Tuple[float, float]] = None,
        hazardous: bool = False,
        temperature_controlled: bool = False,
        load_type_hint: Optional[str] = None,
        max_distance_km: float = 500.0,
        top_k: int = 3,
    ) -> Tuple[List[PortRecommendation], List[str]]:
        """Recommend origin ports near cargo_location."""
        return self._recommend_side(
            location=cargo_location,
            role="origin",
            mode=mode,
            cargo_category=cargo_category,
            explicit_coords=origin_coordinates,
            hazardous=hazardous,
            temperature_controlled=temperature_controlled,
            load_type_hint=load_type_hint,
            max_distance_km=max_distance_km,
            top_k=top_k,
        )

    def recommend_destination_ports(
        self,
        destination: str,
        mode: Literal["sea", "air"],
        cargo_category: str = "general_cargo",
        *,
        destination_coordinates: Optional[Tuple[float, float]] = None,
        hazardous: bool = False,
        temperature_controlled: bool = False,
        load_type_hint: Optional[str] = None,
        max_distance_km: float = 500.0,
        top_k: int = 3,
    ) -> Tuple[List[PortRecommendation], List[str]]:
        """Recommend destination ports near destination."""
        return self._recommend_side(
            location=destination,
            role="destination",
            mode=mode,
            cargo_category=cargo_category,
            explicit_coords=destination_coordinates,
            hazardous=hazardous,
            temperature_controlled=temperature_controlled,
            load_type_hint=load_type_hint,
            max_distance_km=max_distance_km,
            top_k=top_k,
        )

    def recommend_ports(
        self,
        cargo_location: str,
        destination: str,
        mode: Literal["sea", "air"],
        cargo_category: str = "general_cargo",
        *,
        origin_coordinates: Optional[Tuple[float, float]] = None,
        destination_coordinates: Optional[Tuple[float, float]] = None,
        hazardous: bool = False,
        temperature_controlled: bool = False,
        load_type_hint: Optional[str] = None,
        max_distance_km: float = 500.0,
        top_k: int = 3,
    ) -> PortSearchResult:
        """Recommend both origin and destination ports in one call."""
        origin_ports, origin_warnings = self.recommend_origin_ports(
            cargo_location=cargo_location,
            mode=mode,
            cargo_category=cargo_category,
            origin_coordinates=origin_coordinates,
            hazardous=hazardous,
            temperature_controlled=temperature_controlled,
            load_type_hint=load_type_hint,
            max_distance_km=max_distance_km,
            top_k=top_k,
        )
        destination_ports, dest_warnings = self.recommend_destination_ports(
            destination=destination,
            mode=mode,
            cargo_category=cargo_category,
            destination_coordinates=destination_coordinates,
            hazardous=hazardous,
            temperature_controlled=temperature_controlled,
            load_type_hint=load_type_hint,
            max_distance_km=max_distance_km,
            top_k=top_k,
        )
        return PortSearchResult(
            origin_ports=origin_ports,
            destination_ports=destination_ports,
            warnings=[*origin_warnings, *dest_warnings],
        )
