"""Check configured PostgreSQL connectivity and print version and table names only."""

from __future__ import annotations

from pathlib import Path
import sys

from sqlalchemy import inspect, text

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import (  # noqa: E402
    create_configured_engine,
    is_postgresql_url,
    load_database_settings,
    normalize_database_url,
    redact_database_secrets,
)


def main() -> int:
    settings = load_database_settings()
    if not settings.database_url:
        print("Error: DATABASE_URL is not configured in environment or .env.", file=sys.stderr)
        return 1

    raw_url = settings.database_url
    try:
        normalized_url = normalize_database_url(raw_url, default_sslmode="require")
        if not is_postgresql_url(normalized_url):
            print("Error: DATABASE_URL does not point to a PostgreSQL database.", file=sys.stderr)
            return 1

        engine = create_configured_engine(normalized_url, backend="postgresql")
        try:
            with engine.connect() as conn:
                version = conn.execute(text("select version()")).scalar_one()
                tables = sorted(inspect(conn).get_table_names(schema="public"))
            print(f"PostgreSQL version: {version}")
            print(f"Tables ({len(tables)}):")
            for name in tables:
                print(f"- {name}")
            return 0
        finally:
            engine.dispose()
    except Exception as exc:
        safe_err = redact_database_secrets(str(exc), raw_url)
        print(f"Database check failed: {safe_err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
