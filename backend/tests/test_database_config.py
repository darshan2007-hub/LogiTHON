"""Tests for database config, URL rewrite, pooling/SSL defaults, secret redaction, and Alembic baseline."""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
import pytest
from sqlalchemy import inspect

from app.config import (
    create_configured_engine,
    load_database_settings,
    normalize_database_url,
    redact_database_secrets,
    redact_database_url,
)
from app.data_loader import DataLoaderError, LogisticsDataLoader


def test_normalize_database_url_rewrites_postgres_prefixes_and_adds_sslmode() -> None:
    pg_url = "postgresql://postgres.proj:MySecretPass!@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert normalize_database_url(pg_url) == (
        "postgresql+psycopg://postgres.proj:MySecretPass!@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require"
    )

    legacy_url = "postgres://user:Secr3tPwd@db.example.com:5432/mydb?connect_timeout=10"
    assert normalize_database_url(legacy_url) == (
        "postgresql+psycopg://user:Secr3tPwd@db.example.com:5432/mydb?connect_timeout=10&sslmode=require"
    )

    explicit_ssl = "postgresql://user:Secr3tPwd@db.example.com:5432/mydb?sslmode=verify-full"
    assert normalize_database_url(explicit_ssl) == (
        "postgresql+psycopg://user:Secr3tPwd@db.example.com:5432/mydb?sslmode=verify-full"
    )

    sqlite_url = "sqlite:///tmp/test_logithon.db"
    assert normalize_database_url(sqlite_url) == sqlite_url


def test_pydantic_settings_reads_env_and_dotenv_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "DATA_BACKEND=postgresql\n"
        "DATABASE_URL=postgres://user:TestSecret99@localhost:5432/appdb\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DATA_BACKEND", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    settings = load_database_settings(_env_file=env_file)
    assert settings.data_backend == "postgresql"
    assert settings.database_url == "postgres://user:TestSecret99@localhost:5432/appdb"
    assert (
        normalize_database_url(settings.database_url)
        == "postgresql+psycopg://user:TestSecret99@localhost:5432/appdb?sslmode=require"
    )


def test_postgresql_engine_pooling_and_password_redaction_in_logs_and_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "UltraSecretPass123"
    raw_url = f"postgresql://postgres.ref:{secret}@pooler.example.com:5432/postgres"

    with caplog.at_level(logging.DEBUG, logger="app.config"):
        engine = create_configured_engine(raw_url, backend="postgresql")
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.query.get("sslmode") == "require"
        assert engine.pool.size() == 5
        assert engine.pool._max_overflow == 5
        assert engine.pool._recycle == 300
        assert engine.pool._pre_ping is True

        for record in caplog.records:
            assert secret not in record.getMessage()
        assert secret not in str(engine.url)
        assert "***" in redact_database_url(raw_url)
        assert secret not in redact_database_url(raw_url)

        scrubbed = redact_database_secrets(
            f"connection failed for {raw_url} with password {secret}", raw_url
        )
        assert secret not in scrubbed
        assert "***" in scrubbed
    finally:
        engine.dispose()


def test_dataloader_redacts_password_on_engine_init_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "HiddenDbPass789"
    bad_url = f"postgresql://user:{secret}@localhost:5432/postgres"

    def _boom_engine(*_args, **_kwargs):
        from sqlalchemy.exc import OperationalError

        raise OperationalError(
            "SELECT 1",
            {},
            Exception(f"could not connect using {bad_url} (pwd={secret})"),
        )

    monkeypatch.setattr("app.data_loader.create_configured_engine", _boom_engine)
    monkeypatch.setenv("DATA_BACKEND", "postgresql")
    monkeypatch.setenv("DATABASE_URL", bad_url)

    with pytest.raises(DataLoaderError) as exc_info:
        LogisticsDataLoader()
    msg = str(exc_info.value)
    assert secret not in msg
    assert "***" in msg


def test_json_and_sqlite_backends_and_alembic_baseline_upgrade(tmp_path: Path) -> None:
    json_loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    assert len(json_loader.load_ports()) > 0

    sql_path = tmp_path / "sqlite_direct.db"
    sqlite_loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{sql_path.as_posix()}")
    assert sqlite_loader.backend == "sqlite"
    assert sqlite_loader._engine is not None
    table_names = set(inspect(sqlite_loader._engine).get_table_names())
    assert {"ports", "routes", "partners", "logistics_plans", "workflow_event_outbox"}.issubset(table_names)
    sqlite_loader._engine.dispose()

    backend_root = Path(__file__).resolve().parent.parent
    alembic_db = tmp_path / "alembic_baseline.db"
    alembic_url = f"sqlite:///{alembic_db.as_posix()}"
    cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", alembic_url)
    command.upgrade(cfg, "head")

    engine = create_configured_engine(alembic_url, backend="sqlite")
    try:
        migrated_tables = set(inspect(engine).get_table_names())
        assert "alembic_version" in migrated_tables
        assert len(migrated_tables - {"alembic_version"}) == 20
        assert {
            "activities",
            "agent_events",
            "blockers",
            "collaborations",
            "coordinator_processed_events",
            "document_extractions",
            "document_requirements",
            "document_reviews",
            "document_validations",
            "documents",
            "event_deliveries",
            "logistics_plans",
            "notifications",
            "partners",
            "ports",
            "routes",
            "shipment_coordination_states",
            "shipment_tasks",
            "shipment_updates",
            "workflow_event_outbox",
        }.issubset(migrated_tables)
    finally:
        engine.dispose()
