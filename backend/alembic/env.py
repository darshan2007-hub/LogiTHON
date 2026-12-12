"""Alembic environment configuration using LogiTHON Pydantic Settings and hardened engine factory."""

from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import (  # noqa: E402
    create_configured_engine,
    load_database_settings,
    normalize_database_url,
    redact_database_secrets,
)
from app.data_loader import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    """Resolve database URL from Alembic config override (-x db_url=...) or Pydantic Settings."""
    x_args = context.get_x_argument(as_dictionary=True)
    override = x_args.get("db_url") or config.get_main_option("sqlalchemy.url")
    if override:
        return normalize_database_url(override, default_sslmode="require")

    settings = load_database_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured in environment or .env for Alembic migrations."
        )
    return normalize_database_url(settings.database_url, default_sslmode="require")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without opening a live DB socket."""
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using the pooled, SSL-enforced SQLAlchemy engine."""
    raw_url = _resolve_database_url()
    connectable = create_configured_engine(raw_url)
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    except Exception as exc:
        safe_msg = redact_database_secrets(str(exc), raw_url)
        raise RuntimeError(f"Alembic migration failed: {safe_msg}") from None
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
