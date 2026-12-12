"""Alembic migration environment reading DATABASE_URL securely from Pydantic Settings."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import AppSettings, create_postgres_engine, normalize_database_url, sanitize_db_error
from app.data_loader import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _get_effective_url() -> str:
    settings = AppSettings()
    if settings.DATABASE_URL:
        return normalize_database_url(settings.DATABASE_URL)
    ini_url = (config.get_main_option("sqlalchemy.url") or "").strip()
    if ini_url:
        return normalize_database_url(ini_url)
    raise RuntimeError("DATABASE_URL must be configured in environment or backend/.env to run migrations.")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _get_effective_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=False,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    url = _get_effective_url()
    if url.startswith("postgresql"):
        connectable = create_postgres_engine(url)
    else:
        connectable = create_engine(url, poolclass=pool.NullPool)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                include_schemas=False,
            )

            with context.begin_transaction():
                context.run_migrations()
    except Exception as exc:
        raise RuntimeError(f"Alembic migration failed: {sanitize_db_error(exc, url)}") from exc
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
