"""End-to-end event integration tests verifying Document/Blocker -> UpdateAgent pipeline & safety."""

from __future__ import annotations

import json
from pathlib import Path

from app.blocker_service import BlockerService
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventType,
    AgentName,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    DeliveryStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
    ShipmentTaskCreateRequest,
)
from app.update_agent import UpdateAgent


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


def test_cross_agent_events_generate_sanitized_updates_without_leaking_secrets(
    tmp_path: Path,
) -> None:
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    _seed_plan(loader)
    delivery_svc = EventDeliveryService(data_loader=loader)
    event_svc = EventService(data_loader=loader, delivery_service=delivery_svc)

    # Upload a mismatched invoice with sensitive street address & process via DocumentService
    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
        event_service=event_svc,
    )
    doc_meta, _ = doc_svc.upload_document(
        shipment_id="SHP001",
        filename="invoice.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\nInvoice Number: INV-UPD-1\n"
            b"Exporter Name: Chennai Tech\nExporter Address: PRIVATE HOUSE NO 88\n"
            b"Consignee Name: Singapore Co\nCargo Description: Electronic components\n"
            b"Gross Weight: 3000 kg\nTotal Value: 50000\nCurrency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=True,
    )
    storage_key = loader.get_document_storage_key(doc_meta.document_id)

    # Trigger BlockerService -> emits BLOCKER_DETECTED
    BlockerService(data_loader=loader, event_service=event_svc).analyze_shipment(
        "SHP001", actor_id="EXP001"
    )

    # Also invite and accept a freight forwarder collaboration & publish event
    partner = loader.load_partners()[0]
    collab_svc = CollaborationService(data_loader=loader)
    collab = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partner.partner_id,
            partner_service_type=partner.service_type,
            invited_by="EXP001",
        )
    )
    collab_svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=collab.collaboration_id,
            partner_id=partner.partner_id,
            response="accepted",
        )
    )
    task = collab_svc.create_task(
        "SHP001",
        ShipmentTaskCreateRequest(title="Confirm booking", created_by="EXP001"),
    )
    assert task.task_id

    agent = UpdateAgent(
        data_loader=loader, delivery_service=delivery_svc, event_service=event_svc
    )
    outcomes = agent.process_pending_deliveries()
    assert len(outcomes) >= 3
    assert all(
        o.delivery.recipient_agent == AgentName.UPDATE_AGENT
        and o.delivery.delivery_status == DeliveryStatus.PROCESSED
        for o in outcomes
    )

    updates = loader.list_updates("SHP001")
    event_types_covered = {u.event_type for u in updates}
    assert {
        AgentEventType.DOCUMENT_UPLOADED.value,
        AgentEventType.DOCUMENT_VALIDATION_FAILED.value,
        AgentEventType.BLOCKER_DETECTED.value,
    }.issubset(event_types_covered)

    serialized = json.dumps([u.model_dump(mode="json") for u in updates])
    assert "PRIVATE HOUSE NO 88" not in serialized
    assert storage_key not in serialized
    assert str(tmp_path) not in serialized
