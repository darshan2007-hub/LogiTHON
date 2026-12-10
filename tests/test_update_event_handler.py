"""Tests for UpdateEventHandler recipient resolution and unsupported/missing shipment safety."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.schemas import (
    AgentEvent,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationRecord,
    CollaborationStatus,
    LogisticsPlanResponse,
    PartnerServiceType,
    PlanningStatus,
    ShipmentAnalysis,
    StakeholderRole,
)
from app.update_event_handler import UnsupportedUpdateEventError, UpdateEventHandler


def _seed_plan(loader: LogisticsDataLoader) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id="SHP001",
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Sea LCL",
                package_count=100,
                total_weight_kg=5000.0,
            ),
        )
    )


def test_resolves_only_exporter_and_accepted_collaborators(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)

    # Accepted forwarder with bound account identity -> included under partner_user_id
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-ACC",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-FF-ACC",
            partner_user_id="USR-FF-ACC",
            partner_name="Accepted Forwarder",
            partner_service_type=PartnerServiceType.FREIGHT_FORWARDER,
            requested_responsibility="Ocean freight",
            invited_by="EXP001",
            status=CollaborationStatus.ACCEPTED,
        )
    )
    # Accepted collaborator WITHOUT partner_user_id -> MUST NOT notify business partner_id
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-ACC-UNBOUND",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-TR-UNBOUND",
            partner_user_id=None,
            partner_name="Unbound Transporter",
            partner_service_type=PartnerServiceType.TRANSPORTER,
            requested_responsibility="Drayage",
            invited_by="EXP001",
            status=CollaborationStatus.ACCEPTED,
        )
    )
    # Pending (INVITED) and REJECTED customs brokers even WITH bound accounts -> must NEVER receive notifications
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-INV",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-CB-INV",
            partner_user_id="USR-CB-INV",
            partner_name="Invited Broker",
            partner_service_type=PartnerServiceType.ORIGIN_CUSTOMS_BROKER,
            requested_responsibility="Origin customs",
            invited_by="EXP001",
            status=CollaborationStatus.INVITED,
        )
    )
    loader.save_collaboration(
        CollaborationRecord(
            collaboration_id="COL-REJ",
            shipment_id="SHP001",
            exporter_id="EXP001",
            partner_id="PRT-CB-REJ",
            partner_user_id="USR-CB-REJ",
            partner_name="Rejected Broker",
            partner_service_type=PartnerServiceType.ORIGIN_CUSTOMS_BROKER,
            requested_responsibility="Origin customs",
            invited_by="EXP001",
            status=CollaborationStatus.REJECTED,
        )
    )

    handler = UpdateEventHandler(data_loader=loader)
    evt = AgentEvent(
        event_id="EVT-DOCFAIL-1",
        shipment_id="SHP001",
        event_type=AgentEventType.DOCUMENT_VALIDATION_FAILED,
        source_agent=AgentName.DOCUMENT_AGENT,
        correlation_id="COR-EH-01",
        idempotency_key="docfail-1",
        payload=AgentEventPayload(
            summary="Invoice validation failed",
            data_source="system",
            details={"document_type": "COMMERCIAL_INVOICE", "error_count": 1},
        ),
    )
    res = handler.handle_event(evt)

    recipient_ids = {n.recipient_user_id for n in res.notifications}
    assert recipient_ids == {"EXP001", "USR-FF-ACC"}
    assert "PRT-FF-ACC" not in recipient_ids
    assert "PRT-TR-UNBOUND" not in recipient_ids
    assert "USR-CB-INV" not in recipient_ids
    assert "USR-CB-REJ" not in recipient_ids


def test_missing_shipment_and_unknown_event_rejected_safely(tmp_path: Path) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    handler = UpdateEventHandler(data_loader=loader)

    orphan_evt = AgentEvent(
        event_id="EVT-ORPHAN",
        shipment_id="SHP-UNKNOWN",
        event_type=AgentEventType.DOCUMENT_UPLOADED,
        source_agent=AgentName.DOCUMENT_AGENT,
        correlation_id="COR-ORPHAN",
        idempotency_key="orphan-1",
        payload=AgentEventPayload(summary="Orphan upload", data_source="system"),
    )
    with pytest.raises(RecordNotFoundError):
        handler.handle_event(orphan_evt)

    # Simulate an unrecognized event_type value via model_construct
    bad_evt = AgentEvent.model_construct(
        event_id="EVT-BADTYPE",
        shipment_id="SHP001",
        event_type="UNKNOWN_FUTURE_EVENT",
        source_agent=AgentName.DOCUMENT_AGENT,
        correlation_id="COR-BADTYPE",
        payload=AgentEventPayload(summary="Unknown", data_source="system"),
        idempotency_key="badtype-1",
    )
    with pytest.raises(UnsupportedUpdateEventError):
        handler.handle_event(bad_evt)
