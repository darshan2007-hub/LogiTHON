"""Unit and persistence tests for app.event_service and Stage 6 event schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.event_service import DuplicateEventError, EventService, InvalidEventStateError
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventStatusUpdateRequest,
    AgentEventType,
    AgentName,
    EventDeliveryStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str = "SHP001") -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Demo sea shipment",
            ),
        )
    )


def test_event_creation_targeted_and_broadcast_delivery(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    service = EventService(data_loader=loader)

    targeted = service.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="evt-targeted-1",
            payload=AgentEventPayload(
                summary="Plan generated for SHP001",
                related_record_id="SHP001",
                details={"recommended_mode": "sea"},
            ),
        )
    )
    broadcast = service.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.BLOCKER_DETECTED,
            source_agent=AgentName.BLOCKER_AGENT,
            target_agent=None,
            idempotency_key="evt-broadcast-1",
            payload=AgentEventPayload(summary="Missing commercial invoice detected"),
        )
    )

    assert targeted.delivery_status == EventDeliveryStatus.PENDING
    assert targeted.target_agent == AgentName.COORDINATOR_AGENT
    assert broadcast.target_agent is None

    coord_all = service.list_events_for_agent(AgentName.COORDINATOR_AGENT, include_broadcast=True)
    assert [e.event_id for e in coord_all] == [targeted.event_id, broadcast.event_id]

    coord_targeted_only = service.list_events_for_agent(
        AgentName.COORDINATOR_AGENT, include_broadcast=False
    )
    assert [e.event_id for e in coord_targeted_only] == [targeted.event_id]

    doc_agent_events = service.list_events_for_agent(AgentName.DOCUMENT_AGENT, include_broadcast=True)
    assert [e.event_id for e in doc_agent_events] == [broadcast.event_id]


def test_event_schema_validation_rejects_arbitrary_metadata_and_unknown_agent() -> None:
    with pytest.raises(ValidationError):
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent="unknown_agent",  # type: ignore[arg-type]
            idempotency_key="key-1",
            payload=AgentEventPayload(summary="Bad agent"),
        )

    with pytest.raises(ValidationError):
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PLAN_GENERATED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            idempotency_key="key-2",
            payload=AgentEventPayload(summary="Extra field"),
            unexpected_metadata="blocked",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        AgentEventPayload(summary="Secret leak attempt", details={"api_key": "sk-test-123"})

    with pytest.raises(ValidationError):
        AgentEventStatusUpdateRequest(delivery_status="failed")


def test_idempotency_replay_and_conflict_prevention(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    service = EventService(data_loader=loader)

    req = AgentEventCreateRequest(
        shipment_id="SHP001",
        event_type=AgentEventType.DOCUMENT_UPLOADED,
        source_agent=AgentName.DOCUMENT_AGENT,
        target_agent=AgentName.COORDINATOR_AGENT,
        idempotency_key="doc-upload-001",
        payload=AgentEventPayload(summary="Packing list uploaded"),
    )
    first, created_1 = service.publish_event_with_status(req)
    second, created_2 = service.publish_event_with_status(req)

    assert created_1 is True
    assert created_2 is False
    assert first.event_id == second.event_id
    assert len(service.list_events(shipment_id="SHP001")) == 1

    conflicting_req = AgentEventCreateRequest(
        shipment_id="SHP001",
        event_type=AgentEventType.DOCUMENT_MISSING,
        source_agent=AgentName.DOCUMENT_AGENT,
        idempotency_key="doc-upload-001",
        payload=AgentEventPayload(summary="Conflicting event reusing idempotency key"),
    )
    with pytest.raises(DuplicateEventError, match="conflicting event"):
        service.publish_event(conflicting_req)


def test_invalid_shipment_and_shipment_created_kickoff(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    service = EventService(data_loader=loader)

    # SHIPMENT_CREATED may arrive before a plan exists
    kickoff = service.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP-NEW",
            event_type=AgentEventType.SHIPMENT_CREATED,
            source_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="shp-new-created",
            payload=AgentEventPayload(summary="New shipment registered"),
            timestamp=datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc),
        )
    )
    assert kickoff.shipment_id == "SHP-NEW"

    # Downstream shipment events require an existing shipment plan
    with pytest.raises(RecordNotFoundError, match="not found"):
        service.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP-DOES-NOT-EXIST",
                event_type=AgentEventType.BLOCKER_DETECTED,
                source_agent=AgentName.BLOCKER_AGENT,
                idempotency_key="missing-shp-evt",
                payload=AgentEventPayload(summary="Should fail"),
            )
        )


def test_event_status_transitions_and_safe_failure_recording(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader, "SHP001")
    service = EventService(data_loader=loader)

    evt1 = service.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.STAKEHOLDER_UPDATE_REQUIRED,
            source_agent=AgentName.UPDATE_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="upd-001",
            payload=AgentEventPayload(summary="Notify exporter of port recommendation"),
        )
    )
    delivered = service.mark_event_delivered(evt1.event_id)
    assert delivered.delivery_status == EventDeliveryStatus.DELIVERED

    processed = service.mark_event_processed(evt1.event_id)
    assert processed.delivery_status == EventDeliveryStatus.PROCESSED
    assert processed.processed_at is not None

    with pytest.raises(InvalidEventStateError):
        service.mark_event_failed(evt1.event_id, "Cannot overwrite processed event")

    evt2 = service.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_VALIDATION_FAILED,
            source_agent=AgentName.DOCUMENT_AGENT,
            idempotency_key="doc-fail-001",
            payload=AgentEventPayload(summary="Validation crashed"),
        )
    )
    failed = service.mark_event_failed(
        evt2.event_id,
        "Upstream error using Bearer supersecrettoken123 during schema check",
    )
    assert failed.delivery_status == EventDeliveryStatus.FAILED
    assert failed.error_detail is not None
    assert "supersecrettoken123" not in failed.error_detail
    assert "[REDACTED]" in failed.error_detail


def test_event_persistence_after_json_and_sqlite_reload(tmp_path: Path) -> None:
    # 1) JSON reload persistence
    state_dir = tmp_path / "json_events_state"
    json_loader_1 = LogisticsDataLoader(backend="json", state_dir=state_dir)
    _seed_plan(json_loader_1, "SHP001")
    json_svc_1 = EventService(data_loader=json_loader_1)
    evt = json_svc_1.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PARTNER_INVITED,
            source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
            target_agent=AgentName.UPDATE_AGENT,
            idempotency_key="persist-json-1",
            payload=AgentEventPayload(summary="Partner PTR-FF-001 invited", is_fictional_demo=True),
        )
    )

    json_loader_2 = LogisticsDataLoader(backend="json", state_dir=state_dir)
    json_svc_2 = EventService(data_loader=json_loader_2)
    reloaded_json = json_svc_2.get_event(evt.event_id)
    assert reloaded_json.idempotency_key == "persist-json-1"
    assert reloaded_json.payload.is_fictional_demo is True

    # 2) SQLite reload persistence
    db_url = f"sqlite:///{(tmp_path / 'events.db').as_posix()}"
    sql_loader_1 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(sql_loader_1, "SHP001")
    sql_svc_1 = EventService(data_loader=sql_loader_1)
    sql_evt = sql_svc_1.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="persist-sql-1",
            payload=AgentEventPayload(summary="Task created for invoice upload"),
        )
    )
    sql_svc_1.mark_event_processed(sql_evt.event_id)

    sql_loader_2 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    sql_svc_2 = EventService(data_loader=sql_loader_2)
    reloaded_sql = sql_svc_2.get_event(sql_evt.event_id)
    assert reloaded_sql.delivery_status == EventDeliveryStatus.PROCESSED
    assert len(sql_svc_2.list_events(shipment_id="SHP001")) == 1
