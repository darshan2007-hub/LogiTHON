"""Logistics partner discovery and matching module across four supply-chain roles."""

from __future__ import annotations

import re
from typing import List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import LogisticsDataLoader
from app.recommendation_scorer import RecommendationScorer
from app.schemas import (
    PartnerRecommendation,
    PartnerRecommendationsGroup,
    PartnerRecord,
    PartnerServiceType,
)


def _tokenize(text: str) -> List[str]:
    return [part.strip().lower() for part in re.split(r"[,;/]+", text) if part.strip()]


class PartnerSearchResult(BaseModel):
    """Grouped partner recommendations and diagnostic warnings."""

    model_config = ConfigDict(extra="forbid")

    partners: PartnerRecommendationsGroup = Field(default_factory=PartnerRecommendationsGroup)
    warnings: List[str] = Field(default_factory=list)


class PartnerMatcher:
    """Matches freight forwarders, origin/destination customs brokers, and transporters."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        scorer: Optional[RecommendationScorer] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.scorer = scorer or RecommendationScorer()

    @staticmethod
    def _area_overlap(service_areas: Sequence[str], tokens: Sequence[str]) -> bool:
        areas_l = {area.strip().lower() for area in service_areas}
        return any(tok in areas_l for tok in tokens)

    @staticmethod
    def _evaluate_geographic_and_port_coverage(
        partner: PartnerRecord,
        *,
        origin_tokens: Sequence[str],
        dest_tokens: Sequence[str],
        origin_port_ids: Sequence[str],
        destination_port_ids: Sequence[str],
    ) -> Tuple[float, List[str]]:
        port_set = set(partner.supported_port_ids)
        origin_port_hits = [pid for pid in origin_port_ids if pid in port_set]
        dest_port_hits = [pid for pid in destination_port_ids if pid in port_set]
        origin_area_hit = PartnerMatcher._area_overlap(partner.service_areas, origin_tokens)
        dest_area_hit = PartnerMatcher._area_overlap(partner.service_areas, dest_tokens)

        role = partner.service_type
        if role == PartnerServiceType.FREIGHT_FORWARDER:
            covers_origin = bool(origin_port_hits) or origin_area_hit
            covers_dest = bool(dest_port_hits) or dest_area_hit
            if not covers_origin and not covers_dest:
                return 0.0, []
            score = 35.0
            notes: List[str] = []
            if covers_origin:
                score += 25.0
                notes.append(f"origin port/area match ({len(origin_port_hits)} port(s))")
            if covers_dest:
                score += 25.0
                notes.append(f"destination port/area match ({len(dest_port_hits)} port(s))")
            if origin_port_hits and dest_port_hits:
                score += 15.0
            return min(100.0, score), notes

        if role in {PartnerServiceType.ORIGIN_CUSTOMS_BROKER, PartnerServiceType.TRANSPORTER}:
            if not origin_port_hits and not origin_area_hit:
                return 0.0, []
            score = 45.0
            notes = []
            if origin_area_hit:
                score += 30.0
                notes.append("origin service area match")
            if origin_port_hits:
                score += min(25.0, 12.5 * len(origin_port_hits))
                notes.append(f"covers {len(origin_port_hits)} candidate origin port(s)")
            return min(100.0, score), notes

        # DESTINATION_CUSTOMS_BROKER
        if not dest_port_hits and not dest_area_hit:
            return 0.0, []
        score = 45.0
        notes = []
        if dest_area_hit:
            score += 30.0
            notes.append("destination service area match")
        if dest_port_hits:
            score += min(25.0, 12.5 * len(dest_port_hits))
            notes.append(f"covers {len(dest_port_hits)} candidate destination port(s)")
        return min(100.0, score), notes

    @staticmethod
    def _evaluate_cargo_compatibility(
        partner: PartnerRecord,
        cargo_category: str,
    ) -> Tuple[float, List[str]]:
        supported = {c.lower() for c in partner.supported_cargo_types}
        cat_l = cargo_category.lower()
        if cat_l in supported:
            return 100.0, [f"handles '{cargo_category}' cargo"]
        if cat_l == "general_cargo" and "general_cargo" in supported:
            return 90.0, ["handles general cargo"]
        return 0.0, []

    @staticmethod
    def _evaluate_service_coverage(
        partner: PartnerRecord,
        mode: Literal["sea", "air"],
    ) -> Tuple[float, List[str]]:
        certs = {c.upper() for c in partner.certifications}
        score = 65.0
        notes = [f"matches role '{partner.service_type.value}'"]

        if partner.certifications:
            score += min(20.0, 7.0 * len(partner.certifications))
            notes.append(f"certifications: {', '.join(partner.certifications)}")

        if partner.service_type == PartnerServiceType.FREIGHT_FORWARDER:
            if mode == "air" and "IATA" in certs:
                score += 15.0
                notes.append("IATA certified for air freight")
            elif mode == "sea" and ("FIATA" in certs or "MTO" in certs):
                score += 15.0
                notes.append("holds ocean/multimodal credentials")

        return min(100.0, score), notes

    def match_partners(
        self,
        *,
        cargo_location: str,
        destination: str,
        mode: Literal["sea", "air"],
        cargo_category: str = "general_cargo",
        origin_port_ids: Sequence[str] = (),
        destination_port_ids: Sequence[str] = (),
        top_k_per_role: int = 3,
    ) -> PartnerSearchResult:
        """Discover and rank logistics partners across all four service categories."""
        all_partners = self.data_loader.load_partners()
        origin_tokens = _tokenize(cargo_location)
        dest_tokens = _tokenize(destination)
        warnings: List[str] = []

        grouped: dict[PartnerServiceType, List[PartnerRecommendation]] = {
            PartnerServiceType.FREIGHT_FORWARDER: [],
            PartnerServiceType.ORIGIN_CUSTOMS_BROKER: [],
            PartnerServiceType.DESTINATION_CUSTOMS_BROKER: [],
            PartnerServiceType.TRANSPORTER: [],
        }

        for partner in all_partners:
            geo_score, geo_notes = self._evaluate_geographic_and_port_coverage(
                partner=partner,
                origin_tokens=origin_tokens,
                dest_tokens=dest_tokens,
                origin_port_ids=origin_port_ids,
                destination_port_ids=destination_port_ids,
            )
            if geo_score == 0.0:
                continue

            cargo_score, cargo_notes = self._evaluate_cargo_compatibility(
                partner=partner,
                cargo_category=cargo_category,
            )
            if cargo_score == 0.0:
                continue

            service_score, service_notes = self._evaluate_service_coverage(
                partner=partner,
                mode=mode,
            )

            reason_notes = [*geo_notes, *cargo_notes, *service_notes]
            if partner.is_fictional_demo or partner.data_source == "demo":
                reason_notes.append(
                    "fictional demo partner record (not a real live provider; availability unverified)"
                )

            breakdown, confidence = self.scorer.score_partner(
                partner=partner,
                geographic_score=geo_score,
                cargo_score=cargo_score,
                service_coverage_score=service_score,
                reason_notes=reason_notes,
            )

            rec = PartnerRecommendation(
                partner_id=partner.partner_id,
                organization_name=partner.organization_name,
                service_type=partner.service_type,
                service_areas=list(partner.service_areas),
                supported_port_ids=list(partner.supported_port_ids),
                supported_port_codes=list(partner.supported_port_codes),
                supported_cargo_types=list(partner.supported_cargo_types),
                certifications=list(partner.certifications),
                verification_status=partner.verification_status,
                availability_status=partner.availability_status,
                is_fictional_demo=partner.is_fictional_demo,
                contact_info=partner.contact_info,
                match_score=breakdown.total_score,
                confidence=confidence,
                score_breakdown=breakdown,
                reason="; ".join(reason_notes),
                data_source=partner.data_source,
            )
            grouped[partner.service_type].append(rec)

        for role, items in grouped.items():
            items.sort(key=lambda r: (-r.match_score, r.partner_id))
            grouped[role] = items[:top_k_per_role]
            if not grouped[role]:
                warnings.append(
                    f"No matching {role.value} partners found for corridor '{cargo_location}' -> '{destination}' "
                    f"and cargo '{cargo_category}'."
                )

        all_recs = [rec for items in grouped.values() for rec in items]
        if all_recs and all(rec.is_fictional_demo for rec in all_recs):
            warnings.append(
                "All matched partners are fictional demo records with unverified availability; "
                "replace with a verified partner directory before live booking."
            )

        return PartnerSearchResult(
            partners=PartnerRecommendationsGroup(
                freight_forwarders=grouped[PartnerServiceType.FREIGHT_FORWARDER],
                origin_customs_brokers=grouped[PartnerServiceType.ORIGIN_CUSTOMS_BROKER],
                destination_customs_brokers=grouped[PartnerServiceType.DESTINATION_CUSTOMS_BROKER],
                transporters=grouped[PartnerServiceType.TRANSPORTER],
            ),
            warnings=warnings,
        )
