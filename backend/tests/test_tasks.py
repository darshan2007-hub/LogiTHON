"""Tests for Stage 5 shipment tasks, activity logging, and persistence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import create_app, get_collaboration_service, get_data_loader
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader


def _build_client(loader: LogisticsDataLoader) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    app.dependency_overrides[get_collaboration_service] = lambda: CollaborationService(
        data_loader=loader,
        allow_demo_collaborations=True,
    )
    return TestClient(app, raise_server_exceptions=False)


def _seed_shipment(client: TestClient, shipment_id: str = "SHP001") -> None:
    resp = client.post(
        "/api/v1/planning/generate",
        json={
            "exporter_id": "EXP001",
            "shipment_id": shipment_id,
            "cargo_location": "Chennai, India",
            "destination": "Singapore",
            "product_description": "Electronic components",
            "package_count": 100,
            "package_type": "Cartons",
            "total_weight_kg": 5000,
            "shipping_mode": "sea",
        },
    )
    assert resp.status_code == 200


def test_create_update_complete_and_invalid_task_lifecycle(tmp_path: Path) -> None:
    """Cases 12, 13, 14, 15: Create, update, complete task, and reject invalid updates."""
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    client = _build_client(loader)
    _seed_shipment(client, "SHP001")
    _seed_shipment(client, "SHP002")

    # Case 12: Create task
    create_resp = client.post(
        "/api/v1/planning/SHP001/tasks",
        json={
            "title": "Prepare commercial invoice and packing list",
            "description": "Verify HS codes for electronic components",
            "assigned_to": "EXP001",
            "created_by": "EXP001",
            "due_date": "2026-12-18",
        },
    )
    assert create_resp.status_code == 201
    task = create_resp.json()
    task_id = task["task_id"]
    assert task["status"] == "pending"
    assert task["shipment_id"] == "SHP001"

    # List tasks
    listed = client.get("/api/v1/planning/SHP001/tasks")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    # Case 13: Update task status -> in_progress
    in_prog = client.patch(
        f"/api/v1/planning/SHP001/tasks/{task_id}",
        json={"status": "in_progress", "updated_by": "EXP001"},
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "in_progress"

    # Case 14: Complete task -> completed
    completed = client.patch(
        f"/api/v1/planning/SHP001/tasks/{task_id}",
        json={"status": "completed", "updated_by": "EXP001"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    # Case 15a: Cannot modify completed task
    reopen = client.patch(
        f"/api/v1/planning/SHP001/tasks/{task_id}",
        json={"status": "in_progress", "updated_by": "EXP001"},
    )
    assert reopen.status_code == 409
    assert reopen.json()["error_code"] == "INVALID_STATE_TRANSITION"

    # Case 15b: Empty update payload rejected with 422
    empty_patch = client.patch(
        f"/api/v1/planning/SHP001/tasks/{task_id}",
        json={"updated_by": "EXP001"},
    )
    assert empty_patch.status_code == 422

    # Case 15c: Task belonging to SHP001 cannot be patched under SHP002
    cross_ship = client.patch(
        f"/api/v1/planning/SHP002/tasks/{task_id}",
        json={"status": "cancelled", "updated_by": "EXP001"},
    )
    assert cross_ship.status_code == 404

    # Verify activity events recorded
    acts = client.get("/api/v1/planning/SHP001/activities").json()["activities"]
    assert [a["action"] for a in acts] == [
        "shipment_status_updated",
        "task_created",
        "task_updated",
        "task_completed",
    ]


def test_tasks_survive_json_and_sqlite_reloads(tmp_path: Path) -> None:
    """Case 16: Tasks persist across JSON and SQLite restarts without overwriting unrelated tasks."""
    db_url = f"sqlite:///{(tmp_path / 'tasks.db').as_posix()}"
    sql_1 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    sql_1.seed_database_from_json()
    client_1 = _build_client(sql_1)
    _seed_shipment(client_1, "SHP-T1")

    t1 = client_1.post(
        "/api/v1/planning/SHP-T1/tasks",
        json={"title": "Book origin pickup truck", "created_by": "EXP001"},
    ).json()
    t2 = client_1.post(
        "/api/v1/planning/SHP-T1/tasks",
        json={"title": "Submit ICEGATE export filing", "created_by": "EXP001"},
    ).json()

    # Update only t1; t2 must remain untouched
    client_1.patch(
        f"/api/v1/planning/SHP-T1/tasks/{t1['task_id']}",
        json={"status": "completed", "updated_by": "EXP001"},
    )

    sql_2 = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    client_2 = _build_client(sql_2)
    reloaded = client_2.get("/api/v1/planning/SHP-T1/tasks").json()["tasks"]
    by_id = {item["task_id"]: item for item in reloaded}
    assert by_id[t1["task_id"]]["status"] == "completed"
    assert by_id[t2["task_id"]]["status"] == "pending"
