"""Logistics Planning Agent orchestrating shipment analysis, port/route discovery, and partner matching."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from langgraph.graph import END, START, StateGraph

from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.partner_matcher import PartnerMatcher, PartnerSearchResult
from app.port_recommender import PortRecommender, PortSearchResult
from app.recommendation_scorer import RecommendationScorer
from app.route_recommender import InvalidPortReferenceError, RouteRecommender, RouteSearchResult
from app.schemas import (
    DataSourceType,
    LogisticsPlanResponse,
    PartnerRecommendationsGroup,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentRequest,
)
from app.shipment_analyzer import ShipmentAnalysisError, ShipmentAnalyzer


class PlanningAgentError(Exception):
    """Raised when the planning pipeline encounters an unrecoverable orchestration error."""


class _PlanningState(TypedDict, total=False):
    request: ShipmentRequest
    origin_coordinates: Optional[Tuple[float, float]]
    destination_coordinates: Optional[Tuple[float, float]]
    analysis: ShipmentAnalysis
    port_result: PortSearchResult
    route_result: RouteSearchResult
    partner_result: PartnerSearchResult
    plan: LogisticsPlanResponse


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    seen: set[str] = set()
    output: List[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            output.append(item)
    return output


class LogisticsPlanningAgent:
    """Coordinates modular logistics services to produce a structured LogisticsPlanResponse."""

    def __init__(
        self,
        data_loader: Optional[LogisticsDataLoader] = None,
        analyzer: Optional[ShipmentAnalyzer] = None,
        port_recommender: Optional[PortRecommender] = None,
        route_recommender: Optional[RouteRecommender] = None,
        partner_matcher: Optional[PartnerMatcher] = None,
        scorer: Optional[RecommendationScorer] = None,
        llm_enabled: Optional[bool] = None,
        persist_plan: bool = False,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.scorer = scorer or RecommendationScorer()
        self.analyzer = analyzer or ShipmentAnalyzer(llm_enabled=llm_enabled)
        self.port_recommender = port_recommender or PortRecommender(
            data_loader=self.data_loader, scorer=self.scorer
        )
        self.route_recommender = route_recommender or RouteRecommender(
            data_loader=self.data_loader, scorer=self.scorer
        )
        self.partner_matcher = partner_matcher or PartnerMatcher(
            data_loader=self.data_loader, scorer=self.scorer
        )
        if llm_enabled is None:
            self.llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        else:
            self.llm_enabled = llm_enabled
        self.persist_plan = persist_plan
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(_PlanningState)
        graph.add_node("analyze_shipment", self._node_analyze_shipment)
        graph.add_node("recommend_ports", self._node_recommend_ports)
        graph.add_node("recommend_routes", self._node_recommend_routes)
        graph.add_node("match_partners", self._node_match_partners)
        graph.add_node("assemble_plan", self._node_assemble_plan)

        graph.add_edge(START, "analyze_shipment")
        graph.add_edge("analyze_shipment", "recommend_ports")
        graph.add_edge("recommend_ports", "recommend_routes")
        graph.add_edge("recommend_routes", "match_partners")
        graph.add_edge("match_partners", "assemble_plan")
        graph.add_edge("assemble_plan", END)
        return graph.compile()

    def _node_analyze_shipment(self, state: _PlanningState) -> Dict[str, Any]:
        request = state["request"]
        analysis = self.analyzer.analyze(request)
        return {"analysis": analysis}

    def _node_recommend_ports(self, state: _PlanningState) -> Dict[str, Any]:
        request = state["request"]
        analysis = state["analysis"]
        max_recs = self.analyzer.validation_config.max_recommendations_per_category
        port_result = self.port_recommender.recommend_ports(
            cargo_location=request.cargo_location,
            destination=request.destination,
            mode=analysis.recommended_mode,
            cargo_category=analysis.cargo_category,
            origin_coordinates=state.get("origin_coordinates"),
            destination_coordinates=state.get("destination_coordinates"),
            hazardous=request.hazardous,
            temperature_controlled=request.temperature_controlled,
            load_type_hint=analysis.load_type_hint,
            top_k=max_recs,
        )
        return {"port_result": port_result}

    def _node_recommend_routes(self, state: _PlanningState) -> Dict[str, Any]:
        analysis = state["analysis"]
        port_result = state["port_result"]
        origin_ids = [p.port_id for p in port_result.origin_ports]
        dest_ids = [p.port_id for p in port_result.destination_ports]

        if not origin_ids or not dest_ids:
            return {
                "route_result": RouteSearchResult(
                    routes=[],
                    warnings=[
                        "Route discovery skipped because both origin and destination candidate ports are required."
                    ],
                )
            }

        route_result = self.route_recommender.recommend_routes(
            origin_port_ids=origin_ids,
            destination_port_ids=dest_ids,
            mode=analysis.recommended_mode,
            cargo_category=analysis.cargo_category,
        )
        return {"route_result": route_result}

    def _node_match_partners(self, state: _PlanningState) -> Dict[str, Any]:
        request = state["request"]
        analysis = state["analysis"]
        port_result = state["port_result"]
        origin_ids = [p.port_id for p in port_result.origin_ports]
        dest_ids = [p.port_id for p in port_result.destination_ports]
        max_recs = self.analyzer.validation_config.max_recommendations_per_category

        partner_result = self.partner_matcher.match_partners(
            cargo_location=request.cargo_location,
            destination=request.destination,
            mode=analysis.recommended_mode,
            cargo_category=analysis.cargo_category,
            origin_port_ids=origin_ids,
            destination_port_ids=dest_ids,
            top_k_per_role=max_recs,
        )
        return {"partner_result": partner_result}

    @staticmethod
    def _determine_data_source(
        port_result: PortSearchResult,
        route_result: RouteSearchResult,
        partner_result: PartnerSearchResult,
    ) -> DataSourceType:
        all_sources: set[str] = set()
        for item in [*port_result.origin_ports, *port_result.destination_ports, *route_result.routes]:
            all_sources.add(item.data_source)
        partner_groups = partner_result.partners
        for item in (
            partner_groups.freight_forwarders
            + partner_groups.origin_customs_brokers
            + partner_groups.destination_customs_brokers
            + partner_groups.transporters
        ):
            all_sources.add(item.data_source)

        if not all_sources or all_sources == {"demo"}:
            return DataSourceType.DEMO
        if all_sources == {"verified"}:
            return DataSourceType.VERIFIED
        return DataSourceType.MIXED

    @staticmethod
    def _determine_planning_status(
        analysis: ShipmentAnalysis,
        port_result: PortSearchResult,
    ) -> PlanningStatus:
        if not port_result.origin_ports or not port_result.destination_ports:
            return (
                PlanningStatus.NEEDS_CLARIFICATION
                if not analysis.is_complete_for_planning
                else PlanningStatus.NO_VIABLE_OPTIONS
            )
        if not analysis.is_complete_for_planning:
            return PlanningStatus.NEEDS_CLARIFICATION
        return PlanningStatus.RECOMMENDATIONS_GENERATED

    @staticmethod
    def _build_next_steps(
        analysis: ShipmentAnalysis,
        port_result: PortSearchResult,
        route_result: RouteSearchResult,
        partner_groups: PartnerRecommendationsGroup,
    ) -> List[str]:
        steps: List[str] = []
        if not analysis.is_complete_for_planning and analysis.clarification_questions:
            steps.append(
                "Provide the missing shipment details (weight/dimensions/ready date) to refine mode and load sizing."
            )
        if port_result.origin_ports and port_result.destination_ports:
            steps.append(
                "Compare recommended origin and destination ports and review advisory score breakdowns."
            )
        else:
            steps.append(
                "Verify origin/destination locations or cargo requirements because a full port pair could not be matched."
            )
        if route_result.routes:
            steps.append(
                "Confirm live carrier schedules, transit times, and freight quotes for the shortlisted corridor(s)."
            )
        if (
            partner_groups.freight_forwarders
            or partner_groups.origin_customs_brokers
            or partner_groups.destination_customs_brokers
            or partner_groups.transporters
        ):
            steps.append(
                "Select preferred partners to send collaboration invitations (no booking is confirmed automatically)."
            )
        return steps

    def _build_deterministic_summary(
        self,
        request: ShipmentRequest,
        analysis: ShipmentAnalysis,
        port_result: PortSearchResult,
        route_result: RouteSearchResult,
        data_source: DataSourceType,
    ) -> str:
        origin_text = (
            ", ".join(f"{p.port_name} ({p.port_code})" for p in port_result.origin_ports)
            or "none matched"
        )
        dest_text = (
            ", ".join(f"{p.port_name} ({p.port_code})" for p in port_result.destination_ports)
            or "none matched"
        )
        route_count = len(route_result.routes)
        return (
            f"Planning summary for shipment {request.shipment_id} ({request.cargo_location} -> "
            f"{request.destination}, {analysis.cargo_category}, mode={analysis.recommended_mode}): "
            f"Candidate origin ports: {origin_text}. Candidate destination ports: {dest_text}. "
            f"Matched {route_count} cataloged corridor(s). "
            f"All scores are advisory heuristics based on {data_source.value} data; verify live schedules, "
            "rates, and partner availability before confirming any booking."
        )

    def _maybe_generate_llm_summary(
        self,
        request: ShipmentRequest,
        fallback_summary: str,
    ) -> str:
        """Optional OpenAI-compatible narrative summary strictly grounded in deterministic summary."""
        if not (self.llm_enabled and request.include_llm_summary):
            return fallback_summary
        api_key = os.getenv("LLM_API_KEY", "").strip()
        if not api_key:
            return fallback_summary
        try:
            from openai import OpenAI  # type: ignore import-not-found
        except ImportError:
            return fallback_summary

        try:
            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            )
            response = client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.2,
                max_tokens=180,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Rewrite the provided logistics planning summary concisely for a first-time exporter. "
                            "Do NOT add any port names, transit times, schedules, freight rates, or company names "
                            "that are not already present in the input."
                        ),
                    },
                    {"role": "user", "content": fallback_summary},
                ],
            )
            content = (response.choices[0].message.content or "").strip()
            return content or fallback_summary
        except Exception:
            return fallback_summary

    def _node_assemble_plan(self, state: _PlanningState) -> Dict[str, Any]:
        request = state["request"]
        analysis = state["analysis"]
        port_result = state["port_result"]
        route_result = state["route_result"]
        partner_result = state["partner_result"]

        route_warnings: List[str] = list(route_result.warnings)
        for route in route_result.routes:
            route_warnings.extend(route.warnings)

        combined_warnings = _dedupe_preserve_order(
            [
                *analysis.warnings,
                *port_result.warnings,
                *route_warnings,
                *partner_result.warnings,
            ]
        )
        data_source = self._determine_data_source(port_result, route_result, partner_result)
        planning_status = self._determine_planning_status(analysis, port_result)
        next_steps = self._build_next_steps(
            analysis, port_result, route_result, partner_result.partners
        )
        fallback_summary = self._build_deterministic_summary(
            request, analysis, port_result, route_result, data_source
        )
        summary = self._maybe_generate_llm_summary(request, fallback_summary)

        plan = LogisticsPlanResponse(
            shipment_id=request.shipment_id,
            exporter_id=request.exporter_id,
            planning_status=planning_status,
            shipment_analysis=analysis,
            origin_port_recommendations=port_result.origin_ports,
            destination_port_recommendations=port_result.destination_ports,
            route_recommendations=route_result.routes,
            partner_recommendations=partner_result.partners,
            summary=summary,
            next_steps=next_steps,
            warnings=combined_warnings,
            data_source=data_source,
        )
        if self.persist_plan:
            self.data_loader.save_plan(plan)
        return {"plan": plan}

    def generate_plan(
        self,
        request: ShipmentRequest,
        *,
        origin_coordinates: Optional[Tuple[float, float]] = None,
        destination_coordinates: Optional[Tuple[float, float]] = None,
    ) -> LogisticsPlanResponse:
        """Execute the full planning pipeline and return a validated LogisticsPlanResponse."""
        if not isinstance(request, ShipmentRequest):
            raise TypeError("request must be a ShipmentRequest instance.")

        try:
            final_state = self._graph.invoke(
                {
                    "request": request,
                    "origin_coordinates": origin_coordinates,
                    "destination_coordinates": destination_coordinates,
                }
            )
            return final_state["plan"]
        except (ShipmentAnalysisError, InvalidPortReferenceError, DataLoaderError):
            raise
        except Exception as exc:
            raise PlanningAgentError(
                f"Unexpected error while generating logistics plan for '{request.shipment_id}': {exc}"
            ) from exc
