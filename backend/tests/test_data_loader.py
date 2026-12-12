"""Unit tests for app.data_loader across JSON, Pandas, and SQLite backends."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.data_loader import DataLoaderError, IdempotencyConflictError, LogisticsDataLoader, RecordNotFoundError
from app.schemas import (
    AgentEvent,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationRecord,
    CollaborationStatus,
    DeliveryStatus,
    EventDelivery,
    EventDeliveryStatus,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
)


def test_json_backend_loads_records_and_dataframes() -> None:
    loader = LogisticsDataLoader(backend="json")

    ports = loader.load_ports()
    routes = loader.load_routes()
    partners = loader.load_partners()

    assert len(ports) == 10
    assert len(routes) == 7
    assert len(partners) == 9

    ports_df = loader.get_ports_df()
    routes_df = loader.get_routes_df()
    partners_df = loader.get_partners_df()

    assert isinstance(ports_df, pd.DataFrame)
    assert len(ports_df) == 10
    assert {"port_id", "port_code", "port_type", "country"}.issubset(ports_df.columns)
    assert len(routes_df) == 7
    assert len(partners_df) == 9


def test_lookup_helpers_and_not_found_errors() -> None:
    loader = LogisticsDataLoader(backend="json")

    chennai = loader.get_port_by_code("inmaa")
    assert chennai.port_id == "PORT-INMAA"
    assert chennai.name == "Chennai Port"

    kamarajar = loader.get_port_by_id("PORT-INENR")
    assert kamarajar.port_code == "INENR"

    partner = loader.get_partner_by_id("PTR-FF-001")
    assert partner.service_type == PartnerServiceType.FREIGHT_FORWARDER

    with pytest.raises(RecordNotFoundError):
        loader.get_port_by_code("ZZZZZ")

    with pytest.raises(RecordNotFoundError):
        loader.get_partner_by_id("PTR-NONEXISTENT")


def test_data_loader_configuration_and_file_errors(tmp_path: Path) -> None:
    with pytest.raises(DataLoaderError, match="Unsupported DATA_BACKEND"):
        LogisticsDataLoader(backend="csv")  # type: ignore[arg-type]

    with pytest.raises(DataLoaderError, match="DATABASE_URL is required"):
        LogisticsDataLoader(backend="sqlite")

    missing_dir_loader = LogisticsDataLoader(backend="json", data_dir=tmp_path)
    with pytest.raises(DataLoaderError, match="Dataset file not found"):
        missing_dir_loader.load_ports()

    (tmp_path / "ports.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(DataLoaderError, match="Malformed JSON"):
        missing_dir_loader.load_ports()


def test_sqlite_backend_seeding_plan_and_collaboration_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "test_logithon.db"
    loader = LogisticsDataLoader(
        backend="sqlite",
        database_url=f"sqlite:///{db_path.as_posix()}",
    )

    counts = loader.seed_database_from_json()
    assert counts == {"ports": 10, "routes": 7, "partners": 9}
    assert len(loader.load_ports(force_reload=True)) == 10
    assert len(loader.load_routes(force_reload=True)) == 7
    assert len(loader.load_partners(force_reload=True)) == 9

    sample_plan = LogisticsPlanResponse(
        shipment_id="SHP001",
        exporter_id="EXP001",
        planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
        shipment_analysis=ShipmentAnalysis(
            cargo_type="Electronic components",
            cargo_category="electronics",
            recommended_mode="sea",
            mode_recommendation_reason="Demo reason",
        ),
    )
    loader.save_plan(sample_plan)
    loaded_plan = loader.get_plan("SHP001")
    assert loaded_plan is not None
    assert loaded_plan.shipment_id == "SHP001"
    assert loader.get_plan("SHP-MISSING") is None

    collab = CollaborationRecord(
        collaboration_id="COL-001",
        shipment_id="SHP001",
        exporter_id="EXP001",
        partner_id="PTR-FF-001",
        partner_name="Coromandel Global Freight Solutions (Fictional Demo)",
        partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
        requested_responsibility="Ocean freight forwarding INMAA -> SGSIN",
        status=CollaborationStatus.INVITED,
    )
    loader.save_collaboration(collab)
    listed = loader.list_collaborations(shipment_id="SHP001")
    assert len(listed) == 1
    assert listed[0].status == CollaborationStatus.INVITED

    updated = loader.update_collaboration_status(
        "COL-001",
        CollaborationStatus.ACCEPTED,
        partner_note="Ready to quote LCL consolidation.",
    )
    assert updated.status == CollaborationStatus.ACCEPTED
    assert updated.partner_note == "Ready to quote LCL consolidation."


def test_sqlite_event_persistence_and_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "events_loader.db"
    loader = LogisticsDataLoader(
        backend="sqlite",
        database_url=f"sqlite:///{db_path.as_posix()}",
    )

    evt = AgentEvent(
        event_id="EVT-SQL-001",
        shipment_id="SHP001",
        event_type=AgentEventType.PLAN_GENERATED,
        source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
        target_agent=AgentName.COORDINATOR_AGENT,
        correlation_id="COR-1",
        idempotency_key="sql-evt-001",
        payload=AgentEventPayload(summary="SQLite persisted event"),
    )
    delivery = EventDelivery(
        delivery_id="DLV-SQL-001",
        event_id="EVT-SQL-001",
        shipment_id="SHP001",
        recipient_agent=AgentName.COORDINATOR_AGENT,
        consumer_idempotency_key="EVT-SQL-001:coordinator_agent",
        delivery_status=DeliveryStatus.PENDING,
    )
    saved_evt, created = loader.save_event_with_deliveries(
        evt,
        [delivery],
        is_same_event=lambda e: e.payload == evt.payload and e.event_type == evt.event_type,
    )
    assert created is True
    assert saved_evt.event_id == "EVT-SQL-001"

    # Idempotent match returns winning event without raising
    replayed, created_again = loader.save_event_with_deliveries(
        evt.model_copy(update={"event_id": "EVT-SQL-002"}),
        [delivery.model_copy(update={"delivery_id": "DLV-SQL-002"})],
        is_same_event=lambda e: e.payload == evt.payload and e.event_type == evt.event_type,
    )
    assert created_again is False
    assert replayed.event_id == "EVT-SQL-001"

    # Conflicting payload raises IdempotencyConflictError
    with pytest.raises(IdempotencyConflictError, match="conflicting event"):
        loader.save_event_with_deliveries(
            evt.model_copy(update={"event_id": "EVT-SQL-003"}),
            [delivery],
            is_same_event=lambda _e: False,
        )

    fetched = loader.get_event("EVT-SQL-001")
    assert fetched.idempotency_key == "sql-evt-001"
    assert loader.list_events_for_agent(AgentName.COORDINATOR_AGENT)[0].event_id == "EVT-SQL-001"
    assert loader.list_deliveries_for_event("EVT-SQL-001")[0].delivery_id == "DLV-SQL-001"
