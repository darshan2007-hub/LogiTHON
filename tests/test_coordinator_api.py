"""Stage 9.3d tests for Coordinator API routes, auth boundaries, shipment scope, and restarts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CollaborationInviteRequest,
    CollaborationRespondRequest,
    CoordinationPhase,
    DeliveryStatus,
    DocumentStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)


def _bearer(actor_id: str, secret: str = "coord-api-secret") -> dict[str, str]:
    tok = create_signed_user_token(actor_id, secret=secret)
    return {"Authorization": f"Bearer {tok}"}


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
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


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_coordinator_api_auth_shipment_isolation_lease_guard_and_restart(
    tmp_path: Path, backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "coord-api-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "coord-internal-secret")
    monkeypatch.setenv("EMIT_WORKFLOW_EVENTS", "true")
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    db_url = f"sqlite:///{(tmp_path / 'coord_api.db').as_posix()}"

    def _new_loader() -> LogisticsDataLoader:
        ldr = (
            LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
            if backend == "json"
            else LogisticsDataLoader(backend="sqlite", database_url=db_url)
        )
        return ldr

    loader = _new_loader()
    if backend == "sqlite":
        loader.seed_database_from_json()

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app)

    # 1) Create SHP001 via API planning endpoint (with EMIT_WORKFLOW_EVENTS=true -> emits SHIPMENT_CREATED + PLAN_GENERATED)
    plan_req = {
        "exporter_id": "EXP001",
        "shipment_id": "SHP001",
        "cargo_location": "Chennai, India",
        "destination": "Singapore",
        "product_description": "Electronic components",
        "package_count": 100,
        "package_type": "Cartons",
        "total_weight_kg": 5000,
        "shipping_mode": "sea",
    }
    p1 = client.post("/api/v1/planning/generate", headers=_bearer("EXP001"), json=plan_req)
    assert p1.status_code == 200
    # Identical retry of /planning/generate must NOT create duplicate SHIPMENT_CREATED / PLAN_GENERATED events
    p1_retry = client.post("/api/v1/planning/generate", headers=_bearer("EXP001"), json=plan_req)
    assert p1_retry.status_code == 200
    assert len(loader.list_events(shipment_id="SHP001")) == 2

    # Seed SHP002 with its own unprocessed document and delivery to prove strict isolation
    _seed_plan(loader, "SHP002")
    doc_svc = DocumentService(
        data_loader=loader,
        storage=LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs"),
        storage_config=DocumentStorageConfig(storage_dir=tmp_path / "docs"),
    )
    doc_s2, _ = doc_svc.upload_document(
        shipment_id="SHP002",
        filename="s2.txt",
        content_type="text/plain",
        data=b"COMMERCIAL INVOICE\nInvoice Number: INV-S2\nGross Weight: 5000 kg\n",
        uploaded_by="EXP001",
        auto_process=False,
    )

    # Prepare partners: accepted user USR-FF-1, invited USR-INV-1, rejected USR-REJ-1
    partners = loader.load_partners()
    collab_svc = CollaborationService(data_loader=loader)
    col_acc = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partners[0].partner_id,
            partner_user_id="USR-FF-1",
            partner_service_type=partners[0].service_type,
            invited_by="EXP001",
        )
    )
    collab_svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=col_acc.collaboration_id,
            partner_id=partners[0].partner_id,
            partner_user_id="USR-FF-1",
            response="accepted",
        ),
        authenticated_actor_id="USR-FF-1",
    )
    col_inv = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partners[1].partner_id,
            partner_user_id="USR-INV-1",
            partner_service_type=partners[1].service_type,
            invited_by="EXP001",
        )
    )
    col_rej = collab_svc.invite_partner(
        CollaborationInviteRequest(
            shipment_id="SHP001",
            partner_id=partners[2].partner_id,
            partner_user_id="USR-REJ-1",
            partner_service_type=partners[2].service_type,
            invited_by="EXP001",
        )
    )
    collab_svc.respond_to_invitation(
        CollaborationRespondRequest(
            collaboration_id=col_rej.collaboration_id,
            partner_id=partners[2].partner_id,
            partner_user_id="USR-REJ-1",
            response="rejected",
        ),
        authenticated_actor_id="USR-REJ-1",
    )
    assert col_inv.collaboration_id

    # 2) Auth boundaries on GET/POST coordination endpoints
    assert client.get("/api/v1/shipments/SHP001/coordination").status_code == 401
    assert client.post("/api/v1/shipments/SHP001/coordinate").status_code == 401
    assert (
        client.get("/api/v1/shipments/SHP001/coordination", headers=_bearer("EXP002")).status_code
        == 403
    )
    assert (
        client.post("/api/v1/shipments/SHP001/coordinate", headers=_bearer("EXP002")).status_code
        == 403
    )
    # Invited, rejected, and raw business partner_id tokens are all rejected (403)
    for blocked_actor in ("USR-INV-1", "USR-REJ-1", partners[0].partner_id):
        assert (
            client.get(
                "/api/v1/shipments/SHP001/coordination", headers=_bearer(blocked_actor)
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/shipments/SHP001/coordinate", headers=_bearer(blocked_actor)
            ).status_code
            == 403
        )

    # Global lease recovery MUST NEVER be permitted via user-triggered coordinate endpoint (403)
    assert (
        client.post(
            "/api/v1/shipments/SHP001/coordinate",
            headers=_bearer("EXP001"),
            json={"recover_leases": True, "cascade": True},
        ).status_code
        == 403
    )

    # 3) Authorized exporter triggers shipment-scoped coordination -> processes SHP001 ONLY
    coord_user = client.post(
        "/api/v1/shipments/SHP001/coordinate",
        headers=_bearer("EXP001"),
        json={"cascade": True, "max_cascade_rounds": 3},
    )
    assert coord_user.status_code == 200
    body = coord_user.json()
    assert body["shipment_id"] == "SHP001"
    assert body["recovered_leases"] is None
    assert body["coordinator_processed"] >= 5
    assert body["update_deliveries_processed"] >= 5
    assert body["more_work_available"] is False

    # SHP002 document and pending deliveries remain untouched!
    assert loader.get_document(doc_s2.document_id).processing_status == DocumentStatus.UPLOADED
    dlv_svc = EventDeliveryService(data_loader=loader)
    assert len(dlv_svc.list_pending_deliveries(AgentName.COORDINATOR_AGENT, shipment_id="SHP002")) >= 1

    # Accepted collaborator USR-FF-1 CAN read GET /coordination; physical PlanningStatus intact
    coord_get = client.get("/api/v1/shipments/SHP001/coordination", headers=_bearer("USR-FF-1"))
    assert coord_get.status_code == 200
    gjson = coord_get.json()
    assert gjson["shipment_id"] == "SHP001"
    assert gjson["coordination_phase"] == CoordinationPhase.ATTENTION_REQUIRED.value
    assert gjson["open_blocker_count"] >= 1
    assert gjson["advisory_scope"] == "agent_coordination_only"
    assert loader.get_plan("SHP001").planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED

    # 4) Internal coordinator delivery endpoint rejects users (401) and non-coordinator agents (403)
    assert client.post("/api/v1/agents/coordinator_agent/deliveries/process").status_code == 401
    assert (
        client.post(
            "/api/v1/agents/coordinator_agent/deliveries/process",
            headers=_bearer("EXP001"),
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/agents/coordinator_agent/deliveries/process",
            headers={
                "X-Internal-Agent-Token": "coord-internal-secret",
                "X-Authenticated-Agent": "update_agent",
            },
        ).status_code
        == 403
    )

    # Create an expired lease on SHP002 Coordinator delivery & trigger internal Coordinator recovery
    shp2_pending = dlv_svc.list_pending_deliveries(
        AgentName.COORDINATOR_AGENT, shipment_id="SHP002"
    )[0]
    t_past = datetime.now(timezone.utc) - timedelta(minutes=10)
    dlv_svc.claim_delivery(
        shp2_pending.delivery_id,
        acting_agent=AgentName.COORDINATOR_AGENT,
        worker_id="dead-worker",
        lease_seconds=10,
        now=t_past,
    )

    internal_proc = client.post(
        "/api/v1/agents/coordinator_agent/deliveries/process",
        headers={
            "X-Internal-Agent-Token": "coord-internal-secret",
            "X-Authenticated-Agent": "coordinator_agent",
        },
        json={"recover_leases": True, "cascade": True, "max_cascade_rounds": 3},
    )
    assert internal_proc.status_code == 200
    ip_json = internal_proc.json()
    assert ip_json["recovered_leases"]["recovered_count"] >= 1
    assert dlv_svc.get_delivery(shp2_pending.delivery_id).delivery_status == DeliveryStatus.PROCESSED
    if loader._engine is not None:
        loader._engine.dispose()

    # 5) Restart persistence check across fresh loader & FastAPI app
    loader2 = _new_loader()
    app2 = create_app()
    app2.dependency_overrides[get_data_loader] = lambda: loader2
    client2 = TestClient(app2)

    persisted_get = client2.get(
        "/api/v1/shipments/SHP001/coordination", headers=_bearer("EXP001")
    )
    assert persisted_get.status_code == 200
    assert persisted_get.json()["processed_event_count"] == gjson["processed_event_count"]
    assert persisted_get.json()["accepted_partner_count"] == 1
    if loader2._engine is not None:
        loader2._engine.dispose()
