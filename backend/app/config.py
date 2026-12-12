"""Application database configuration, URL normalization, secret redaction, and engine factory."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Literal, Optional, Sequence, Union
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_DATA_DIR = BACKEND_ROOT / "data"
DEFAULT_ENV_FILES: tuple[Path, Path] = (REPO_ROOT / ".env", BACKEND_ROOT / ".env")

_URI_PASSWORD_RE = re.compile(
    r"((?:postgresql(?:\+psycopg)?|postgres|sqlite(?:\+\w+)?)://[^:/@\s'\"]+:)"
    r"([^@\s'\"]+)"
    r"(@)",
    re.IGNORECASE,
)


def is_postgresql_url(raw_url: str) -> bool:
    """Return True if raw_url uses a postgres/postgresql SQLAlchemy or libpq scheme."""
    lowered = raw_url.strip().lower()
    return lowered.startswith(("postgresql://", "postgres://", "postgresql+"))


def normalize_database_url(raw_url: str, *, default_sslmode: Optional[str] = "require") -> str:
    """Normalize PostgreSQL URLs to postgresql+psycopg:// and ensure sslmode=require if unset."""
    url = raw_url.strip()
    if not url:
        raise ValueError("DATABASE_URL cannot be empty.")

    lowered = url.lower()
    if lowered.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif lowered.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]

    if is_postgresql_url(url) and default_sslmode:
        parsed = urlsplit(url)
        query_params = {k.lower(): v for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
        if "sslmode" not in query_params:
            sep = "&" if parsed.query else "?"
            url = f"{url}{sep}sslmode={default_sslmode}"

    return url


def redact_database_url(raw_url: Optional[str]) -> str:
    """Return raw_url with any embedded password masked as '***'."""
    if not raw_url:
        return ""
    return _URI_PASSWORD_RE.sub(r"\1***\3", raw_url)


def redact_database_secrets(message: str, raw_url: Optional[str] = None) -> str:
    """Scrub database passwords from logs or exception strings before emitting them."""
    scrubbed = _URI_PASSWORD_RE.sub(r"\1***\3", message)
    if raw_url:
        parsed = urlsplit(raw_url.strip())
        if parsed.password:
            for secret in {parsed.password, unquote(parsed.password)}:
                if secret and len(secret) >= 3:
                    scrubbed = scrubbed.replace(secret, "***")
    return scrubbed


class DatabaseSettings(BaseSettings):
    """Pydantic Settings configuration for backend persistence."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    data_backend: str = Field(default="json", validation_alias="DATA_BACKEND")
    database_url: Optional[str] = Field(default=None, validation_alias="DATABASE_URL")
    data_dir: str = Field(default=str(DEFAULT_DATA_DIR), validation_alias="DATA_DIR")
    state_dir: Optional[str] = Field(default=None, validation_alias="STATE_DIR")


def load_database_settings(
    *,
    _env_file: Optional[Union[str, Path, Sequence[Union[str, Path]]]] = None,
) -> DatabaseSettings:
    """Load DatabaseSettings from env vars and .env (skipping implicit .env during pytest runs)."""
    if _env_file is not None:
        return DatabaseSettings(_env_file=_env_file)
    if os.getenv("PYTEST_CURRENT_TEST"):
        # During unit tests, read process env (monkeypatch) only unless an explicit _env_file is given
        # so a developer's local .env credentials/backend cannot interfere with unit tests.
        return DatabaseSettings(_env_file=None)
    return DatabaseSettings()


def create_configured_engine(
    database_url: str,
    *,
    backend: Optional[Literal["sqlite", "postgresql"]] = None,
) -> Engine:
    """Create a configured SQLAlchemy Engine with URL rewrite, pooling, SSL, and redacted logging."""
    normalized_url = normalize_database_url(database_url, default_sslmode="require")
    resolved_backend = backend or ("postgresql" if is_postgresql_url(normalized_url) else "sqlite")

    if resolved_backend == "sqlite":
        engine = create_engine(
            normalized_url,
            pool_pre_ping=True,
            connect_args={"timeout": 30, "check_same_thread": False},
        )

        @sa_event.listens_for(engine, "connect")
        def _configure_sqlite(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    logger.debug(
        "Creating PostgreSQL SQLAlchemy engine for %s",
        redact_database_url(normalized_url),
    )
    query_params = {
        k.lower(): v for k, v in parse_qs(urlsplit(normalized_url).query, keep_blank_values=True).items()
    }
    pg_connect_args: dict[str, Any] = {}
    if "connect_timeout" not in query_params:
        pg_connect_args["connect_timeout"] = 10

    return create_engine(
        normalized_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
        connect_args=pg_connect_args,
    )
