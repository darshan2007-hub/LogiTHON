"""Safe clean-start reset script removing demo runtime records while preserving schema & genuine users."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_loader import LogisticsDataLoader
from app.ecosystem import EcosystemService
from app.ecosystem.ecosystem_service import EcosystemPersistedState

STATE_DICT_FILES = (
    "activities.json",
    "blockers.json",
    "coordination_states.json",
    "coordinator_processed_events.json",
    "events.json",
    "event_deliveries.json",
    "n8n_executions.json",
    "notifications.json",
    "plans.json",
    "updates.json",
    "workflow_outbox.json",
)


def clean_json_state() -> None:
    loader = LogisticsDataLoader(backend="json")
    state_dir = loader.state_dir
    state_dir.mkdir(parents=True, exist_ok=True)

    for fname in STATE_DICT_FILES:
        (state_dir / fname).write_text("{}\n", encoding="utf-8")

    eco_service = EcosystemService(data_loader=loader)
    if eco_service._state_path.exists():
        cleaned = eco_service.clear_demo_state()
    else:
        cleaned = EcosystemPersistedState()
        eco_service._save_state(cleaned)

    print(
        f"Cleaned JSON state in {state_dir}: "
        f"users={len(cleaned.users)}, providers={len(cleaned.providers)}, shipments={len(cleaned.shipments)}"
    )


def clean_database_demo_records() -> None:
    from sqlalchemy import text
    from app.config import AppSettings, sanitize_db_error

    settings = AppSettings()
    if settings.DATA_BACKEND not in {"sqlite", "postgresql"}:
        print(f"Skipping DB cleanup (DATA_BACKEND={settings.DATA_BACKEND}).")
        return

    try:
        loader = LogisticsDataLoader()
    except Exception as exc:
        print(f"Database cleanup skipped (connection unavailable): {sanitize_db_error(exc, settings.DATABASE_URL)}")
        return

    demo_shipment_ids = ("EXP-2026-0418", "EXP-2026-0419", "EXP-2026-0429", "SHP001")
    demo_partner_prefix = "PTR-%"
    shipment_tables = (
        "notifications",
        "event_deliveries",
        "agent_events",
        "blockers",
        "shipment_updates",
        "activities",
        "workflow_event_outbox",
        "coordinator_processed_events",
        "shipment_coordination_states",
        "document_validations",
        "document_reviews",
        "document_extractions",
        "documents",
        "document_requirements",
        "shipment_tasks",
        "collaborations",
        "logistics_plans",
    )
    assert loader._session_factory is not None
    with loader._session_factory() as session:
        removed_total = 0
        for tbl in shipment_tables:
            res = session.execute(
                text(f"DELETE FROM {tbl} WHERE shipment_id IN :sids").bindparams(sids=demo_shipment_ids)
            )
            removed_total += res.rowcount or 0
        res_p = session.execute(
            text("DELETE FROM partners WHERE partner_id LIKE :pat OR is_fictional_demo = :flag"),
            {"pat": demo_partner_prefix, "flag": True},
        )
        removed_total += res_p.rowcount or 0
        session.commit()
    print(f"Database safe demo cleanup complete (schema preserved; removed_rows={removed_total}).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean LogiConnect demo state safely.")
    parser.add_argument("--with-db", action="store_true", help="Also remove known demo rows from SQL database.")
    args = parser.parse_args()

    clean_json_state()
    if args.with_db:
        clean_database_demo_records()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
