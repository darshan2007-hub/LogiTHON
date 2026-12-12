"""Tests for database URL rewriting, SSL enforcement, pool configuration, and password redaction."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.config import (
    AppSettings,
    create_postgres_engine,
    normalize_database_url,
    redact_database_url,
    sanitize_db_error,
)
from app.data_loader import DataLoaderError, LogisticsDataLoader


def test_normalize_database_url_rewrites_schemes_and_adds_sslmode() -> None:
    pg_url = "postgresql://postgres:secretPass@db.example.supabase.co:5432/postgres"
    assert (
        normalize_database_url(pg_url)
        == "postgresql+psycopg://postgres:secretPass@db.example.supabase.co:5432/postgres?sslmode=require"
    )

    heroku_style = "postgres://postgres:secretPass@db.example.supabase.co:5432/postgres?pgbouncer=true"
    normalized_heroku = normalize_database_url(heroku_style)
    assert normalized_heroku.startswith("postgresql+psycopg://")
    assert "pgbouncer=true" in normalized_heroku
    assert "sslmode=require" in normalized_heroku


def test_normalize_database_url_preserves_explicit_sslmode() -> None:
    explicit = "postgresql+psycopg://postgres:secret@localhost:5432/app?sslmode=verify-full"
    normalized = normalize_database_url(explicit)
    assert normalized.count("sslmode=") == 1
    assert "sslmode=verify-full" in normalized


def test_password_redaction_in_urls_and_error_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret = "Sup3rS@cr3t/Pwd#99"
    raw_url = f"postgresql://postgres:{secret}@db.example.supabase.co:5432/postgres"

    redacted = redact_database_url(raw_url)
    assert secret not in redacted
    assert "***" in redacted
    assert "db.example.supabase.co" in redacted

    err = RuntimeError(f"could not connect using {raw_url} with password {secret}")
    sanitized = sanitize_db_error(err, raw_url)
    assert secret not in sanitized
    assert "***" in sanitized

    # Verify DataLoader raises sanitized error without leaking secret
    with caplog.at_level(logging.ERROR):
        with pytest.raises(DataLoaderError) as exc_info:
            LogisticsDataLoader(
                backend="postgresql",
                database_url="postgresql://postgres:MySecr3tPass!@127.0.0.1:1/nonexistent_db",
            )
    assert "MySecr3tPass!" not in str(exc_info.value)


def test_postgres_engine_pool_parameters() -> None:
    engine = create_postgres_engine("postgresql://postgres:pw@db.example.supabase.co:5432/postgres")
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
        assert engine.pool._pre_ping is True
        assert engine.pool._recycle == 300
        assert engine.pool.size() == 5
        assert engine.pool._max_overflow == 5
        assert "sslmode=require" in str(engine.url)
    finally:
        engine.dispose()


def test_pydantic_settings_reads_env_and_keeps_sqlite_json_working(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/testdb")
    monkeypatch.setenv("DATA_BACKEND", "json")
    settings = AppSettings(_env_file=None)
    assert settings.DATA_BACKEND == "json"
    assert settings.normalized_database_url == (
        "postgresql+psycopg://user:pass@localhost:5432/testdb?sslmode=require"
    )

    sqlite_file = tmp_path / "test_sqlite.db"
    loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{sqlite_file}")
    seeded = loader.seed_database_from_json()
    assert seeded["ports"] >= 9
    assert len(loader.load_ports()) >= 9

    json_loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "json_state")
    assert len(json_loader.load_ports()) >= 9
