"""Stage 9.3e end-to-end 5-agent workflow, CORS/frontend contract, and SQLite multi-process tests."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, create_signed_user_token, get_data_loader
from app.coordinator_agent import CoordinatorAgent
from app.data_loader import LogisticsDataLoader
from app.event_delivery_service import EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    BlockerStatus,
    CoordinationPhase,
    DeliveryStatus,
    LogisticsPlanResponse,
    OutboxStatus,
    PlanningStatus,
    ShipmentAnalysis,
    WorkflowEventOutboxRecord,
)


def _bearer(actor_id: str, secret: str = "stage9e-user-secret") -> dict[str, str]:
    tok = create_signed_user_token(actor_id, secret=secret)
    return {"Authorization": f"Bearer {tok}"}


def test_end_to_end_chennai_to_singapore_five_agent_workflow_and_frontend_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USER_AUTH_SECRET", "stage9e-user-secret")
    monkeypatch.setenv("INTERNAL_AGENT_AUTH_TOKEN", "stage9e-internal-secret")
    monkeypatch.setenv("EMIT_WORKFLOW_EVENTS", "true")
    monkeypatch.setenv("ALLOW_DEMO_COLLABORATIONS", "true")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173")
    monkeypatch.setenv("DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))

    db_url = f"sqlite:///{(tmp_path / 'e2e_workflow.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    loader.seed_database_from_json()

    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    client = TestClient(app)

    auth_exp = _bearer("EXP001")
    auth_ff = _bearer("USR-FF-E2E")

    # Verify CORS preflight / headers for frontend origin
    cors_resp = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # 1. Generate Chennai -> Singapore Electronics shipment plan (100 cartons, 5000 kg, 7.2 CBM)
    plan_resp = client.post(
        "/api/v1/planning/generate",
        headers=auth_exp,
        json={
            "exporter_id": "EXP001",
            "shipment_id": "SHP001",
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronics",
            "package_count": 100,
            "package_type": "Cartons",
            "total_weight_kg": 5000,
            "dimensions": {"length_cm": 60, "width_cm": 40, "height_cm": 30, "scope": "per_package"},
            "cargo_ready_date": "2026-12-20",
            "shipping_mode": "sea",
        },
    )
    assert plan_resp.status_code == 200
    plan_json = plan_resp.json()
    assert plan_json["shipment_analysis"]["total_volume_cbm"] == pytest.approx(7.2)
    assert plan_json["planning_status"] == PlanningStatus.RECOMMENDATIONS_GENERATED.value

    # Invite & accept freight forwarder under distinct partner_user_id
    ff_id = client.get("/api/v1/partners?service_type=freight_forwarder").json()["records"][0]["partner_id"]
    col_resp = client.post(
        "/api/v1/planning/collaborations/invite",
        headers=auth_exp,
        json={
            "shipment_id": "SHP001",
            "partner_id": ff_id,
            "partner_user_id": "USR-FF-E2E",
            "partner_service_type": "freight_forwarder",
            "invited_by": "EXP001",
        },
    )
    assert col_resp.status_code == 201
    col_id = col_resp.json()["collaboration_id"]
    assert (
        client.post(
            "/api/v1/planning/collaborations/respond",
            headers=auth_ff,
            json={"collaboration_id": col_id, "partner_id": ff_id, "response": "accepted"},
        ).status_code
        == 200
    )

    # Create a preparation task & checklist
    t_resp = client.post(
        "/api/v1/planning/SHP001/tasks",
        headers=auth_exp,
        json={"title": "Verify export invoice & packing list", "created_by": "EXP001"},
    )
    assert t_resp.status_code == 201
    task_id = t_resp.json()["task_id"]

    # 2 & 3. Upload Commercial Invoice (with controlled 7500 kg vs 5000 kg mismatch!) + valid Packing List
    inv_resp = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=false",
        headers=auth_exp,
        files={
            "file": (
                "commercial_invoice.txt",
                (
                    b"COMMERCIAL INVOICE\n"
                    b"Invoice Number: INV-93E-01\n"
                    b"Invoice Date: 2026-12-10\n"
                    b"Exporter Name: Chennai Electronics Pvt Ltd\n"
                    b"Consignee Name: Singapore Hub Pte Ltd\n"
                    b"Cargo Description: Electronics\n"
                    b"Quantity: 100\n"
                    b"Unit: cartons\n"
                    b"Gross Weight: 7500 kg\n"
                    b"Total Value: 45000\n"
                    b"Currency: USD\n"
                ),
                "text/plain",
            )
        },
    )
    assert inv_resp.status_code == 201
    inv_doc_id = inv_resp.json()["document_id"]

    pl_resp = client.post(
        "/api/v1/shipments/SHP001/documents?auto_process=false",
        headers=auth_exp,
        files={
            "file": (
                "packing_list.txt",
                (
                    b"PACKING LIST\n"
                    b"Packing List Number: PL-93E-01\n"
                    b"Exporter Name: Chennai Electronics Pvt Ltd\n"
                    b"Consignee Name: Singapore Hub Pte Ltd\n"
                    b"Cargo Description: Electronics\n"
                    b"Package Count: 100\n"
                    b"Package Type: Cartons\n"
                    b"Gross Weight: 5000 kg\n"
                    b"Total Volume CBM: 7.2\n"
                ),
                "text/plain",
            )
        },
    )
    assert pl_resp.status_code == 201
    pl_doc_id = pl_resp.json()["document_id"]

    # 4-8. Coordinator triggers full 4-step cascade on SHP001:
    # DocumentAgent processes both -> BlockerAgent detects gross weight mismatch -> Coordinator sets ATTENTION_REQUIRED -> UpdateAgent notifies EXP001 & USR-FF-E2E
    coord1 = client.post(
        "/api/v1/shipments/SHP001/coordinate",
        headers=auth_exp,
        json={"cascade": True, "max_cascade_rounds": 4},
    )
    assert coord1.status_code == 200
    c1_json = coord1.json()
    assert c1_json["documents_processed"] == 2
    assert c1_json["blocker_deliveries_processed"] >= 1
    assert c1_json["coordinator_processed"] >= 1
    assert c1_json["update_deliveries_processed"] >= 1
    assert c1_json["more_work_available"] is False

    assert client.get(f"/api/v1/documents/{inv_doc_id}", headers=auth_exp).json()["processing_status"] == "validation_failed"
    assert client.get(f"/api/v1/documents/{pl_doc_id}", headers=auth_exp).json()["processing_status"] == "validation_passed"

    blockers_resp = client.get("/api/v1/shipments/SHP001/blockers", headers=auth_exp)
    assert blockers_resp.status_code == 200
    mismatch_blockers = [
        b for b in blockers_resp.json()["blockers"] if b["source_id"] == inv_doc_id
    ]
    assert len(mismatch_blockers) == 1
    blk_id = mismatch_blockers[0]["blocker_id"]
    assert mismatch_blockers[0]["status"] == BlockerStatus.OPEN.value

    coord_state1 = client.get("/api/v1/shipments/SHP001/coordination", headers=auth_exp).json()
    assert coord_state1["coordination_phase"] == CoordinationPhase.ATTENTION_REQUIRED.value
    assert coord_state1["open_blocker_count"] >= 1
    assert coord_state1["document_issue_count"] == 1

    exp_ntfs = client.get("/api/v1/shipments/SHP001/notifications", headers=auth_exp).json()
    ff_ntfs = client.get("/api/v1/shipments/SHP001/notifications", headers=auth_ff).json()
    assert exp_ntfs["count"] >= 3
    assert ff_ntfs["count"] >= 3
    assert any(n["status"] == "sent" and n["channel"] == "in_app" for n in exp_ntfs["notifications"])
    assert any(n["status"] == "prepared" and n["channel"] == "email_mock" for n in exp_ntfs["notifications"])

    # 9. Correct mismatch via document review & complete preparation task & resolve blocker
    rev_resp = client.patch(
        f"/api/v1/documents/{inv_doc_id}/review",
        headers=auth_exp,
        json={
            "decisions": [
                {
                    "field_name": "gross_weight",
                    "action": "corrected",
                    "corrected_value": 5000.0,
                    "note": "Corrected weight to match actual 5,000 kg",
                }
            ],
            "overall_approval": "approved",
            "review_note": "Verified against weighing slip",
        },
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["document"]["processing_status"] == "validation_passed"

    assert (
        client.patch(
            f"/api/v1/planning/SHP001/tasks/{task_id}",
            headers=auth_exp,
            json={"status": "completed", "updated_by": "EXP001"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/blockers/{blk_id}/status",
            headers=auth_exp,
            json={"status": "RESOLVED", "note": "Invoice gross weight corrected to 5000 kg"},
        ).status_code
        == 200
    )

    # 10. Re-analyze blockers (does NOT reopen corrected doc) & run Coordinator cascade
    reanalyze = client.post("/api/v1/shipments/SHP001/blockers/analyze", headers=auth_exp)
    assert reanalyze.status_code == 200
    assert reanalyze.json()["reopened_blocker_ids"] == []
    assert client.get(f"/api/v1/blockers/{blk_id}", headers=auth_exp).json()["status"] == "RESOLVED"

    coord2 = client.post(
        "/api/v1/shipments/SHP001/coordinate",
        headers=auth_exp,
        json={"cascade": True},
    )
    assert coord2.status_code == 200
    coord_state2 = client.get("/api/v1/shipments/SHP001/coordination", headers=auth_exp).json()
    assert coord_state2["coordination_phase"] == CoordinationPhase.COORDINATION_ACTIVE.value
    assert coord_state2["open_blocker_count"] == 0
    assert coord_state2["document_issue_count"] == 0
    assert coord_state2["open_task_count"] == 0
    # Physical shipment planning status remains untouched; no invented clearance/booking
    assert loader.get_plan("SHP001").planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED

    # Verify all remaining frontend-facing JSON endpoints return clean 200 payloads
    assert client.get("/api/v1/shipments/SHP001/documents", headers=auth_exp).json()["count"] == 2
    assert client.get("/api/v1/planning/SHP001/tasks", headers=auth_exp).json()["count"] == 1
    assert client.get("/api/v1/planning/SHP001/collaborations", headers=auth_exp).json()["count"] == 1
    assert client.get("/api/v1/planning/SHP001/activities", headers=auth_exp).json()["count"] >= 5
    assert client.get("/api/v1/shipments/SHP001/updates", headers=auth_exp).json()["count"] >= 4
    if loader._engine is not None:
        loader._engine.dispose()


def test_sqlite_multiprocess_outbox_delivery_claims_and_crash_recovery(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "mp_coord.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id="SHP001",
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronics",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Sea LCL",
                package_count=100,
                total_weight_kg=5000.0,
            ),
        )
    )
    # Seed 1 pending outbox record & 4 pending Coordinator events
    obx_evt = WorkflowEventOutboxRecord(
        outbox_id="OBX-MP-1",
        shipment_id="SHP001",
        idempotency_key="mp:outbox:shared-1",
        event_request=AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="mp:outbox:shared-1",
            payload=AgentEventPayload(summary="Shared outbox task", data_source="system"),
        ),
    )
    loader.save_plan_with_outbox(loader.get_plan("SHP001"), outbox_record=obx_evt)

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)
    for idx in range(4):
        evt_svc.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.PARTNER_INVITED,
                source_agent=AgentName.PLATFORM_SERVICE,
                idempotency_key=f"mp:evt:{idx}",
                payload=AgentEventPayload(summary=f"Evt {idx}", data_source="system"),
            ),
            authenticated_source_agent=AgentName.PLATFORM_SERVICE,
        )
    if loader._engine is not None:
        loader._engine.dispose()

    # Spawn two real OS Python worker processes competing on the SAME SQLite DB concurrently!
    worker_script = """
