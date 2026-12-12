"""Verify PostgreSQL connectivity via Pydantic Settings, printing only version and table names."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect, text

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import AppSettings, create_postgres_engine, sanitize_db_error  # noqa: E402


def main() -> int:
    settings = AppSettings()
    if not settings.DATABASE_URL:
        print("Error: DATABASE_URL is not configured in environment or backend/.env.", file=sys.stderr)
        return 1

    engine = None
    try:
        engine = create_postgres_engine(settings.DATABASE_URL)
        with engine.connect() as conn:
            version_row = conn.execute(text("SELECT version()")).scalar_one()
        inspector = inspect(engine)
        tables = sorted(inspector.get_table_names())
        print(f"PostgreSQL Version: {version_row}")
        print(f"Tables ({len(tables)}):")
        for table_name in tables:
            print(f" - {table_name}")
        return 0
    except Exception as exc:
        print(f"Database check failed: {sanitize_db_error(exc, settings.DATABASE_URL)}", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