import json, os, sys
os.environ["EMIT_WORKFLOW_EVENTS"] = "true"
from app.coordinator_agent import CoordinatorAgent
from app.data_loader import LogisticsDataLoader

db_url = sys.argv[1]
worker_name = sys.argv[2]
loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
try:
    agent = CoordinatorAgent(data_loader=loader)
    res = agent.run_coordination_cycle(
        shipment_id="SHP001",
        authorized_internal=True,
        acting_agent=None,
        recover_leases=False,
        cascade=True,
        worker_id=worker_name,
    )
    print(json.dumps({
        "worker": worker_name,
        "coord": res.coordinator_processed,
        "outbox_pub": res.outbox_published_on_retry,
    }))
finally:
    if loader._engine is not None:
        loader._engine.dispose()
"""

    def _spawn(worker_name: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", worker_script, db_url, worker_name],
            cwd=str(Path.cwd()),
            capture_output=True,
            text=True,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        p1, p2 = list(pool.map(_spawn, ["os-worker-1", "os-worker-2"]))

    assert p1.returncode == 0, p1.stderr
    assert p2.returncode == 0, p2.stderr

    # Verify across fresh reloaded SQLite loader: zero duplicate events, zero duplicate processed records, zero duplicate notifications
    verify = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    try:
        events = verify.list_events(shipment_id="SHP001")
        assert len(events) == 5  # 4 direct + 1 dispatched from shared outbox
        processed_recs = verify.list_processed_coordinator_events("SHP001")
        assert len(processed_recs) == 5
        coord_state = verify.get_coordination_state("SHP001")
        assert coord_state is not None
        assert coord_state.processed_event_count == 5
        assert len(verify.list_updates(shipment_id="SHP001")) == 4
        assert verify.get_outbox_record("OBX-MP-1").status == OutboxStatus.PUBLISHED

        # Simulate crash during delivery processing (claim delivery with short lease -> expire -> recover & retry)
        evt_crash = EventService(data_loader=verify).publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.TASK_UPDATED,
                source_agent=AgentName.PLATFORM_SERVICE,
                target_agent=AgentName.COORDINATOR_AGENT,
                idempotency_key="mp:crash-lease-1",
                payload=AgentEventPayload(summary="Crash mid delivery", data_source="system"),
            ),
            authenticated_source_agent=AgentName.PLATFORM_SERVICE,
        )
        crash_dlv = verify.list_deliveries_for_event(evt_crash.event_id)[0]
        t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        EventDeliveryService(data_loader=verify).claim_delivery(
            crash_dlv.delivery_id,
            acting_agent=AgentName.COORDINATOR_AGENT,
            worker_id="crashed-proc",
            lease_seconds=10,
            now=t0,
        )
    finally:
        if verify._engine is not None:
            verify._engine.dispose()

    # Restart after crash -> authorized Coordinator recovers expired lease & finishes processing cleanly
    verify2 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    try:
        coord2 = CoordinatorAgent(data_loader=verify2)
        rec_res = coord2.run_coordination_cycle(
            authorized_internal=True,
            acting_agent=AgentName.COORDINATOR_AGENT,
            recover_leases=True,
            cascade=True,
            now=t0 + timedelta(seconds=30),
        )
        assert rec_res.recovered_leases is not None
        assert rec_res.recovered_leases.recovered_count == 1
        assert verify2.get_delivery(crash_dlv.delivery_id).delivery_status == DeliveryStatus.PROCESSED
        assert len(verify2.list_processed_coordinator_events("SHP001")) == 6
    finally:
        if verify2._engine is not None:
            verify2._engine.dispose()
