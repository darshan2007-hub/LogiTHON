"""Structured data loading and persistence layer for the Logistics Planning Agent.

Supports JSON demo files (with Pandas DataFrame views) as well as SQLite and
PostgreSQL backends via SQLAlchemy 2.0 for production deployment.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple, Type, TypeVar

import pandas as pd
from pydantic import BaseModel, ValidationError
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    delete as sa_delete,
    event as sa_event,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import AppSettings, create_postgres_engine, sanitize_db_error
from app.schemas import (
    ActivityLogRecord,
    AgentEvent,
    AgentEventType,
    AgentName,
    BlockerCategory,
    BlockerRecord,
    BlockerSeverity,
    BlockerStatus,
    BlockerStatusHistoryEntry,
    CollaborationRecord,
    CollaborationStatus,
    CoordinationPhase,
    CoordinatorProcessedEventRecord,
    DeliveryStatus,
    DocumentExtractionResult,
    DocumentMetadata,
    DocumentReviewHistoryRecord,
    DocumentStatus,
    DocumentStorageLink,
    DocumentValidationResult,
    EventDelivery,
    EventDeliveryStatus,
    LogisticsPlanResponse,
    NotificationRecord,
    OutboxStatus,
    PartnerRecord,
    PortRecord,
    RouteRecord,
    ShipmentCoordinationState,
    ShipmentDocumentRequirementsRecord,
    ShipmentTaskRecord,
    ShipmentUpdate,
    UpdateCategory,
    WorkflowEventOutboxRecord,
)

TModel = TypeVar("TModel", bound=BaseModel)


class DataLoaderError(Exception):
    """Raised when structured logistics data cannot be loaded or validated."""


class RecordNotFoundError(DataLoaderError):
    """Raised when a requested port, partner, plan, or collaboration does not exist."""


class IdempotencyConflictError(DataLoaderError):
    """Raised when an idempotency key collides with conflicting event contents."""


class ConcurrentUpdateError(DataLoaderError):
    """Raised when an optimistic-concurrency conditional update loses a race."""


class DeliveryAuthorizationError(PermissionError):
    """Raised when an agent attempts to access or modify another agent's delivery."""


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for SQLite and PostgreSQL persistence."""


class PortORM(Base):
    __tablename__ = "ports"

    port_id = Column(String(64), primary_key=True)
    port_code = Column(String(16), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    city = Column(String(128), nullable=False, index=True)
    state_or_region = Column(String(128), nullable=False)
    country = Column(String(128), nullable=False, index=True)
    port_type = Column(String(32), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    supported_cargo_types = Column(JSON, nullable=False, default=list)
    services = Column(JSON, nullable=False, default=list)
    connectivity_tier = Column(String(32), nullable=False)
    verified = Column(Boolean, nullable=False, default=False)
    data_source = Column(String(32), nullable=False, default="demo")
    source_note = Column(Text, nullable=True)


class RouteORM(Base):
    __tablename__ = "routes"

    route_id = Column(String(64), primary_key=True)
    origin_port_id = Column(String(64), ForeignKey("ports.port_id"), nullable=False, index=True)
    destination_port_id = Column(String(64), ForeignKey("ports.port_id"), nullable=False, index=True)
    origin_port_code = Column(String(16), nullable=False)
    destination_port_code = Column(String(16), nullable=False)
    mode = Column(String(16), nullable=False, index=True)
    route_type = Column(String(32), nullable=False)
    transshipment_port_ids = Column(JSON, nullable=False, default=list)
    transshipment_ports = Column(JSON, nullable=False, default=list)
    transshipment_count = Column(Integer, nullable=True)
    estimated_transit_days_min = Column(Integer, nullable=True)
    estimated_transit_days_max = Column(Integer, nullable=True)
    service_frequency = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)
    verified = Column(Boolean, nullable=False, default=False)
    data_source = Column(String(32), nullable=False, default="demo")


class PartnerORM(Base):
    __tablename__ = "partners"

    partner_id = Column(String(64), primary_key=True)
    organization_name = Column(String(255), nullable=False)
    service_type = Column(String(64), nullable=False, index=True)
    service_areas = Column(JSON, nullable=False, default=list)
    supported_port_ids = Column(JSON, nullable=False, default=list)
    supported_port_codes = Column(JSON, nullable=False, default=list)
    supported_cargo_types = Column(JSON, nullable=False, default=list)
    certifications = Column(JSON, nullable=False, default=list)
    verification_status = Column(String(32), nullable=False)
    contact_info = Column(JSON, nullable=False)
    availability_status = Column(String(32), nullable=False)
    is_fictional_demo = Column(Boolean, nullable=False, default=False)
    data_source = Column(String(32), nullable=False, default="demo")
    notes = Column(Text, nullable=True)


class LogisticsPlanORM(Base):
    __tablename__ = "logistics_plans"

    shipment_id = Column(String(64), primary_key=True)
    exporter_id = Column(String(64), nullable=False, index=True)
    planning_status = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=False)
    generated_at = Column(DateTime(timezone=True), nullable=False)


class CollaborationORM(Base):
    __tablename__ = "collaborations"

    collaboration_id = Column(String(64), primary_key=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    exporter_id = Column(String(64), nullable=False, index=True)
    partner_id = Column(String(64), ForeignKey("partners.partner_id"), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class ActivityLogORM(Base):
    __tablename__ = "activities"

    activity_id = Column(String(64), primary_key=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    actor_id = Column(String(64), nullable=False, index=True)
    action = Column(String(64), nullable=False, index=True)
    related_record_id = Column(String(64), nullable=True, index=True)
    payload = Column(JSON, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)


class ShipmentTaskORM(Base):
    __tablename__ = "shipment_tasks"
    __table_args__ = (
        UniqueConstraint("shipment_id", "idempotency_key", name="uq_task_shipment_idempotency"),
    )

    task_id = Column(String(64), primary_key=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    assigned_to = Column(String(64), nullable=True, index=True)
    idempotency_key = Column(String(128), nullable=True, index=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class AgentEventORM(Base):
    __tablename__ = "agent_events"

    event_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    source_agent = Column(String(64), nullable=False, index=True)
    target_agent = Column(String(64), nullable=True, index=True)
    correlation_id = Column(String(128), nullable=False, index=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    delivery_status = Column(String(32), nullable=False, index=True)
    schema_version = Column(String(16), nullable=False)
    payload = Column(JSON, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class EventDeliveryORM(Base):
    __tablename__ = "event_deliveries"

    delivery_id = Column(String(64), primary_key=True, index=True)
    event_id = Column(String(64), ForeignKey("agent_events.event_id"), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    recipient_agent = Column(String(64), nullable=False, index=True)
    consumer_idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    delivery_status = Column(String(32), nullable=False, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)
    version = Column(Integer, nullable=False, default=1)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class DocumentMetadataORM(Base):
    __tablename__ = "documents"

    document_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    storage_key = Column(String(255), nullable=False)
    document_type = Column(String(64), nullable=False, index=True)
    processing_status = Column(String(32), nullable=False, index=True)
    checksum_sha256 = Column(String(64), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class DocumentExtractionORM(Base):
    __tablename__ = "document_extractions"

    document_id = Column(String(64), ForeignKey("documents.document_id"), primary_key=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    extracted_at = Column(DateTime(timezone=True), nullable=False)


class DocumentValidationORM(Base):
    __tablename__ = "document_validations"

    document_id = Column(String(64), ForeignKey("documents.document_id"), primary_key=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    passed = Column(Boolean, nullable=False, default=False)
    payload = Column(JSON, nullable=False)
    validated_at = Column(DateTime(timezone=True), nullable=False)


class DocumentRequirementsORM(Base):
    __tablename__ = "document_requirements"

    shipment_id = Column(String(64), primary_key=True)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class DocumentReviewORM(Base):
    __tablename__ = "document_reviews"

    review_id = Column(String(64), primary_key=True)
    document_id = Column(String(64), ForeignKey("documents.document_id"), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, index=True)


class BlockerORM(Base):
    __tablename__ = "blockers"
    __table_args__ = (
        UniqueConstraint("shipment_id", "fingerprint", name="uq_blocker_shipment_fingerprint"),
    )

    blocker_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    fingerprint = Column(String(255), nullable=False, index=True)
    category = Column(String(64), nullable=False, index=True)
    severity = Column(String(32), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    source_type = Column(String(64), nullable=False)
    source_id = Column(String(128), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    payload = Column(JSON, nullable=False)
    detected_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class ShipmentUpdateORM(Base):
    __tablename__ = "shipment_updates"

    update_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    event_id = Column(String(64), nullable=False, index=True)
    update_category = Column(String(32), nullable=False, index=True)
    severity = Column(String(32), nullable=False, index=True)
    idempotency_key = Column(String(160), unique=True, nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)


class NotificationORM(Base):
    __tablename__ = "notifications"

    notification_id = Column(String(64), primary_key=True, index=True)
    update_id = Column(String(64), ForeignKey("shipment_updates.update_id"), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    event_id = Column(String(64), nullable=False, index=True)
    recipient_user_id = Column(String(128), nullable=True, index=True)
    recipient_role = Column(String(64), nullable=False, index=True)
    channel = Column(String(32), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    is_read = Column(Boolean, nullable=False, default=False, index=True)
    idempotency_key = Column(String(192), unique=True, nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class ShipmentCoordinationORM(Base):
    __tablename__ = "shipment_coordination_states"

    shipment_id = Column(String(64), primary_key=True, index=True)
    coordination_phase = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class CoordinatorProcessedEventORM(Base):
    __tablename__ = "coordinator_processed_events"
    __table_args__ = (
        UniqueConstraint(
            "shipment_id",
            "consumer_idempotency_key",
            name="uq_coord_shipment_consumer_key",
        ),
    )

    record_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    event_id = Column(String(64), nullable=False, index=True)
    consumer_idempotency_key = Column(String(128), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)


class WorkflowOutboxORM(Base):
    __tablename__ = "workflow_event_outbox"

    outbox_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemUserORM(Base):
    __tablename__ = "ecosystem_users"

    user_id = Column(String(64), primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    role = Column(String(64), nullable=False, index=True)
    organization_name = Column(String(255), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemProviderORM(Base):
    __tablename__ = "ecosystem_providers"

    provider_id = Column(String(64), primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(64), nullable=False, index=True)
    category = Column(String(64), nullable=False, index=True)
    verification_status = Column(String(32), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemShipmentORM(Base):
    __tablename__ = "ecosystem_shipments"

    shipment_id = Column(String(64), primary_key=True, index=True)
    exporter_user_id = Column(String(64), nullable=False, index=True)
    transport_mode = Column(String(32), nullable=False, index=True)
    current_milestone = Column(String(64), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemDocumentORM(Base):
    __tablename__ = "ecosystem_documents"

    doc_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    doc_type = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    uploaded_by_user_id = Column(String(64), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemTaskORM(Base):
    __tablename__ = "ecosystem_tasks"

    task_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    assigned_role = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemActivityORM(Base):
    __tablename__ = "ecosystem_activity"

    activity_id = Column(String(64), primary_key=True, index=True)
    shipment_id = Column(String(64), nullable=False, index=True)
    actor_user_id = Column(String(64), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)


class EcosystemRecordORM(Base):
    __tablename__ = "ecosystem_records"
    __table_args__ = (
        UniqueConstraint("entity_type", "record_id", name="uq_ecosystem_entity_record"),
    )

    row_id = Column(String(128), primary_key=True)
    entity_type = Column(String(64), nullable=False, index=True)
    record_id = Column(String(64), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=True, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class DirectConversationORM(Base):
    __tablename__ = "direct_conversations"

    conversation_id = Column(String(64), primary_key=True, index=True)
    pair_key = Column(String(140), unique=True, nullable=False, index=True)
    participant_a_id = Column(String(64), nullable=False, index=True)
    participant_b_id = Column(String(64), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, index=True)


class DirectMessageORM(Base):
    __tablename__ = "direct_messages"

    message_id = Column(String(64), primary_key=True, index=True)
    conversation_id = Column(
        String(64),
        ForeignKey("direct_conversations.conversation_id"),
        nullable=False,
        index=True,
    )
    sender_user_id = Column(String(64), nullable=False, index=True)
    recipient_user_id = Column(String(64), nullable=False, index=True)
    shipment_id = Column(String(64), nullable=True, index=True)
    body = Column(Text, nullable=False)
    is_read = Column(Boolean, nullable=False, default=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)


class LogisticsDataLoader:
    """Unified repository for ports, routes, partners, plans, collaborations, activities, tasks, and events.

    Note on concurrency:
    - SQLite / PostgreSQL use transactions, unique constraints, and optimistic version-checked
      conditional updates.
    - JSON persistence uses an in-process threading.RLock and unique temporary-file replacement
      for single-process demo use only; it is not safe across multiple OS worker processes.
    """

    def __init__(
        self,
        backend: Optional[Literal["json", "sqlite", "postgresql"]] = None,
        data_dir: Optional[Path | str] = None,
        database_url: Optional[str] = None,
        state_dir: Optional[Path | str] = None,
    ) -> None:
        settings = AppSettings()
        resolved_backend = (backend or os.getenv("DATA_BACKEND") or settings.DATA_BACKEND or "json").strip().lower()
        if resolved_backend not in {"json", "sqlite", "postgresql"}:
            raise DataLoaderError(
                f"Unsupported DATA_BACKEND '{resolved_backend}'. Expected 'json', 'sqlite', or 'postgresql'."
            )
        self.backend: Literal["json", "sqlite", "postgresql"] = resolved_backend  # type: ignore[assignment]
        self.data_dir = Path(data_dir or os.getenv("DATA_DIR") or settings.DATA_DIR or str(DEFAULT_DATA_DIR))
        if database_url is not None:
            self.database_url = database_url
        elif "DATABASE_URL" in os.environ:
            self.database_url = os.getenv("DATABASE_URL") or None
        else:
            self.database_url = settings.DATABASE_URL
        resolved_state_dir = state_dir or os.getenv("STATE_DIR") or settings.STATE_DIR
        self.state_dir = Path(resolved_state_dir) if resolved_state_dir else (self.data_dir / "state")

        self._json_lock = threading.RLock()
        self._ports_cache: Optional[List[PortRecord]] = None
        self._routes_cache: Optional[List[RouteRecord]] = None
        self._partners_cache: Optional[List[PartnerRecord]] = None

        self._plans_store: Dict[str, LogisticsPlanResponse] = {}
        self._collaborations_store: Dict[str, CollaborationRecord] = {}
        self._activities_store: Dict[str, ActivityLogRecord] = {}
        self._tasks_store: Dict[str, ShipmentTaskRecord] = {}
        self._events_store: Dict[str, AgentEvent] = {}
        self._deliveries_store: Dict[str, EventDelivery] = {}
        self._documents_store: Dict[str, DocumentMetadata] = {}
        self._document_storage_links_store: Dict[str, DocumentStorageLink] = {}
        self._document_extractions_store: Dict[str, DocumentExtractionResult] = {}
        self._document_validations_store: Dict[str, DocumentValidationResult] = {}
        self._document_requirements_store: Dict[str, ShipmentDocumentRequirementsRecord] = {}
        self._document_reviews_store: Dict[str, DocumentReviewHistoryRecord] = {}
        self._blockers_store: Dict[str, BlockerRecord] = {}
        self._updates_store: Dict[str, ShipmentUpdate] = {}
        self._notifications_store: Dict[str, NotificationRecord] = {}
        self._coordination_states_store: Dict[str, ShipmentCoordinationState] = {}
        self._coordinator_processed_store: Dict[str, CoordinatorProcessedEventRecord] = {}
        self._outbox_store: Dict[str, WorkflowEventOutboxRecord] = {}

        self._engine: Optional[Engine] = None
        self._session_factory: Optional[sessionmaker[Session]] = None

        if self.backend == "json":
            self._load_json_state()
        else:
            if not self.database_url:
                raise DataLoaderError(
                    f"DATABASE_URL is required when DATA_BACKEND='{self.backend}'."
                )
            try:
                if self.backend == "sqlite":
                    self._engine = create_engine(
                        self.database_url,
                        pool_pre_ping=True,
                        connect_args={"timeout": 30, "check_same_thread": False},
                    )

                    @sa_event.listens_for(self._engine, "connect")
                    def _configure_sqlite(dbapi_conn, _connection_record) -> None:
                        cursor = dbapi_conn.cursor()
                        cursor.execute("PRAGMA journal_mode=WAL")
                        cursor.execute("PRAGMA foreign_keys=ON")
                        cursor.close()
                else:
                    self._engine = create_postgres_engine(self.database_url)

                self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
                Base.metadata.create_all(self._engine)
            except Exception as exc:
                safe_detail = sanitize_db_error(exc, self.database_url)
                raise DataLoaderError(f"Failed to initialize database engine: {safe_detail}") from exc

    def _state_file(self, name: str) -> Path:
        return self.state_dir / f"{name}.json"

    def _read_state_map(self, name: str, model_cls: Type[TModel]) -> Dict[str, TModel]:
        with self._json_lock:
            path = self._state_file(name)
            if not path.exists():
                return {}
            try:
                with path.open("r", encoding="utf-8") as handle:
                    raw = json.load(handle)
            except json.JSONDecodeError as exc:
                raise DataLoaderError(f"Malformed state JSON in {path}: {exc}") from exc
            if not isinstance(raw, dict):
                raise DataLoaderError(f"Expected JSON object map in {path}")
            loaded: Dict[str, TModel] = {}
            for key, value in raw.items():
                try:
                    loaded[key] = model_cls(**value)
                except ValidationError as exc:
                    raise DataLoaderError(f"Invalid stored record '{key}' in {path}: {exc}") from exc
            return loaded

    def _write_state_map(self, name: str, store: Dict[str, BaseModel]) -> None:
        with self._json_lock:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            path = self._state_file(name)
            serialized = {k: v.model_dump(mode="json") for k, v in store.items()}
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.state_dir),
                prefix=f"{name}.",
                suffix=".tmp",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(serialized, handle, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, path)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

    def _write_text_atomic(self, path: Path, text_body: str, *, prefix: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.state_dir),
            prefix=prefix,
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text_body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def _write_bytes_atomic(self, path: Path, raw_bytes: bytes, *, prefix: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.state_dir),
            prefix=prefix,
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def _journal_file(self) -> Path:
        return self.state_dir / "_tx_journal.json"

    def _recover_json_journal_locked(self, *, reload_stores: bool = False) -> int:
        """Idempotently replay and finalize any interrupted multi-store JSON journal."""
        if self.backend != "json":
            return 0
        journal_path = self._journal_file()
        if not journal_path.exists():
            return 0
        try:
            raw = json.loads(journal_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DataLoaderError(
                f"Corrupted JSON transaction journal in {journal_path}: {exc}"
            ) from exc

        if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
            raise DataLoaderError(f"Malformed JSON transaction journal structure in {journal_path}.")

        entries = raw["entries"]
        validated_entries: List[Tuple[str, str]] = []
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise DataLoaderError(f"Malformed journal entry #{idx} in {journal_path}.")
            name = entry.get("name")
            text_body = entry.get("text")
            expected_sha = entry.get("sha256")
            if (
                not isinstance(name, str)
                or not name
                or "/" in name
                or "\\" in name
                or ".." in name
                or not isinstance(text_body, str)
                or not isinstance(expected_sha, str)
            ):
                raise DataLoaderError(f"Invalid journal metadata at entry #{idx} in {journal_path}.")
            actual_sha = hashlib.sha256(text_body.encode("utf-8")).hexdigest()
            if actual_sha != expected_sha:
                raise DataLoaderError(
                    f"Checksum mismatch during journal recovery for store '{name}'."
                )
            validated_entries.append((name, text_body))

        for name, text_body in validated_entries:
            self._write_text_atomic(self._state_file(name), text_body, prefix=f"{name}.rec.")

        if journal_path.exists():
            journal_path.unlink()

        if reload_stores and validated_entries:
            self._reload_json_stores_locked()

        return len(validated_entries)

    def recover_json_journal(self) -> int:
        """Recover any interrupted coordinated JSON transaction idempotently."""
        if self.backend != "json":
            return 0
        with self._json_lock:
            return self._recover_json_journal_locked(reload_stores=True)

    def _write_state_maps_atomic(
        self,
        store_updates: Sequence[Tuple[str, Dict[str, Any], Dict[str, Any]]],
    ) -> None:
        """Crash-recoverable coordinated multi-store JSON persistence using a durable WAL journal."""
        if not store_updates:
            return
        with self._json_lock:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            prepared: List[Tuple[str, Dict[str, Any], Dict[str, Any], str, str, Optional[bytes]]] = []
            journal_entries: List[Dict[str, str]] = []

            for name, store_ref, next_map in store_updates:
                path = self._state_file(name)
                prev_bytes = path.read_bytes() if path.exists() else None
                serialized_text = json.dumps(
                    {k: v.model_dump(mode="json") for k, v in next_map.items()},
                    indent=2,
                )
                sha_hex = hashlib.sha256(serialized_text.encode("utf-8")).hexdigest()
                prepared.append(
                    (name, store_ref, dict(store_ref), serialized_text, sha_hex, prev_bytes)
                )
                journal_entries.append(
                    {"name": name, "sha256": sha_hex, "text": serialized_text}
                )

            # Stage 1: Persist durable intent-to-commit WAL journal atomically before mutating targets
            journal_payload = json.dumps(
                {
                    "tx_id": f"TX-{uuid.uuid4().hex[:12].upper()}",
                    "state": "prepared",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "entries": journal_entries,
                },
                indent=2,
            )
            journal_path = self._journal_file()
            self._write_text_atomic(journal_path, journal_payload, prefix="_tx_journal.")

            # Stage 2: Apply each target store replacement atomically; rollback on ordinary Exception,
            # or leave journal intact for startup redo recovery on abrupt process termination.
            written_names: List[Tuple[str, Optional[bytes], Dict[str, Any], Dict[str, Any]]] = []
            try:
                for name, store_ref, prev_mem, text_body, _sha_hex, prev_bytes in prepared:
                    path = self._state_file(name)
                    self._write_text_atomic(path, text_body, prefix=f"{name}.")
                    written_names.append((name, prev_bytes, store_ref, prev_mem))

                for _name, store_ref, next_map in store_updates:
                    store_ref.clear()
                    store_ref.update(next_map)

                if journal_path.exists():
                    journal_path.unlink()
            except Exception:
                for name, prev_bytes, store_ref, prev_mem in reversed(written_names):
                    store_ref.clear()
                    store_ref.update(prev_mem)
                    path = self._state_file(name)
                    if prev_bytes is None:
                        if path.exists():
                            path.unlink()
                    else:
                        try:
                            self._write_bytes_atomic(path, prev_bytes, prefix=f"{name}.rb.")
                        except Exception:
                            pass
                if journal_path.exists():
                    try:
                        journal_path.unlink()
                    except Exception:
                        pass
                raise

    def _reload_json_stores_locked(self) -> None:
        self._plans_store = self._read_state_map("plans", LogisticsPlanResponse)
        self._collaborations_store = self._read_state_map("collaborations", CollaborationRecord)
        self._activities_store = self._read_state_map("activities", ActivityLogRecord)
        self._tasks_store = self._read_state_map("tasks", ShipmentTaskRecord)
        self._events_store = self._read_state_map("events", AgentEvent)
        self._deliveries_store = self._read_state_map("event_deliveries", EventDelivery)
        self._documents_store = self._read_state_map("documents", DocumentMetadata)
        self._document_storage_links_store = self._read_state_map(
            "document_storage_links", DocumentStorageLink
        )
        self._document_extractions_store = self._read_state_map(
            "document_extractions", DocumentExtractionResult
        )
        self._document_validations_store = self._read_state_map(
            "document_validations", DocumentValidationResult
        )
        self._document_requirements_store = self._read_state_map(
            "document_requirements", ShipmentDocumentRequirementsRecord
        )
        self._document_reviews_store = self._read_state_map(
            "document_reviews", DocumentReviewHistoryRecord
        )
        self._blockers_store = self._read_state_map("blockers", BlockerRecord)
        self._updates_store = self._read_state_map("updates", ShipmentUpdate)
        self._notifications_store = self._read_state_map("notifications", NotificationRecord)
        self._coordination_states_store = self._read_state_map(
            "coordination_states", ShipmentCoordinationState
        )
        self._coordinator_processed_store = self._read_state_map(
            "coordinator_processed_events", CoordinatorProcessedEventRecord
        )
        self._outbox_store = self._read_state_map(
            "workflow_outbox", WorkflowEventOutboxRecord
        )

    def _load_json_state(self) -> None:
        with self._json_lock:
            self._recover_json_journal_locked(reload_stores=False)
            self._reload_json_stores_locked()

    def clear_cache(self) -> None:
        """Clear in-memory master-data caches so fresh records are loaded on next access."""
        self._ports_cache = None
        self._routes_cache = None
        self._partners_cache = None

    def _read_json_records(self, filename: str, model_cls: Type[TModel]) -> List[TModel]:
        file_path = self.data_dir / filename
        if not file_path.exists():
            raise DataLoaderError(f"Dataset file not found: {file_path}")
        try:
            with file_path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except json.JSONDecodeError as exc:
            raise DataLoaderError(f"Malformed JSON in {file_path}: {exc}") from exc

        records = raw.get("records") if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            raise DataLoaderError(f"Expected a list of records in {file_path}")

        validated: List[TModel] = []
        for idx, item in enumerate(records):
            try:
                validated.append(model_cls(**item))
            except ValidationError as exc:
                raise DataLoaderError(
                    f"Validation error in {file_path} record #{idx}: {exc}"
                ) from exc
        return validated

    def _orm_to_model(self, rows: Sequence[Any], model_cls: Type[TModel]) -> List[TModel]:
        result: List[TModel] = []
        for row in rows:
            data = {
                col.name: getattr(row, col.name)
                for col in row.__table__.columns
            }
            result.append(model_cls(**data))
        return result

    def seed_database_from_json(self, overwrite: bool = False) -> Dict[str, int]:
        """Seed SQLite or PostgreSQL tables from JSON demo datasets."""
        if self._session_factory is None:
            raise DataLoaderError("seed_database_from_json requires a 'sqlite' or 'postgresql' backend.")

        ports = self._read_json_records("ports.json", PortRecord)
        routes = self._read_json_records("routes.json", RouteRecord)
        partners = self._read_json_records("partners.json", PartnerRecord)

        try:
            with self._session_factory() as session:
                if overwrite:
                    session.query(ActivityLogORM).delete()
                    session.query(ShipmentTaskORM).delete()
                    session.query(CollaborationORM).delete()
                    session.query(RouteORM).delete()
                    session.query(PartnerORM).delete()
                    session.query(PortORM).delete()
                    session.commit()

                inserted = {"ports": 0, "routes": 0, "partners": 0}
                for port in ports:
                    if session.get(PortORM, port.port_id) is None:
                        session.add(PortORM(**port.model_dump(mode="json")))
                        inserted["ports"] += 1
                session.flush()

                for route in routes:
                    if session.get(RouteORM, route.route_id) is None:
                        session.add(RouteORM(**route.model_dump(mode="json")))
                        inserted["routes"] += 1

                for partner in partners:
                    if session.get(PartnerORM, partner.partner_id) is None:
                        session.add(PartnerORM(**partner.model_dump(mode="json")))
                        inserted["partners"] += 1

                session.commit()
                self.clear_cache()
                return inserted
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Database seeding failed: {exc}") from exc

    def load_ports(self, force_reload: bool = False) -> List[PortRecord]:
        """Return all validated port records."""
        if self._ports_cache is not None and not force_reload:
            return list(self._ports_cache)

        if self.backend == "json":
            ports = self._read_json_records("ports.json", PortRecord)
        else:
            assert self._session_factory is not None
            try:
                with self._session_factory() as session:
                    rows = session.scalars(select(PortORM)).all()
                    ports = self._orm_to_model(rows, PortRecord)
            except SQLAlchemyError as exc:
                raise DataLoaderError(f"Failed to query ports: {exc}") from exc

        self._ports_cache = ports
        return list(ports)

    def load_routes(self, force_reload: bool = False) -> List[RouteRecord]:
        """Return all validated shipping route records."""
        if self._routes_cache is not None and not force_reload:
            return list(self._routes_cache)

        if self.backend == "json":
            routes = self._read_json_records("routes.json", RouteRecord)
        else:
            assert self._session_factory is not None
            try:
                with self._session_factory() as session:
                    rows = session.scalars(select(RouteORM)).all()
                    routes = self._orm_to_model(rows, RouteRecord)
            except SQLAlchemyError as exc:
                raise DataLoaderError(f"Failed to query routes: {exc}") from exc

        self._routes_cache = routes
        return list(routes)

    def load_partners(self, force_reload: bool = False) -> List[PartnerRecord]:
        """Return all validated logistics partner directory records."""
        if self._partners_cache is not None and not force_reload:
            return list(self._partners_cache)

        if self.backend == "json":
            partners = self._read_json_records("partners.json", PartnerRecord)
        else:
            assert self._session_factory is not None
            try:
                with self._session_factory() as session:
                    rows = session.scalars(select(PartnerORM)).all()
                    partners = self._orm_to_model(rows, PartnerRecord)
            except SQLAlchemyError as exc:
                raise DataLoaderError(f"Failed to query partners: {exc}") from exc

        self._partners_cache = partners
        return list(partners)

    def get_ports_df(self) -> pd.DataFrame:
        """Return port records as a Pandas DataFrame for structured filtering."""
        records = [p.model_dump(mode="json") for p in self.load_ports()]
        return pd.DataFrame(records)

    def get_routes_df(self) -> pd.DataFrame:
        """Return route records as a Pandas DataFrame for structured filtering."""
        records = [r.model_dump(mode="json") for r in self.load_routes()]
        return pd.DataFrame(records)

    def get_partners_df(self) -> pd.DataFrame:
        """Return partner records as a flattened Pandas DataFrame for structured filtering."""
        records = [p.model_dump(mode="json") for p in self.load_partners()]
        return pd.DataFrame(records)

    def get_port_by_id(self, port_id: str) -> PortRecord:
        """Fetch a single port by port_id or raise RecordNotFoundError."""
        for port in self.load_ports():
            if port.port_id == port_id:
                return port
        raise RecordNotFoundError(f"Port not found: {port_id}")

    def get_port_by_code(self, port_code: str) -> PortRecord:
        """Fetch a single port by UN/LOCODE or IATA code."""
        normalized = port_code.strip().upper()
        for port in self.load_ports():
            if port.port_code.upper() == normalized:
                return port
        raise RecordNotFoundError(f"Port code not found: {port_code}")

    def get_partner_by_id(self, partner_id: str) -> PartnerRecord:
        """Fetch a single partner by partner_id or raise RecordNotFoundError."""
        for partner in self.load_partners():
            if partner.partner_id == partner_id:
                return partner
        raise RecordNotFoundError(f"Partner not found: {partner_id}")

    def save_plan(self, plan: LogisticsPlanResponse) -> LogisticsPlanResponse:
        """Persist or update a generated logistics plan keyed by shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                self._plans_store[plan.shipment_id] = plan
                self._write_state_map("plans", self._plans_store)
                return plan

        assert self._session_factory is not None
        for _attempt in range(3):
            try:
                with self._session_factory() as session:
                    existing = session.get(LogisticsPlanORM, plan.shipment_id)
                    payload = plan.model_dump(mode="json")
                    if existing is None:
                        session.add(
                            LogisticsPlanORM(
                                shipment_id=plan.shipment_id,
                                exporter_id=plan.exporter_id,
                                planning_status=plan.planning_status.value,
                                payload=payload,
                                generated_at=plan.generated_at,
                            )
                        )
                    else:
                        existing.exporter_id = plan.exporter_id
                        existing.planning_status = plan.planning_status.value
                        existing.payload = payload
                        existing.generated_at = plan.generated_at
                    try:
                        session.commit()
                        return plan
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(f"Failed to save logistics plan '{plan.shipment_id}': {exc}") from exc
        raise ConcurrentUpdateError(f"Concurrent conflict while saving plan '{plan.shipment_id}'.")

    def get_plan(self, shipment_id: str) -> Optional[LogisticsPlanResponse]:
        """Retrieve a previously generated logistics plan by shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                return self._plans_store.get(shipment_id)

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(LogisticsPlanORM, shipment_id)
                if row is None:
                    return None
                return LogisticsPlanResponse(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve logistics plan '{shipment_id}': {exc}") from exc

    def list_plans(self, exporter_id: Optional[str] = None) -> List[LogisticsPlanResponse]:
        """List stored logistics plans, optionally filtered by exporter_id."""
        if self.backend == "json":
            with self._json_lock:
                items = list(self._plans_store.values())
                if exporter_id is not None:
                    items = [p for p in items if p.exporter_id == exporter_id]
                items.sort(key=lambda p: p.generated_at, reverse=True)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(LogisticsPlanORM).order_by(LogisticsPlanORM.generated_at.desc())
                if exporter_id is not None:
                    stmt = stmt.where(LogisticsPlanORM.exporter_id == exporter_id)
                rows = session.scalars(stmt).all()
                return [LogisticsPlanResponse(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list logistics plans: {exc}") from exc

    def save_collaboration(self, record: CollaborationRecord) -> CollaborationRecord:
        """Persist a collaboration invitation or update."""
        if self.backend == "json":
            with self._json_lock:
                self._collaborations_store[record.collaboration_id] = record
                self._write_state_map("collaborations", self._collaborations_store)
                return record

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing = session.get(CollaborationORM, record.collaboration_id)
                payload = record.model_dump(mode="json")
                if existing is None:
                    session.add(
                        CollaborationORM(
                            collaboration_id=record.collaboration_id,
                            shipment_id=record.shipment_id,
                            exporter_id=record.exporter_id,
                            partner_id=record.partner_id,
                            status=record.status.value,
                            payload=payload,
                            created_at=record.created_at,
                            updated_at=record.updated_at,
                        )
                    )
                else:
                    existing.status = record.status.value
                    existing.payload = payload
                    existing.updated_at = record.updated_at
                session.commit()
                return record
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save collaboration '{record.collaboration_id}': {exc}"
            ) from exc

    def get_collaboration(self, collaboration_id: str) -> CollaborationRecord:
        """Retrieve a collaboration record or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                record = self._collaborations_store.get(collaboration_id)
                if record is None:
                    raise RecordNotFoundError(f"Collaboration not found: {collaboration_id}")
                return record

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(CollaborationORM, collaboration_id)
                if row is None:
                    raise RecordNotFoundError(f"Collaboration not found: {collaboration_id}")
                return CollaborationRecord(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve collaboration '{collaboration_id}': {exc}"
            ) from exc

    def list_collaborations(self, shipment_id: Optional[str] = None) -> List[CollaborationRecord]:
        """List collaboration records, optionally filtered by shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                records = list(self._collaborations_store.values())
                if shipment_id is not None:
                    records = [r for r in records if r.shipment_id == shipment_id]
                return records

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(CollaborationORM)
                if shipment_id is not None:
                    stmt = stmt.where(CollaborationORM.shipment_id == shipment_id)
                rows = session.scalars(stmt).all()
                return [CollaborationRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list collaborations: {exc}") from exc

    def update_collaboration_status(
        self,
        collaboration_id: str,
        status: CollaborationStatus,
        partner_note: Optional[str] = None,
        partner_user_id: Optional[str] = None,
    ) -> CollaborationRecord:
        """Update status (e.g., accepted/rejected) of an existing collaboration invitation."""
        record = self.get_collaboration(collaboration_id)
        now = datetime.now(timezone.utc)
        responded_at = (
            now
            if status in {CollaborationStatus.ACCEPTED, CollaborationStatus.REJECTED}
            else record.responded_at
        )
        updated = record.model_copy(
            update={
                "status": status,
                "partner_note": partner_note if partner_note is not None else record.partner_note,
                "partner_user_id": (
                    partner_user_id if partner_user_id is not None else record.partner_user_id
                ),
                "updated_at": now,
                "responded_at": responded_at,
            }
        )
        return self.save_collaboration(updated)

    def save_activity(self, record: ActivityLogRecord) -> ActivityLogRecord:
        """Persist an immutable activity log event."""
        if self.backend == "json":
            with self._json_lock:
                self._activities_store[record.activity_id] = record
                self._write_state_map("activities", self._activities_store)
                return record

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                payload = record.model_dump(mode="json")
                existing = session.get(ActivityLogORM, record.activity_id)
                if existing is not None:
                    raise DataLoaderError(f"Duplicate activity_id '{record.activity_id}'.")
                session.add(
                    ActivityLogORM(
                        activity_id=record.activity_id,
                        shipment_id=record.shipment_id,
                        actor_id=record.actor_id,
                        action=record.action.value,
                        related_record_id=record.related_record_id,
                        payload=payload,
                        timestamp=record.timestamp,
                    )
                )
                session.commit()
                return record
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save activity '{record.activity_id}': {exc}") from exc

    def list_activities(self, shipment_id: Optional[str] = None) -> List[ActivityLogRecord]:
        """List chronological activity history, optionally filtered by shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                records = list(self._activities_store.values())
                if shipment_id is not None:
                    records = [r for r in records if r.shipment_id == shipment_id]
                records.sort(key=lambda r: (r.timestamp, r.activity_id))
                return records

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(ActivityLogORM).order_by(ActivityLogORM.timestamp.asc())
                if shipment_id is not None:
                    stmt = stmt.where(ActivityLogORM.shipment_id == shipment_id)
                rows = session.scalars(stmt).all()
                return [ActivityLogRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list activities: {exc}") from exc

    def save_task(self, task: ShipmentTaskRecord) -> ShipmentTaskRecord:
        """Persist a new or updated shipment task."""
        if self.backend == "json":
            with self._json_lock:
                self._tasks_store[task.task_id] = task
                self._write_state_map("tasks", self._tasks_store)
                return task

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing = session.get(ShipmentTaskORM, task.task_id)
                payload = task.model_dump(mode="json")
                if existing is None:
                    session.add(
                        ShipmentTaskORM(
                            task_id=task.task_id,
                            shipment_id=task.shipment_id,
                            status=task.status.value,
                            assigned_to=task.assigned_to,
                            idempotency_key=task.idempotency_key,
                            payload=payload,
                            created_at=task.created_at,
                            updated_at=task.updated_at,
                        )
                    )
                else:
                    existing.status = task.status.value
                    existing.assigned_to = task.assigned_to
                    existing.idempotency_key = task.idempotency_key
                    existing.payload = payload
                    existing.updated_at = task.updated_at
                session.commit()
                return task
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save task '{task.task_id}': {exc}") from exc

    def save_task_idempotent(self, task: ShipmentTaskRecord) -> Tuple[ShipmentTaskRecord, bool]:
        """Persist a new task or return existing one matching idempotency_key (JSON-locked / DB-unique)."""
        if not task.idempotency_key:
            return self.save_task(task), True

        if self.backend == "json":
            with self._json_lock:
                for existing in self._tasks_store.values():
                    if (
                        existing.shipment_id == task.shipment_id
                        and existing.idempotency_key == task.idempotency_key
                    ):
                        return existing, False
                self._tasks_store[task.task_id] = task
                self._write_state_map("tasks", self._tasks_store)
                return task, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.scalars(
                    select(ShipmentTaskORM).where(
                        ShipmentTaskORM.shipment_id == task.shipment_id,
                        ShipmentTaskORM.idempotency_key == task.idempotency_key,
                    )
                ).first()
                if row is not None:
                    return ShipmentTaskRecord(**row.payload), False
                try:
                    session.add(
                        ShipmentTaskORM(
                            task_id=task.task_id,
                            shipment_id=task.shipment_id,
                            status=task.status.value,
                            assigned_to=task.assigned_to,
                            idempotency_key=task.idempotency_key,
                            payload=task.model_dump(mode="json"),
                            created_at=task.created_at,
                            updated_at=task.updated_at,
                        )
                    )
                    session.commit()
                    return task, True
                except IntegrityError:
                    session.rollback()
                    winner = session.scalars(
                        select(ShipmentTaskORM).where(
                            ShipmentTaskORM.shipment_id == task.shipment_id,
                            ShipmentTaskORM.idempotency_key == task.idempotency_key,
                        )
                    ).first()
                    if winner is not None:
                        return ShipmentTaskRecord(**winner.payload), False
                    raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save task idempotently '{task.task_id}': {exc}") from exc

    def get_task(self, task_id: str) -> ShipmentTaskRecord:
        """Retrieve a shipment task by task_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                task = self._tasks_store.get(task_id)
                if task is None:
                    raise RecordNotFoundError(f"Task not found: {task_id}")
                return task

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(ShipmentTaskORM, task_id)
                if row is None:
                    raise RecordNotFoundError(f"Task not found: {task_id}")
                return ShipmentTaskRecord(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve task '{task_id}': {exc}") from exc

    def list_tasks(self, shipment_id: Optional[str] = None) -> List[ShipmentTaskRecord]:
        """List shipment tasks, optionally filtered by shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                records = list(self._tasks_store.values())
                if shipment_id is not None:
                    records = [r for r in records if r.shipment_id == shipment_id]
                records.sort(key=lambda r: r.created_at)
                return records

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(ShipmentTaskORM).order_by(ShipmentTaskORM.created_at.asc())
                if shipment_id is not None:
                    stmt = stmt.where(ShipmentTaskORM.shipment_id == shipment_id)
                rows = session.scalars(stmt).all()
                return [ShipmentTaskRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list tasks: {exc}") from exc

    def save_event(self, event: AgentEvent) -> AgentEvent:
        """Persist a new structured AgentEvent without overwriting existing events."""
        if self.backend == "json":
            with self._json_lock:
                if event.event_id in self._events_store:
                    raise DataLoaderError(f"Duplicate event_id '{event.event_id}'.")
                for existing in self._events_store.values():
                    if existing.idempotency_key == event.idempotency_key:
                        raise DataLoaderError(f"Duplicate idempotency_key '{event.idempotency_key}'.")
                self._events_store[event.event_id] = event
                self._write_state_map("events", self._events_store)
                return event

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                if session.get(AgentEventORM, event.event_id) is not None:
                    raise DataLoaderError(f"Duplicate event_id '{event.event_id}'.")
                dup_key = session.scalars(
                    select(AgentEventORM).where(AgentEventORM.idempotency_key == event.idempotency_key)
                ).first()
                if dup_key is not None:
                    raise DataLoaderError(f"Duplicate idempotency_key '{event.idempotency_key}'.")

                session.add(
                    AgentEventORM(
                        event_id=event.event_id,
                        shipment_id=event.shipment_id,
                        event_type=event.event_type.value,
                        source_agent=event.source_agent.value,
                        target_agent=event.target_agent.value if event.target_agent else None,
                        correlation_id=event.correlation_id,
                        idempotency_key=event.idempotency_key,
                        delivery_status=event.delivery_status.value,
                        schema_version=event.schema_version,
                        payload=event.model_dump(mode="json"),
                        timestamp=event.timestamp,
                        updated_at=event.updated_at,
                    )
                )
                session.commit()
                return event
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save event '{event.event_id}': {exc}") from exc

    def update_event(self, event: AgentEvent) -> AgentEvent:
        """Update delivery status and processing metadata on an existing AgentEvent."""
        if self.backend == "json":
            with self._json_lock:
                if event.event_id not in self._events_store:
                    raise RecordNotFoundError(f"Event not found: {event.event_id}")
                self._events_store[event.event_id] = event
                self._write_state_map("events", self._events_store)
                return event

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(AgentEventORM, event.event_id)
                if row is None:
                    raise RecordNotFoundError(f"Event not found: {event.event_id}")
                row.delivery_status = event.delivery_status.value
                row.payload = event.model_dump(mode="json")
                row.updated_at = event.updated_at
                session.commit()
                return event
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to update event '{event.event_id}': {exc}") from exc

    def get_event(self, event_id: str) -> AgentEvent:
        """Retrieve a stored AgentEvent by event_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                event = self._events_store.get(event_id)
                if event is None:
                    raise RecordNotFoundError(f"Event not found: {event_id}")
                return event

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(AgentEventORM, event_id)
                if row is None:
                    raise RecordNotFoundError(f"Event not found: {event_id}")
                return AgentEvent(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve event '{event_id}': {exc}") from exc

    def get_event_by_idempotency_key(self, idempotency_key: str) -> Optional[AgentEvent]:
        """Lookup an existing event by idempotency_key, or return None."""
        if self.backend == "json":
            with self._json_lock:
                for event in self._events_store.values():
                    if event.idempotency_key == idempotency_key:
                        return event
                return None

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.scalars(
                    select(AgentEventORM).where(AgentEventORM.idempotency_key == idempotency_key)
                ).first()
                if row is None:
                    return None
                return AgentEvent(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to lookup event by idempotency_key '{idempotency_key}': {exc}"
            ) from exc

    def list_events(
        self,
        *,
        shipment_id: Optional[str] = None,
        event_type: Optional[AgentEventType] = None,
        delivery_status: Optional[EventDeliveryStatus] = None,
    ) -> List[AgentEvent]:
        """List stored events chronologically with optional filters."""
        if self.backend == "json":
            with self._json_lock:
                records = list(self._events_store.values())
                if shipment_id is not None:
                    records = [e for e in records if e.shipment_id == shipment_id]
                if event_type is not None:
                    records = [e for e in records if e.event_type == event_type]
                if delivery_status is not None:
                    records = [e for e in records if e.delivery_status == delivery_status]
                records.sort(key=lambda e: (e.timestamp, e.event_id))
                return records

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(AgentEventORM).order_by(
                    AgentEventORM.timestamp.asc(), AgentEventORM.event_id.asc()
                )
                if shipment_id is not None:
                    stmt = stmt.where(AgentEventORM.shipment_id == shipment_id)
                if event_type is not None:
                    stmt = stmt.where(AgentEventORM.event_type == event_type.value)
                if delivery_status is not None:
                    stmt = stmt.where(AgentEventORM.delivery_status == delivery_status.value)
                rows = session.scalars(stmt).all()
                return [AgentEvent(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list events: {exc}") from exc

    def list_events_for_agent(
        self,
        agent_name: AgentName,
        *,
        include_broadcast: bool = True,
        shipment_id: Optional[str] = None,
        delivery_status: Optional[EventDeliveryStatus] = None,
    ) -> List[AgentEvent]:
        """List events targeted to agent_name and (optionally) broadcast events."""
        if self.backend == "json":
            with self._json_lock:
                records = list(self._events_store.values())
                if include_broadcast:
                    records = [
                        e
                        for e in records
                        if e.target_agent == agent_name or e.target_agent is None
                    ]
                else:
                    records = [e for e in records if e.target_agent == agent_name]
                if shipment_id is not None:
                    records = [e for e in records if e.shipment_id == shipment_id]
                if delivery_status is not None:
                    records = [e for e in records if e.delivery_status == delivery_status]
                records.sort(key=lambda e: (e.timestamp, e.event_id))
                return records

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(AgentEventORM).order_by(
                    AgentEventORM.timestamp.asc(), AgentEventORM.event_id.asc()
                )
                if include_broadcast:
                    stmt = stmt.where(
                        or_(
                            AgentEventORM.target_agent == agent_name.value,
                            AgentEventORM.target_agent.is_(None),
                        )
                    )
                else:
                    stmt = stmt.where(AgentEventORM.target_agent == agent_name.value)
                if shipment_id is not None:
                    stmt = stmt.where(AgentEventORM.shipment_id == shipment_id)
                if delivery_status is not None:
                    stmt = stmt.where(AgentEventORM.delivery_status == delivery_status.value)
                rows = session.scalars(stmt).all()
                return [AgentEvent(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list events for agent '{agent_name.value}': {exc}"
            ) from exc

    @staticmethod
    def _to_utc(dt: datetime) -> datetime:
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)

    def save_event_with_deliveries(
        self,
        event: AgentEvent,
        deliveries: Sequence[EventDelivery],
        is_same_event: Callable[[AgentEvent], bool],
    ) -> Tuple[AgentEvent, bool]:
        """Atomically persist an AgentEvent and its per-recipient deliveries with idempotency handling."""
        if self.backend == "json":
            with self._json_lock:
                for existing in self._events_store.values():
                    if existing.idempotency_key == event.idempotency_key:
                        if is_same_event(existing):
                            return existing, False
                        raise IdempotencyConflictError(
                            f"Idempotency key '{event.idempotency_key}' already exists for a conflicting event "
                            f"('{existing.event_id}')."
                        )
                if event.event_id in self._events_store:
                    raise DataLoaderError(f"Duplicate event_id '{event.event_id}'.")

                self._events_store[event.event_id] = event
                for delivery in deliveries:
                    self._deliveries_store[delivery.delivery_id] = delivery
                self._write_state_map("events", self._events_store)
                self._write_state_map("event_deliveries", self._deliveries_store)
                return event, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                try:
                    session.add(
                        AgentEventORM(
                            event_id=event.event_id,
                            shipment_id=event.shipment_id,
                            event_type=event.event_type.value,
                            source_agent=event.source_agent.value,
                            target_agent=event.target_agent.value if event.target_agent else None,
                            correlation_id=event.correlation_id,
                            idempotency_key=event.idempotency_key,
                            delivery_status=event.delivery_status.value,
                            schema_version=event.schema_version,
                            payload=event.model_dump(mode="json"),
                            timestamp=event.timestamp,
                            updated_at=event.updated_at,
                        )
                    )
                    session.flush()
                    for delivery in deliveries:
                        session.add(
                            EventDeliveryORM(
                                delivery_id=delivery.delivery_id,
                                event_id=delivery.event_id,
                                shipment_id=delivery.shipment_id,
                                recipient_agent=delivery.recipient_agent.value,
                                consumer_idempotency_key=delivery.consumer_idempotency_key,
                                delivery_status=delivery.delivery_status.value,
                                attempt_count=delivery.attempt_count,
                                max_attempts=delivery.max_attempts,
                                lease_expires_at=delivery.lease_expires_at,
                                next_retry_at=delivery.next_retry_at,
                                version=delivery.version,
                                payload=delivery.model_dump(mode="json"),
                                created_at=delivery.created_at,
                                updated_at=delivery.updated_at,
                            )
                        )
                    session.commit()
                    return event, True
                except IntegrityError:
                    session.rollback()
                    winning_row = session.scalars(
                        select(AgentEventORM).where(
                            AgentEventORM.idempotency_key == event.idempotency_key
                        )
                    ).first()
                    if winning_row is None:
                        raise DataLoaderError(
                            f"Integrity conflict while saving event '{event.event_id}'."
                        )
                    winning = AgentEvent(**winning_row.payload)
                    if is_same_event(winning):
                        return winning, False
                    raise IdempotencyConflictError(
                        f"Idempotency key '{event.idempotency_key}' already exists for a conflicting event "
                        f"('{winning.event_id}')."
                    )
        except IdempotencyConflictError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save event '{event.event_id}': {exc}") from exc

    def update_event_atomic(
        self,
        event_id: str,
        expected_statuses: Sequence[EventDeliveryStatus],
        mutator: Callable[[AgentEvent], AgentEvent],
    ) -> AgentEvent:
        """Atomically transition AgentEvent status only if current status matches expected_statuses."""
        allowed = {s.value for s in expected_statuses}
        if self.backend == "json":
            with self._json_lock:
                existing = self._events_store.get(event_id)
                if existing is None:
                    raise RecordNotFoundError(f"Event not found: {event_id}")
                if existing.delivery_status.value not in allowed:
                    raise ConcurrentUpdateError(
                        f"Event '{event_id}' status '{existing.delivery_status.value}' is not eligible for update."
                    )
                updated = mutator(existing)
                self._events_store[event_id] = updated
                self._write_state_map("events", self._events_store)
                return updated

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(AgentEventORM, event_id)
                if row is None:
                    raise RecordNotFoundError(f"Event not found: {event_id}")
                existing = AgentEvent(**row.payload)
                if existing.delivery_status.value not in allowed:
                    raise ConcurrentUpdateError(
                        f"Event '{event_id}' status '{existing.delivery_status.value}' is not eligible for update."
                    )
                updated = mutator(existing)
                res = session.execute(
                    update(AgentEventORM)
                    .where(
                        AgentEventORM.event_id == event_id,
                        AgentEventORM.delivery_status == existing.delivery_status.value,
                    )
                    .values(
                        delivery_status=updated.delivery_status.value,
                        updated_at=updated.updated_at,
                        payload=updated.model_dump(mode="json"),
                    )
                )
                if res.rowcount != 1:
                    session.rollback()
                    raise ConcurrentUpdateError(
                        f"Event '{event_id}' was concurrently modified by another request."
                    )
                session.commit()
                return updated
        except (RecordNotFoundError, ConcurrentUpdateError):
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to update event '{event_id}': {exc}") from exc

    def save_deliveries(self, deliveries: Sequence[EventDelivery]) -> List[EventDelivery]:
        """Persist delivery records idempotently by consumer_idempotency_key."""
        if not deliveries:
            return []
        if self.backend == "json":
            with self._json_lock:
                saved: List[EventDelivery] = []
                by_key = {d.consumer_idempotency_key: d for d in self._deliveries_store.values()}
                changed = False
                for delivery in deliveries:
                    existing = by_key.get(delivery.consumer_idempotency_key)
                    if existing is not None:
                        saved.append(existing)
                    else:
                        self._deliveries_store[delivery.delivery_id] = delivery
                        by_key[delivery.consumer_idempotency_key] = delivery
                        saved.append(delivery)
                        changed = True
                if changed:
                    self._write_state_map("event_deliveries", self._deliveries_store)
                return saved

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                saved = []
                for delivery in deliveries:
                    existing_row = session.scalars(
                        select(EventDeliveryORM).where(
                            EventDeliveryORM.consumer_idempotency_key
                            == delivery.consumer_idempotency_key
                        )
                    ).first()
                    if existing_row is not None:
                        saved.append(EventDelivery(**existing_row.payload))
                        continue
                    try:
                        session.add(
                            EventDeliveryORM(
                                delivery_id=delivery.delivery_id,
                                event_id=delivery.event_id,
                                shipment_id=delivery.shipment_id,
                                recipient_agent=delivery.recipient_agent.value,
                                consumer_idempotency_key=delivery.consumer_idempotency_key,
                                delivery_status=delivery.delivery_status.value,
                                attempt_count=delivery.attempt_count,
                                max_attempts=delivery.max_attempts,
                                lease_expires_at=delivery.lease_expires_at,
                                next_retry_at=delivery.next_retry_at,
                                version=delivery.version,
                                payload=delivery.model_dump(mode="json"),
                                created_at=delivery.created_at,
                                updated_at=delivery.updated_at,
                            )
                        )
                        session.flush()
                        saved.append(delivery)
                    except IntegrityError:
                        session.rollback()
                        winner = session.scalars(
                            select(EventDeliveryORM).where(
                                EventDeliveryORM.consumer_idempotency_key
                                == delivery.consumer_idempotency_key
                            )
                        ).first()
                        if winner is not None:
                            saved.append(EventDelivery(**winner.payload))
                        else:
                            raise
                session.commit()
                return saved
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save deliveries: {exc}") from exc

    def get_delivery(self, delivery_id: str) -> EventDelivery:
        """Retrieve a single EventDelivery by delivery_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                delivery = self._deliveries_store.get(delivery_id)
                if delivery is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                return delivery

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(EventDeliveryORM, delivery_id)
                if row is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                return EventDelivery(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve delivery '{delivery_id}': {exc}") from exc

    def list_deliveries_for_event(self, event_id: str) -> List[EventDelivery]:
        """List all per-recipient deliveries for an event."""
        if self.backend == "json":
            with self._json_lock:
                items = [d for d in self._deliveries_store.values() if d.event_id == event_id]
                items.sort(key=lambda d: (d.created_at, d.recipient_agent.value))
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(EventDeliveryORM)
                    .where(EventDeliveryORM.event_id == event_id)
                    .order_by(
                        EventDeliveryORM.created_at.asc(),
                        EventDeliveryORM.recipient_agent.asc(),
                    )
                )
                rows = session.scalars(stmt).all()
                return [EventDelivery(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list deliveries for event '{event_id}': {exc}") from exc

    def list_deliveries_for_agent(
        self,
        agent_name: AgentName,
        *,
        shipment_id: Optional[str] = None,
        delivery_status: Optional[DeliveryStatus] = None,
        pending_only: bool = False,
        now: Optional[datetime] = None,
    ) -> List[EventDelivery]:
        """List deliveries assigned to agent_name, optionally filtering by shipment and claimability."""
        current_time = self._to_utc(now or datetime.now(timezone.utc))
        if self.backend == "json":
            with self._json_lock:
                items = [
                    d
                    for d in self._deliveries_store.values()
                    if d.recipient_agent == agent_name
                    and (shipment_id is None or d.shipment_id == shipment_id)
                ]
        else:
            assert self._session_factory is not None
            try:
                with self._session_factory() as session:
                    stmt = (
                        select(EventDeliveryORM)
                        .where(EventDeliveryORM.recipient_agent == agent_name.value)
                        .order_by(
                            EventDeliveryORM.created_at.asc(),
                            EventDeliveryORM.delivery_id.asc(),
                        )
                    )
                    if shipment_id is not None:
                        stmt = stmt.where(EventDeliveryORM.shipment_id == shipment_id)
                    if delivery_status is not None:
                        stmt = stmt.where(
                            EventDeliveryORM.delivery_status == delivery_status.value
                        )
                    rows = session.scalars(stmt).all()
                    items = [EventDelivery(**row.payload) for row in rows]
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed to list deliveries for agent '{agent_name.value}': {exc}"
                ) from exc

        if delivery_status is not None:
            items = [d for d in items if d.delivery_status == delivery_status]
        if pending_only:
            items = [
                d
                for d in items
                if d.delivery_status == DeliveryStatus.PENDING
                or (
                    d.delivery_status == DeliveryStatus.RETRY_SCHEDULED
                    and (d.next_retry_at is None or self._to_utc(d.next_retry_at) <= current_time)
                )
            ]
        items.sort(key=lambda d: (d.created_at, d.delivery_id))
        return items

    def claim_delivery_atomic(
        self,
        *,
        delivery_id: str,
        recipient_agent: AgentName,
        worker_id: Optional[str],
        lease_seconds: int,
        now: datetime,
    ) -> EventDelivery:
        """Atomically claim a pending or due-retry delivery for a specific recipient agent."""
        now_utc = self._to_utc(now)
        lease_expires_at = now_utc + timedelta(seconds=lease_seconds)

        if self.backend == "json":
            with self._json_lock:
                current = self._deliveries_store.get(delivery_id)
                if current is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                if current.recipient_agent != recipient_agent:
                    raise DeliveryAuthorizationError(
                        f"Agent '{recipient_agent.value}' cannot claim delivery '{delivery_id}' "
                        f"addressed to '{current.recipient_agent.value}'."
                    )
                is_claimable = current.delivery_status == DeliveryStatus.PENDING or (
                    current.delivery_status == DeliveryStatus.RETRY_SCHEDULED
                    and (
                        current.next_retry_at is None
                        or self._to_utc(current.next_retry_at) <= now_utc
                    )
                )
                if not is_claimable:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' cannot be claimed in status '{current.delivery_status.value}'."
                    )
                if current.attempt_count >= current.max_attempts:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' has reached max_attempts ({current.max_attempts})."
                    )
                updated = current.model_copy(
                    update={
                        "delivery_status": DeliveryStatus.PROCESSING,
                        "attempt_count": current.attempt_count + 1,
                        "worker_id": worker_id,
                        "delivered_at": current.delivered_at or now_utc,
                        "processing_started_at": now_utc,
                        "lease_expires_at": lease_expires_at,
                        "next_retry_at": None,
                        "updated_at": now_utc,
                        "version": current.version + 1,
                    }
                )
                self._deliveries_store[delivery_id] = updated
                self._write_state_map("event_deliveries", self._deliveries_store)
                return updated

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(EventDeliveryORM, delivery_id)
                if row is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                current = EventDelivery(**row.payload)
                if current.recipient_agent != recipient_agent:
                    raise DeliveryAuthorizationError(
                        f"Agent '{recipient_agent.value}' cannot claim delivery '{delivery_id}' "
                        f"addressed to '{current.recipient_agent.value}'."
                    )
                is_claimable = current.delivery_status == DeliveryStatus.PENDING or (
                    current.delivery_status == DeliveryStatus.RETRY_SCHEDULED
                    and (
                        current.next_retry_at is None
                        or self._to_utc(current.next_retry_at) <= now_utc
                    )
                )
                if not is_claimable:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' cannot be claimed in status '{current.delivery_status.value}'."
                    )
                if current.attempt_count >= current.max_attempts:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' has reached max_attempts ({current.max_attempts})."
                    )

                updated = current.model_copy(
                    update={
                        "delivery_status": DeliveryStatus.PROCESSING,
                        "attempt_count": current.attempt_count + 1,
                        "worker_id": worker_id,
                        "delivered_at": current.delivered_at or now_utc,
                        "processing_started_at": now_utc,
                        "lease_expires_at": lease_expires_at,
                        "next_retry_at": None,
                        "updated_at": now_utc,
                        "version": current.version + 1,
                    }
                )
                res = session.execute(
                    update(EventDeliveryORM)
                    .where(
                        EventDeliveryORM.delivery_id == delivery_id,
                        EventDeliveryORM.recipient_agent == recipient_agent.value,
                        EventDeliveryORM.version == current.version,
                        EventDeliveryORM.delivery_status.in_(
                            [DeliveryStatus.PENDING.value, DeliveryStatus.RETRY_SCHEDULED.value]
                        ),
                    )
                    .values(
                        delivery_status=updated.delivery_status.value,
                        attempt_count=updated.attempt_count,
                        lease_expires_at=updated.lease_expires_at,
                        next_retry_at=None,
                        version=updated.version,
                        updated_at=updated.updated_at,
                        payload=updated.model_dump(mode="json"),
                    )
                )
                if res.rowcount != 1:
                    session.rollback()
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' was claimed concurrently by another worker."
                    )
                session.commit()
                return updated
        except (RecordNotFoundError, DeliveryAuthorizationError, ConcurrentUpdateError):
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to claim delivery '{delivery_id}': {exc}") from exc

    def update_delivery_atomic(
        self,
        *,
        delivery_id: str,
        recipient_agent: Optional[AgentName],
        expected_statuses: Sequence[DeliveryStatus],
        mutator: Callable[[EventDelivery], EventDelivery],
    ) -> EventDelivery:
        """Atomically update a delivery using optimistic version and status preconditions."""
        allowed = {s.value for s in expected_statuses}
        if self.backend == "json":
            with self._json_lock:
                current = self._deliveries_store.get(delivery_id)
                if current is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                if recipient_agent is not None and current.recipient_agent != recipient_agent:
                    raise DeliveryAuthorizationError(
                        f"Agent '{recipient_agent.value}' cannot update delivery '{delivery_id}' "
                        f"addressed to '{current.recipient_agent.value}'."
                    )
                if current.delivery_status.value not in allowed:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' status '{current.delivery_status.value}' cannot transition."
                    )
                updated = mutator(current).model_copy(update={"version": current.version + 1})
                self._deliveries_store[delivery_id] = updated
                self._write_state_map("event_deliveries", self._deliveries_store)
                return updated

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(EventDeliveryORM, delivery_id)
                if row is None:
                    raise RecordNotFoundError(f"Delivery not found: {delivery_id}")
                current = EventDelivery(**row.payload)
                if recipient_agent is not None and current.recipient_agent != recipient_agent:
                    raise DeliveryAuthorizationError(
                        f"Agent '{recipient_agent.value}' cannot update delivery '{delivery_id}' "
                        f"addressed to '{current.recipient_agent.value}'."
                    )
                if current.delivery_status.value not in allowed:
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' status '{current.delivery_status.value}' cannot transition."
                    )
                updated = mutator(current).model_copy(update={"version": current.version + 1})
                res = session.execute(
                    update(EventDeliveryORM)
                    .where(
                        EventDeliveryORM.delivery_id == delivery_id,
                        EventDeliveryORM.version == current.version,
                        EventDeliveryORM.delivery_status.in_(list(allowed)),
                    )
                    .values(
                        delivery_status=updated.delivery_status.value,
                        attempt_count=updated.attempt_count,
                        lease_expires_at=updated.lease_expires_at,
                        next_retry_at=updated.next_retry_at,
                        version=updated.version,
                        updated_at=updated.updated_at,
                        payload=updated.model_dump(mode="json"),
                    )
                )
                if res.rowcount != 1:
                    session.rollback()
                    raise ConcurrentUpdateError(
                        f"Delivery '{delivery_id}' was updated concurrently by another worker."
                    )
                session.commit()
                return updated
        except (RecordNotFoundError, DeliveryAuthorizationError, ConcurrentUpdateError):
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to update delivery '{delivery_id}': {exc}") from exc

    def list_expired_processing_deliveries(self, now: datetime) -> List[EventDelivery]:
        """Return PROCESSING deliveries whose lease_expires_at <= now."""
        now_utc = self._to_utc(now)
        if self.backend == "json":
            with self._json_lock:
                return [
                    d
                    for d in self._deliveries_store.values()
                    if d.delivery_status == DeliveryStatus.PROCESSING
                    and d.lease_expires_at is not None
                    and self._to_utc(d.lease_expires_at) <= now_utc
                ]

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                rows = session.scalars(
                    select(EventDeliveryORM).where(
                        EventDeliveryORM.delivery_status == DeliveryStatus.PROCESSING.value
                    )
                ).all()
                items = [EventDelivery(**row.payload) for row in rows]
                return [
                    d
                    for d in items
                    if d.lease_expires_at is not None and self._to_utc(d.lease_expires_at) <= now_utc
                ]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to query expired leases: {exc}") from exc

    def save_document(
        self,
        metadata: DocumentMetadata,
        *,
        storage_key: Optional[str] = None,
    ) -> DocumentMetadata:
        """Persist or update DocumentMetadata; storage_key is required on initial insert."""
        if self.backend == "json":
            with self._json_lock:
                if metadata.document_id not in self._documents_store and not storage_key:
                    raise DataLoaderError("storage_key is required when creating a new document record.")
                self._documents_store[metadata.document_id] = metadata
                if storage_key is not None:
                    self._document_storage_links_store[metadata.document_id] = DocumentStorageLink(
                        document_id=metadata.document_id,
                        shipment_id=metadata.shipment_id,
                        storage_key=storage_key,
                    )
                    self._write_state_map(
                        "document_storage_links", self._document_storage_links_store
                    )
                self._write_state_map("documents", self._documents_store)
                return metadata

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing = session.get(DocumentMetadataORM, metadata.document_id)
                payload = metadata.model_dump(mode="json")
                if existing is None:
                    if not storage_key:
                        raise DataLoaderError(
                            "storage_key is required when creating a new document record."
                        )
                    session.add(
                        DocumentMetadataORM(
                            document_id=metadata.document_id,
                            shipment_id=metadata.shipment_id,
                            storage_key=storage_key,
                            document_type=metadata.document_type.value,
                            processing_status=metadata.processing_status.value,
                            checksum_sha256=metadata.checksum_sha256,
                            payload=payload,
                            created_at=metadata.created_at,
                            updated_at=metadata.updated_at,
                        )
                    )
                else:
                    existing.document_type = metadata.document_type.value
                    existing.processing_status = metadata.processing_status.value
                    if storage_key is not None:
                        existing.storage_key = storage_key
                    existing.payload = payload
                    existing.updated_at = metadata.updated_at
                session.commit()
                return metadata
        except DataLoaderError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save document '{metadata.document_id}': {exc}"
            ) from exc

    def get_document(self, document_id: str) -> DocumentMetadata:
        """Retrieve DocumentMetadata or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                doc = self._documents_store.get(document_id)
                if doc is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                return doc

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentMetadataORM, document_id)
                if row is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                return DocumentMetadata(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve document '{document_id}': {exc}") from exc

    def get_document_storage_key(self, document_id: str) -> str:
        """Retrieve internal storage_key for a document (never exposed via API)."""
        if self.backend == "json":
            with self._json_lock:
                link = self._document_storage_links_store.get(document_id)
                if link is None:
                    raise RecordNotFoundError(f"Storage link not found for document: {document_id}")
                return link.storage_key

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentMetadataORM, document_id)
                if row is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                return row.storage_key
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve storage key for '{document_id}': {exc}"
            ) from exc

    def delete_document(self, document_id: str) -> None:
        """Delete document metadata and associated extraction/validation/review records."""
        if self.backend == "json":
            with self._json_lock:
                if document_id not in self._documents_store:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                self._documents_store.pop(document_id, None)
                self._document_storage_links_store.pop(document_id, None)
                self._document_extractions_store.pop(document_id, None)
                self._document_validations_store.pop(document_id, None)
                self._document_reviews_store.pop(document_id, None)
                self._write_state_map("documents", self._documents_store)
                self._write_state_map(
                    "document_storage_links", self._document_storage_links_store
                )
                self._write_state_map(
                    "document_extractions", self._document_extractions_store
                )
                self._write_state_map(
                    "document_validations", self._document_validations_store
                )
                self._write_state_map("document_reviews", self._document_reviews_store)
                return

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentMetadataORM, document_id)
                if row is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                for orm_cls in (
                    DocumentReviewORM,
                    DocumentValidationORM,
                    DocumentExtractionORM,
                ):
                    if orm_cls is DocumentReviewORM:
                        session.query(orm_cls).filter(
                            orm_cls.document_id == document_id
                        ).delete()
                    else:
                        child = session.get(orm_cls, document_id)
                        if child is not None:
                            session.delete(child)
                session.delete(row)
                session.commit()
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to delete document '{document_id}': {exc}") from exc

    def list_documents(self, shipment_id: str) -> List[DocumentMetadata]:
        """List all DocumentMetadata records belonging to a shipment."""
        if self.backend == "json":
            with self._json_lock:
                docs = [d for d in self._documents_store.values() if d.shipment_id == shipment_id]
                docs.sort(key=lambda d: (d.created_at, d.document_id))
                return docs

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(DocumentMetadataORM)
                    .where(DocumentMetadataORM.shipment_id == shipment_id)
                    .order_by(
                        DocumentMetadataORM.created_at.asc(),
                        DocumentMetadataORM.document_id.asc(),
                    )
                )
                rows = session.scalars(stmt).all()
                return [DocumentMetadata(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list documents for '{shipment_id}': {exc}") from exc

    def list_documents_by_status(
        self,
        processing_status: DocumentStatus,
        *,
        shipment_id: Optional[str] = None,
    ) -> List[DocumentMetadata]:
        """List DocumentMetadata records matching processing_status, optionally scoped to shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                docs = [
                    d
                    for d in self._documents_store.values()
                    if d.processing_status == processing_status
                    and (shipment_id is None or d.shipment_id == shipment_id)
                ]
                docs.sort(key=lambda d: (d.created_at, d.document_id))
                return docs

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(DocumentMetadataORM)
                    .where(DocumentMetadataORM.processing_status == processing_status.value)
                    .order_by(
                        DocumentMetadataORM.created_at.asc(),
                        DocumentMetadataORM.document_id.asc(),
                    )
                )
                if shipment_id is not None:
                    stmt = stmt.where(DocumentMetadataORM.shipment_id == shipment_id)
                rows = session.scalars(stmt).all()
                return [DocumentMetadata(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list documents with status '{processing_status.value}': {exc}"
            ) from exc

    def claim_document_for_processing(
        self,
        document_id: str,
        *,
        force_reprocess: bool = False,
        now: Optional[datetime] = None,
    ) -> Tuple[DocumentMetadata, bool]:
        """Atomically claim a document for processing (UPLOADED/PROCESSING_FAILED -> PROCESSING)."""
        current_time = self._to_utc(now or datetime.now(timezone.utc))
        eligible = (
            {
                DocumentStatus.UPLOADED.value,
                DocumentStatus.PROCESSING_FAILED.value,
                DocumentStatus.VALIDATION_PASSED.value,
                DocumentStatus.NEEDS_REVIEW.value,
                DocumentStatus.VALIDATION_FAILED.value,
                DocumentStatus.REJECTED.value,
            }
            if force_reprocess
            else {DocumentStatus.UPLOADED.value, DocumentStatus.PROCESSING_FAILED.value}
        )

        if self.backend == "json":
            with self._json_lock:
                doc = self._documents_store.get(document_id)
                if doc is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                if doc.processing_status.value not in eligible:
                    return doc, False
                claimed = doc.model_copy(
                    update={
                        "processing_status": DocumentStatus.PROCESSING,
                        "processing_attempts": doc.processing_attempts + 1,
                        "last_error": None,
                        "updated_at": current_time,
                    }
                )
                self._documents_store[document_id] = claimed
                self._write_state_map("documents", self._documents_store)
                return claimed, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentMetadataORM, document_id)
                if row is None:
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                doc = DocumentMetadata(**row.payload)
                if doc.processing_status.value not in eligible:
                    return doc, False
                claimed = doc.model_copy(
                    update={
                        "processing_status": DocumentStatus.PROCESSING,
                        "processing_attempts": doc.processing_attempts + 1,
                        "last_error": None,
                        "updated_at": current_time,
                    }
                )
                res = session.execute(
                    update(DocumentMetadataORM)
                    .where(
                        DocumentMetadataORM.document_id == document_id,
                        DocumentMetadataORM.processing_status == doc.processing_status.value,
                    )
                    .values(
                        processing_status=claimed.processing_status.value,
                        payload=claimed.model_dump(mode="json"),
                        updated_at=claimed.updated_at,
                    )
                )
                if res.rowcount != 1:
                    session.rollback()
                    refreshed = session.get(DocumentMetadataORM, document_id)
                    if refreshed is not None:
                        return DocumentMetadata(**refreshed.payload), False
                    raise RecordNotFoundError(f"Document not found: {document_id}")
                session.commit()
                return claimed, True
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to claim document '{document_id}' for processing: {exc}"
            ) from exc

    def save_document_extraction(
        self, extraction: DocumentExtractionResult
    ) -> DocumentExtractionResult:
        """Persist or update extracted document fields safely under concurrency."""
        if self.backend == "json":
            with self._json_lock:
                self._document_extractions_store[extraction.document_id] = extraction
                self._write_state_map("document_extractions", self._document_extractions_store)
                return extraction

        assert self._session_factory is not None
        for _attempt in range(3):
            try:
                with self._session_factory() as session:
                    existing = session.get(DocumentExtractionORM, extraction.document_id)
                    payload = extraction.model_dump(mode="json")
                    if existing is None:
                        session.add(
                            DocumentExtractionORM(
                                document_id=extraction.document_id,
                                shipment_id=extraction.shipment_id,
                                payload=payload,
                                extracted_at=extraction.extracted_at,
                            )
                        )
                    else:
                        existing.payload = payload
                        existing.extracted_at = extraction.extracted_at
                    try:
                        session.commit()
                        return extraction
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed to save extraction for '{extraction.document_id}': {exc}"
                ) from exc
        raise ConcurrentUpdateError(
            f"Concurrent update conflict saving extraction for '{extraction.document_id}'."
        )

    def get_document_extraction(self, document_id: str) -> DocumentExtractionResult:
        """Retrieve extraction result for document_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                res = self._document_extractions_store.get(document_id)
                if res is None:
                    raise RecordNotFoundError(
                        f"Extraction result not found for document: {document_id}"
                    )
                return res

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentExtractionORM, document_id)
                if row is None:
                    raise RecordNotFoundError(
                        f"Extraction result not found for document: {document_id}"
                    )
                return DocumentExtractionResult(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve extraction for '{document_id}': {exc}"
            ) from exc

    def save_document_validation(
        self, validation: DocumentValidationResult
    ) -> DocumentValidationResult:
        """Persist or update document validation results safely under concurrency."""
        if self.backend == "json":
            with self._json_lock:
                self._document_validations_store[validation.document_id] = validation
                self._write_state_map("document_validations", self._document_validations_store)
                return validation

        assert self._session_factory is not None
        for _attempt in range(3):
            try:
                with self._session_factory() as session:
                    existing = session.get(DocumentValidationORM, validation.document_id)
                    payload = validation.model_dump(mode="json")
                    if existing is None:
                        session.add(
                            DocumentValidationORM(
                                document_id=validation.document_id,
                                shipment_id=validation.shipment_id,
                                passed=validation.passed,
                                payload=payload,
                                validated_at=validation.validated_at,
                            )
                        )
                    else:
                        existing.passed = validation.passed
                        existing.payload = payload
                        existing.validated_at = validation.validated_at
                    try:
                        session.commit()
                        return validation
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed to save validation for '{validation.document_id}': {exc}"
                ) from exc
        raise ConcurrentUpdateError(
            f"Concurrent update conflict saving validation for '{validation.document_id}'."
        )

    def get_document_validation(self, document_id: str) -> DocumentValidationResult:
        """Retrieve validation result for document_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                res = self._document_validations_store.get(document_id)
                if res is None:
                    raise RecordNotFoundError(
                        f"Validation result not found for document: {document_id}"
                    )
                return res

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentValidationORM, document_id)
                if row is None:
                    raise RecordNotFoundError(
                        f"Validation result not found for document: {document_id}"
                    )
                return DocumentValidationResult(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve validation for '{document_id}': {exc}"
            ) from exc

    def save_document_requirements(
        self, requirements: ShipmentDocumentRequirementsRecord
    ) -> ShipmentDocumentRequirementsRecord:
        """Persist or update explicit expected-document checklist for a shipment."""
        if self.backend == "json":
            with self._json_lock:
                self._document_requirements_store[requirements.shipment_id] = requirements
                self._write_state_map("document_requirements", self._document_requirements_store)
                return requirements

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing = session.get(DocumentRequirementsORM, requirements.shipment_id)
                payload = requirements.model_dump(mode="json")
                if existing is None:
                    session.add(
                        DocumentRequirementsORM(
                            shipment_id=requirements.shipment_id,
                            payload=payload,
                            updated_at=requirements.updated_at,
                        )
                    )
                else:
                    existing.payload = payload
                    existing.updated_at = requirements.updated_at
                session.commit()
                return requirements
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save document requirements for '{requirements.shipment_id}': {exc}"
            ) from exc

    def get_document_requirements(
        self, shipment_id: str
    ) -> Optional[ShipmentDocumentRequirementsRecord]:
        """Retrieve configured document checklist for shipment_id, or None if not configured."""
        if self.backend == "json":
            with self._json_lock:
                return self._document_requirements_store.get(shipment_id)

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(DocumentRequirementsORM, shipment_id)
                if row is None:
                    return None
                return ShipmentDocumentRequirementsRecord(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve document requirements for '{shipment_id}': {exc}"
            ) from exc

    def save_document_review(
        self, review: DocumentReviewHistoryRecord
    ) -> DocumentReviewHistoryRecord:
        """Persist an immutable human review audit record."""
        if self.backend == "json":
            with self._json_lock:
                self._document_reviews_store[review.review_id] = review
                self._write_state_map("document_reviews", self._document_reviews_store)
                return review

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                session.add(
                    DocumentReviewORM(
                        review_id=review.review_id,
                        document_id=review.document_id,
                        shipment_id=review.shipment_id,
                        payload=review.model_dump(mode="json"),
                        reviewed_at=review.reviewed_at,
                    )
                )
                session.commit()
                return review
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save review '{review.review_id}': {exc}") from exc

    def list_document_reviews(self, document_id: str) -> List[DocumentReviewHistoryRecord]:
        """List chronological review audit records for document_id."""
        if self.backend == "json":
            with self._json_lock:
                items = [
                    r for r in self._document_reviews_store.values() if r.document_id == document_id
                ]
                items.sort(key=lambda r: r.reviewed_at)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(DocumentReviewORM)
                    .where(DocumentReviewORM.document_id == document_id)
                    .order_by(DocumentReviewORM.reviewed_at.asc())
                )
                rows = session.scalars(stmt).all()
                return [DocumentReviewHistoryRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list reviews for document '{document_id}': {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Stage 8: Blocker Agent Persistence Methods
    # ------------------------------------------------------------------

    @staticmethod
    def _merge_detected_blocker(
        existing: BlockerRecord,
        candidate: BlockerRecord,
        *,
        actor_id: str,
    ) -> Tuple[BlockerRecord, Literal["updated", "reopened", "skipped_dismissed"]]:
        """Apply duplicate-safe state merge preserving manual dismissals and reopening resolved blockers."""
        if existing.status == BlockerStatus.DISMISSED:
            return existing, "skipped_dismissed"

        common_updates = {
            "severity": candidate.severity,
            "risk_nature": candidate.risk_nature,
            "title": candidate.title,
            "description": candidate.description,
            "evidence": candidate.evidence,
            "recommended_action": candidate.recommended_action,
            "recommendation": candidate.recommendation,
            "responsible_stakeholder_role": (
                existing.responsible_stakeholder_role or candidate.responsible_stakeholder_role
            ),
            "responsible_user_id": existing.responsible_user_id or candidate.responsible_user_id,
            "updated_at": candidate.updated_at,
            "correlation_id": candidate.correlation_id,
        }

        if existing.status == BlockerStatus.RESOLVED:
            history = list(existing.status_history)
            history.append(
                BlockerStatusHistoryEntry(
                    from_status=BlockerStatus.RESOLVED,
                    to_status=BlockerStatus.REOPENED,
                    changed_by=actor_id,
                    reason="Blocker condition detected again during shipment analysis.",
                    changed_at=candidate.updated_at,
                )
            )
            reopened = existing.model_copy(
                update={
                    **common_updates,
                    "status": BlockerStatus.REOPENED,
                    "resolved_at": None,
                    "recurrence_count": existing.recurrence_count + 1,
                    "status_history": history,
                }
            )
            return reopened, "reopened"

        updated = existing.model_copy(update=common_updates)
        return updated, "updated"

    def upsert_detected_blocker(
        self,
        candidate_record: BlockerRecord,
        *,
        actor_id: str = "blocker_agent",
    ) -> Tuple[BlockerRecord, Literal["created", "updated", "reopened", "skipped_dismissed"]]:
        """Atomically insert or update a detected blocker keyed by (shipment_id, fingerprint)."""
        if self.backend == "json":
            with self._json_lock:
                existing: Optional[BlockerRecord] = None
                for item in self._blockers_store.values():
                    if (
                        item.shipment_id == candidate_record.shipment_id
                        and item.fingerprint == candidate_record.fingerprint
                    ):
                        existing = item
                        break
                if existing is None:
                    self._blockers_store[candidate_record.blocker_id] = candidate_record
                    self._write_state_map("blockers", self._blockers_store)
                    return candidate_record, "created"

                merged, outcome = self._merge_detected_blocker(
                    existing, candidate_record, actor_id=actor_id
                )
                if outcome != "skipped_dismissed":
                    self._blockers_store[merged.blocker_id] = merged
                    self._write_state_map("blockers", self._blockers_store)
                return merged, outcome

        assert self._session_factory is not None
        for _attempt in range(5):
            try:
                with self._session_factory() as session:
                    row = session.scalars(
                        select(BlockerORM).where(
                            BlockerORM.shipment_id == candidate_record.shipment_id,
                            BlockerORM.fingerprint == candidate_record.fingerprint,
                        )
                    ).first()
                    if row is None:
                        session.add(
                            BlockerORM(
                                blocker_id=candidate_record.blocker_id,
                                shipment_id=candidate_record.shipment_id,
                                fingerprint=candidate_record.fingerprint,
                                category=candidate_record.category.value,
                                severity=candidate_record.severity.value,
                                status=candidate_record.status.value,
                                source_type=candidate_record.source_type,
                                source_id=candidate_record.source_id,
                                version=1,
                                payload=candidate_record.model_dump(mode="json"),
                                detected_at=candidate_record.detected_at,
                                updated_at=candidate_record.updated_at,
                                resolved_at=candidate_record.resolved_at,
                            )
                        )
                        session.commit()
                        return candidate_record, "created"

                    existing = BlockerRecord(**row.payload)
                    merged, outcome = self._merge_detected_blocker(
                        existing, candidate_record, actor_id=actor_id
                    )
                    if outcome == "skipped_dismissed":
                        return existing, outcome

                    stmt = (
                        update(BlockerORM)
                        .where(
                            BlockerORM.blocker_id == row.blocker_id,
                            BlockerORM.version == row.version,
                        )
                        .values(
                            severity=merged.severity.value,
                            status=merged.status.value,
                            version=row.version + 1,
                            payload=merged.model_dump(mode="json"),
                            updated_at=merged.updated_at,
                            resolved_at=merged.resolved_at,
                        )
                    )
                    result = session.execute(stmt)
                    if result.rowcount != 1:
                        session.rollback()
                        continue
                    session.commit()
                    return merged, outcome
            except IntegrityError:
                continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed to upsert blocker '{candidate_record.blocker_id}': {exc}"
                ) from exc

        raise ConcurrentUpdateError(
            f"Concurrent update conflict while upserting blocker '{candidate_record.fingerprint}'."
        )

    def save_blocker(self, blocker: BlockerRecord) -> BlockerRecord:
        """Persist explicit lifecycle updates for an existing or new BlockerRecord."""
        if self.backend == "json":
            with self._json_lock:
                self._blockers_store[blocker.blocker_id] = blocker
                self._write_state_map("blockers", self._blockers_store)
                return blocker

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(BlockerORM, blocker.blocker_id)
                payload = blocker.model_dump(mode="json")
                if row is None:
                    session.add(
                        BlockerORM(
                            blocker_id=blocker.blocker_id,
                            shipment_id=blocker.shipment_id,
                            fingerprint=blocker.fingerprint,
                            category=blocker.category.value,
                            severity=blocker.severity.value,
                            status=blocker.status.value,
                            source_type=blocker.source_type,
                            source_id=blocker.source_id,
                            version=1,
                            payload=payload,
                            detected_at=blocker.detected_at,
                            updated_at=blocker.updated_at,
                            resolved_at=blocker.resolved_at,
                        )
                    )
                else:
                    row.severity = blocker.severity.value
                    row.status = blocker.status.value
                    row.version = row.version + 1
                    row.payload = payload
                    row.updated_at = blocker.updated_at
                    row.resolved_at = blocker.resolved_at
                session.commit()
                return blocker
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to save blocker '{blocker.blocker_id}': {exc}") from exc

    def get_blocker(self, blocker_id: str) -> BlockerRecord:
        """Retrieve a BlockerRecord by blocker_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                rec = self._blockers_store.get(blocker_id)
                if rec is None:
                    raise RecordNotFoundError(f"Blocker not found: {blocker_id}")
                return rec

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(BlockerORM, blocker_id)
                if row is None:
                    raise RecordNotFoundError(f"Blocker not found: {blocker_id}")
                return BlockerRecord(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve blocker '{blocker_id}': {exc}") from exc

    def list_blockers(
        self,
        shipment_id: Optional[str] = None,
        *,
        status: Optional[BlockerStatus] = None,
        severity: Optional[BlockerSeverity] = None,
        category: Optional[BlockerCategory] = None,
    ) -> List[BlockerRecord]:
        """List persisted BlockerRecords with optional shipment, status, severity, and category filters."""
        if self.backend == "json":
            with self._json_lock:
                items = list(self._blockers_store.values())
                if shipment_id is not None:
                    items = [b for b in items if b.shipment_id == shipment_id]
                if status is not None:
                    items = [b for b in items if b.status == status]
                if severity is not None:
                    items = [b for b in items if b.severity == severity]
                if category is not None:
                    items = [b for b in items if b.category == category]
                items.sort(key=lambda b: b.detected_at, reverse=True)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(BlockerORM).order_by(BlockerORM.detected_at.desc())
                if shipment_id is not None:
                    stmt = stmt.where(BlockerORM.shipment_id == shipment_id)
                if status is not None:
                    stmt = stmt.where(BlockerORM.status == status.value)
                if severity is not None:
                    stmt = stmt.where(BlockerORM.severity == severity.value)
                if category is not None:
                    stmt = stmt.where(BlockerORM.category == category.value)
                rows = session.scalars(stmt).all()
                return [BlockerRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list blockers: {exc}") from exc

    # ------------------------------------------------------------------
    # Stage 9.1: Update Agent & Notification Persistence Methods
    # ------------------------------------------------------------------

    def save_update_idempotent(
        self, update_record: ShipmentUpdate
    ) -> Tuple[ShipmentUpdate, bool]:
        """Persist a ShipmentUpdate or return the existing record matching idempotency_key."""
        if self.backend == "json":
            with self._json_lock:
                for existing in self._updates_store.values():
                    if existing.idempotency_key == update_record.idempotency_key:
                        return existing, False
                self._updates_store[update_record.update_id] = update_record
                self._write_state_map("updates", self._updates_store)
                return update_record, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing_row = session.scalars(
                    select(ShipmentUpdateORM).where(
                        ShipmentUpdateORM.idempotency_key == update_record.idempotency_key
                    )
                ).first()
                if existing_row is not None:
                    return ShipmentUpdate(**existing_row.payload), False
                try:
                    session.add(
                        ShipmentUpdateORM(
                            update_id=update_record.update_id,
                            shipment_id=update_record.shipment_id,
                            event_id=update_record.event_id,
                            update_category=update_record.update_category.value,
                            severity=update_record.severity.value,
                            idempotency_key=update_record.idempotency_key,
                            payload=update_record.model_dump(mode="json"),
                            created_at=update_record.created_at,
                        )
                    )
                    session.commit()
                    return update_record, True
                except IntegrityError:
                    session.rollback()
                    winner = session.scalars(
                        select(ShipmentUpdateORM).where(
                            ShipmentUpdateORM.idempotency_key == update_record.idempotency_key
                        )
                    ).first()
                    if winner is not None:
                        return ShipmentUpdate(**winner.payload), False
                    raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save shipment update '{update_record.update_id}': {exc}"
            ) from exc

    def get_update(self, update_id: str) -> ShipmentUpdate:
        """Retrieve a ShipmentUpdate by update_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                rec = self._updates_store.get(update_id)
                if rec is None:
                    raise RecordNotFoundError(f"Shipment update not found: {update_id}")
                return rec

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(ShipmentUpdateORM, update_id)
                if row is None:
                    raise RecordNotFoundError(f"Shipment update not found: {update_id}")
                return ShipmentUpdate(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to retrieve update '{update_id}': {exc}") from exc

    def list_updates(
        self,
        shipment_id: str,
        *,
        category: Optional[UpdateCategory] = None,
    ) -> List[ShipmentUpdate]:
        """List chronological ShipmentUpdates for shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                items = [
                    u for u in self._updates_store.values() if u.shipment_id == shipment_id
                ]
                if category is not None:
                    items = [u for u in items if u.update_category == category]
                items.sort(key=lambda u: u.created_at, reverse=True)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(ShipmentUpdateORM)
                    .where(ShipmentUpdateORM.shipment_id == shipment_id)
                    .order_by(ShipmentUpdateORM.created_at.desc())
                )
                if category is not None:
                    stmt = stmt.where(ShipmentUpdateORM.update_category == category.value)
                rows = session.scalars(stmt).all()
                return [ShipmentUpdate(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(f"Failed to list updates for '{shipment_id}': {exc}") from exc

    def save_notification_idempotent(
        self, notification: NotificationRecord
    ) -> Tuple[NotificationRecord, bool]:
        """Persist a NotificationRecord or return existing one matching idempotency_key."""
        if self.backend == "json":
            with self._json_lock:
                for existing in self._notifications_store.values():
                    if existing.idempotency_key == notification.idempotency_key:
                        return existing, False
                self._notifications_store[notification.notification_id] = notification
                self._write_state_map("notifications", self._notifications_store)
                return notification, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                existing_row = session.scalars(
                    select(NotificationORM).where(
                        NotificationORM.idempotency_key == notification.idempotency_key
                    )
                ).first()
                if existing_row is not None:
                    return NotificationRecord(**existing_row.payload), False
                try:
                    session.add(
                        NotificationORM(
                            notification_id=notification.notification_id,
                            update_id=notification.update_id,
                            shipment_id=notification.shipment_id,
                            event_id=notification.event_id,
                            recipient_user_id=notification.recipient_user_id,
                            recipient_role=notification.recipient_role.value,
                            channel=notification.channel.value,
                            status=notification.status.value,
                            is_read=notification.is_read,
                            idempotency_key=notification.idempotency_key,
                            version=1,
                            payload=notification.model_dump(mode="json"),
                            created_at=notification.created_at,
                            updated_at=notification.updated_at,
                        )
                    )
                    session.commit()
                    return notification, True
                except IntegrityError:
                    session.rollback()
                    winner = session.scalars(
                        select(NotificationORM).where(
                            NotificationORM.idempotency_key == notification.idempotency_key
                        )
                    ).first()
                    if winner is not None:
                        return NotificationRecord(**winner.payload), False
                    raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save notification '{notification.notification_id}': {exc}"
            ) from exc

    def update_notification(self, notification: NotificationRecord) -> NotificationRecord:
        """Persist state changes (read status, delivery status) on an existing NotificationRecord."""
        if self.backend == "json":
            with self._json_lock:
                if notification.notification_id not in self._notifications_store:
                    raise RecordNotFoundError(
                        f"Notification not found: {notification.notification_id}"
                    )
                self._notifications_store[notification.notification_id] = notification
                self._write_state_map("notifications", self._notifications_store)
                return notification

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(NotificationORM, notification.notification_id)
                if row is None:
                    raise RecordNotFoundError(
                        f"Notification not found: {notification.notification_id}"
                    )
                stmt = (
                    update(NotificationORM)
                    .where(
                        NotificationORM.notification_id == row.notification_id,
                        NotificationORM.version == row.version,
                    )
                    .values(
                        status=notification.status.value,
                        is_read=notification.is_read,
                        version=row.version + 1,
                        payload=notification.model_dump(mode="json"),
                        updated_at=notification.updated_at,
                    )
                )
                res = session.execute(stmt)
                if res.rowcount != 1:
                    session.rollback()
                    raise ConcurrentUpdateError(
                        f"Concurrent update on notification '{notification.notification_id}'."
                    )
                session.commit()
                return notification
        except (RecordNotFoundError, ConcurrentUpdateError):
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to update notification '{notification.notification_id}': {exc}"
            ) from exc

    def get_notification(self, notification_id: str) -> NotificationRecord:
        """Retrieve a NotificationRecord by notification_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                rec = self._notifications_store.get(notification_id)
                if rec is None:
                    raise RecordNotFoundError(f"Notification not found: {notification_id}")
                return rec

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(NotificationORM, notification_id)
                if row is None:
                    raise RecordNotFoundError(f"Notification not found: {notification_id}")
                return NotificationRecord(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve notification '{notification_id}': {exc}"
            ) from exc

    def list_notifications(
        self,
        shipment_id: str,
        *,
        recipient_user_id: Optional[str] = None,
        unread_only: bool = False,
    ) -> List[NotificationRecord]:
        """List NotificationRecords for shipment_id with optional recipient and unread filters."""
        if self.backend == "json":
            with self._json_lock:
                items = [
                    n for n in self._notifications_store.values() if n.shipment_id == shipment_id
                ]
                if recipient_user_id is not None:
                    items = [n for n in items if n.recipient_user_id == recipient_user_id]
                if unread_only:
                    items = [n for n in items if not n.is_read]
                items.sort(key=lambda n: n.created_at, reverse=True)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(NotificationORM)
                    .where(NotificationORM.shipment_id == shipment_id)
                    .order_by(NotificationORM.created_at.desc())
                )
                if recipient_user_id is not None:
                    stmt = stmt.where(NotificationORM.recipient_user_id == recipient_user_id)
                if unread_only:
                    stmt = stmt.where(NotificationORM.is_read.is_(False))
                rows = session.scalars(stmt).all()
                return [NotificationRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list notifications for '{shipment_id}': {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Stage 9.3a: Coordination state, atomic event dedup, & outbox store
    # ------------------------------------------------------------------

    def get_coordination_state(self, shipment_id: str) -> Optional[ShipmentCoordinationState]:
        """Retrieve ShipmentCoordinationState for shipment_id, or None if uninitialized."""
        if self.backend == "json":
            with self._json_lock:
                return self._coordination_states_store.get(shipment_id)

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(ShipmentCoordinationORM, shipment_id)
                if row is None:
                    return None
                return ShipmentCoordinationState(**row.payload)
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve coordination state for '{shipment_id}': {exc}"
            ) from exc

    def list_processed_coordinator_events(
        self, shipment_id: str
    ) -> List[CoordinatorProcessedEventRecord]:
        """List persisted CoordinatorProcessedEventRecord items for shipment_id."""
        if self.backend == "json":
            with self._json_lock:
                items = [
                    r
                    for r in self._coordinator_processed_store.values()
                    if r.shipment_id == shipment_id
                ]
                items.sort(key=lambda r: r.created_at)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = (
                    select(CoordinatorProcessedEventORM)
                    .where(CoordinatorProcessedEventORM.shipment_id == shipment_id)
                    .order_by(CoordinatorProcessedEventORM.created_at.asc())
                )
                rows = session.scalars(stmt).all()
                return [CoordinatorProcessedEventRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list coordinator processed events for '{shipment_id}': {exc}"
            ) from exc

    def apply_coordination_event_atomic(
        self,
        *,
        processed_event: CoordinatorProcessedEventRecord,
        state_builder: Callable[[Optional[ShipmentCoordinationState]], ShipmentCoordinationState],
    ) -> Tuple[ShipmentCoordinationState, bool]:
        """Atomically record CoordinatorProcessedEventRecord and update ShipmentCoordinationState.

        Returns `(state, applied_new)` where `applied_new=False` indicates `(shipment_id,
        consumer_idempotency_key)` was already committed (safe at-least-once no-op).
        """
        if self.backend == "json":
            dedup_key = f"{processed_event.shipment_id}:{processed_event.consumer_idempotency_key}"
            with self._json_lock:
                for rec in self._coordinator_processed_store.values():
                    if (
                        rec.shipment_id == processed_event.shipment_id
                        and rec.consumer_idempotency_key == processed_event.consumer_idempotency_key
                    ):
                        existing_state = self._coordination_states_store.get(
                            processed_event.shipment_id
                        )
                        if existing_state is None:
                            existing_state = state_builder(None)
                        return existing_state, False

                current = self._coordination_states_store.get(processed_event.shipment_id)
                built = state_builder(current)
                next_version = (current.version + 1) if current is not None else 1
                next_state = built.model_copy(
                    update={
                        "shipment_id": processed_event.shipment_id,
                        "version": next_version,
                    }
                )
                next_states = dict(self._coordination_states_store)
                next_states[processed_event.shipment_id] = next_state
                next_processed = dict(self._coordinator_processed_store)
                next_processed[dedup_key] = processed_event
                self._write_state_maps_atomic(
                    [
                        ("coordination_states", self._coordination_states_store, next_states),
                        (
                            "coordinator_processed_events",
                            self._coordinator_processed_store,
                            next_processed,
                        ),
                    ]
                )
                return next_state, True

        assert self._session_factory is not None
        for _attempt in range(8):
            try:
                with self._session_factory() as session:
                    dup = session.scalars(
                        select(CoordinatorProcessedEventORM).where(
                            CoordinatorProcessedEventORM.shipment_id
                            == processed_event.shipment_id,
                            CoordinatorProcessedEventORM.consumer_idempotency_key
                            == processed_event.consumer_idempotency_key,
                        )
                    ).first()
                    if dup is not None:
                        existing_row = session.get(
                            ShipmentCoordinationORM, processed_event.shipment_id
                        )
                        existing_state = (
                            ShipmentCoordinationState(**existing_row.payload)
                            if existing_row is not None
                            else state_builder(None)
                        )
                        return existing_state, False

                    row = session.get(ShipmentCoordinationORM, processed_event.shipment_id)
                    current = ShipmentCoordinationState(**row.payload) if row is not None else None
                    built = state_builder(current)
                    next_version = (current.version + 1) if current is not None else 1
                    next_state = built.model_copy(
                        update={
                            "shipment_id": processed_event.shipment_id,
                            "version": next_version,
                        }
                    )

                    try:
                        session.add(
                            CoordinatorProcessedEventORM(
                                record_id=processed_event.record_id,
                                shipment_id=processed_event.shipment_id,
                                event_id=processed_event.event_id,
                                consumer_idempotency_key=processed_event.consumer_idempotency_key,
                                payload=processed_event.model_dump(mode="json"),
                                created_at=processed_event.created_at,
                            )
                        )

                        if row is None:
                            session.add(
                                ShipmentCoordinationORM(
                                    shipment_id=next_state.shipment_id,
                                    coordination_phase=next_state.coordination_phase.value,
                                    version=next_state.version,
                                    payload=next_state.model_dump(mode="json"),
                                    created_at=next_state.created_at,
                                    updated_at=next_state.updated_at,
                                )
                            )
                        else:
                            stmt = (
                                update(ShipmentCoordinationORM)
                                .where(
                                    ShipmentCoordinationORM.shipment_id == next_state.shipment_id,
                                    ShipmentCoordinationORM.version == current.version,
                                )
                                .values(
                                    coordination_phase=next_state.coordination_phase.value,
                                    version=next_state.version,
                                    payload=next_state.model_dump(mode="json"),
                                    updated_at=next_state.updated_at,
                                )
                            )
                            res = session.execute(stmt)
                            if res.rowcount != 1:
                                session.rollback()
                                continue

                        session.commit()
                        return next_state, True
                    except IntegrityError:
                        session.rollback()
                        winner = session.scalars(
                            select(CoordinatorProcessedEventORM).where(
                                CoordinatorProcessedEventORM.shipment_id
                                == processed_event.shipment_id,
                                CoordinatorProcessedEventORM.consumer_idempotency_key
                                == processed_event.consumer_idempotency_key,
                            )
                        ).first()
                        if winner is not None:
                            existing_row = session.get(
                                ShipmentCoordinationORM, processed_event.shipment_id
                            )
                            existing_state = (
                                ShipmentCoordinationState(**existing_row.payload)
                                if existing_row is not None
                                else state_builder(None)
                            )
                            return existing_state, False
                        # Lost initial ShipmentCoordinationORM PK race; retry against committed row
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed atomic coordination event update for '{processed_event.shipment_id}': {exc}"
                ) from exc

        raise ConcurrentUpdateError(
            f"Concurrent update conflict on coordination state for '{processed_event.shipment_id}'."
        )

    def save_coordination_state_atomic(
        self,
        shipment_id: str,
        state_builder: Callable[[Optional[ShipmentCoordinationState]], ShipmentCoordinationState],
    ) -> ShipmentCoordinationState:
        """Atomically initialize or update ShipmentCoordinationState using optimistic version control."""
        if self.backend == "json":
            with self._json_lock:
                current = self._coordination_states_store.get(shipment_id)
                built = state_builder(current)
                next_version = (current.version + 1) if current is not None else 1
                next_state = built.model_copy(
                    update={"shipment_id": shipment_id, "version": next_version}
                )
                self._coordination_states_store[shipment_id] = next_state
                self._write_state_map("coordination_states", self._coordination_states_store)
                return next_state

        assert self._session_factory is not None
        for _attempt in range(5):
            try:
                with self._session_factory() as session:
                    row = session.get(ShipmentCoordinationORM, shipment_id)
                    current = ShipmentCoordinationState(**row.payload) if row is not None else None
                    built = state_builder(current)
                    next_version = (current.version + 1) if current is not None else 1
                    next_state = built.model_copy(
                        update={"shipment_id": shipment_id, "version": next_version}
                    )
                    if row is None:
                        try:
                            session.add(
                                ShipmentCoordinationORM(
                                    shipment_id=next_state.shipment_id,
                                    coordination_phase=next_state.coordination_phase.value,
                                    version=next_state.version,
                                    payload=next_state.model_dump(mode="json"),
                                    created_at=next_state.created_at,
                                    updated_at=next_state.updated_at,
                                )
                            )
                            session.commit()
                            return next_state
                        except IntegrityError:
                            session.rollback()
                            continue
                    stmt = (
                        update(ShipmentCoordinationORM)
                        .where(
                            ShipmentCoordinationORM.shipment_id == shipment_id,
                            ShipmentCoordinationORM.version == current.version,
                        )
                        .values(
                            coordination_phase=next_state.coordination_phase.value,
                            version=next_state.version,
                            payload=next_state.model_dump(mode="json"),
                            updated_at=next_state.updated_at,
                        )
                    )
                    res = session.execute(stmt)
                    if res.rowcount != 1:
                        session.rollback()
                        continue
                    session.commit()
                    return next_state
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed to save coordination state for '{shipment_id}': {exc}"
                ) from exc

        raise ConcurrentUpdateError(
            f"Concurrent update conflict saving coordination state for '{shipment_id}'."
        )

    @staticmethod
    def _add_outbox_if_missing_sql(
        session: Session, outbox: WorkflowEventOutboxRecord
    ) -> WorkflowEventOutboxRecord:
        existing = session.scalars(
            select(WorkflowOutboxORM).where(
                WorkflowOutboxORM.idempotency_key == outbox.idempotency_key
            )
        ).first()
        if existing is not None:
            return WorkflowEventOutboxRecord(**existing.payload)
        session.add(
            WorkflowOutboxORM(
                outbox_id=outbox.outbox_id,
                shipment_id=outbox.shipment_id,
                idempotency_key=outbox.idempotency_key,
                status=outbox.status.value,
                attempt_count=outbox.attempt_count,
                payload=outbox.model_dump(mode="json"),
                created_at=outbox.created_at,
                updated_at=outbox.updated_at,
            )
        )
        return outbox

    def save_plan_with_outbox(
        self,
        plan: LogisticsPlanResponse,
        *,
        activity: Optional[ActivityLogRecord] = None,
        outbox_record: Optional[WorkflowEventOutboxRecord] = None,
        outbox_records: Optional[Sequence[WorkflowEventOutboxRecord]] = None,
    ) -> LogisticsPlanResponse:
        """Persist LogisticsPlanResponse together with optional activity and outbox records atomically."""
        all_outbox: List[WorkflowEventOutboxRecord] = []
        if outbox_record is not None:
            all_outbox.append(outbox_record)
        if outbox_records:
            all_outbox.extend(outbox_records)

        if self.backend == "json":
            with self._json_lock:
                updates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
                next_plans = dict(self._plans_store)
                next_plans[plan.shipment_id] = plan
                updates.append(("plans", self._plans_store, next_plans))
                if activity is not None:
                    next_acts = dict(self._activities_store)
                    next_acts[activity.activity_id] = activity
                    updates.append(("activities", self._activities_store, next_acts))
                if all_outbox:
                    next_outbox = dict(self._outbox_store)
                    added_any = False
                    for obx in all_outbox:
                        if not any(
                            o.idempotency_key == obx.idempotency_key
                            for o in next_outbox.values()
                        ):
                            next_outbox[obx.outbox_id] = obx
                            added_any = True
                    if added_any:
                        updates.append(("workflow_outbox", self._outbox_store, next_outbox))
                self._write_state_maps_atomic(updates)
                return plan

        assert self._session_factory is not None
        for _attempt in range(5):
            try:
                with self._session_factory() as session:
                    try:
                        with session.no_autoflush:
                            existing = session.get(LogisticsPlanORM, plan.shipment_id)
                            payload = plan.model_dump(mode="json")
                            if existing is None:
                                session.add(
                                    LogisticsPlanORM(
                                        shipment_id=plan.shipment_id,
                                        exporter_id=plan.exporter_id,
                                        planning_status=plan.planning_status.value,
                                        payload=payload,
                                        generated_at=plan.generated_at,
                                    )
                                )
                            else:
                                existing.exporter_id = plan.exporter_id
                                existing.planning_status = plan.planning_status.value
                                existing.payload = payload
                                existing.generated_at = plan.generated_at
                            if activity is not None and session.get(ActivityLogORM, activity.activity_id) is None:
                                session.add(
                                    ActivityLogORM(
                                        activity_id=activity.activity_id,
                                        shipment_id=activity.shipment_id,
                                        actor_id=activity.actor_id,
                                        action=activity.action.value,
                                        related_record_id=activity.related_record_id,
                                        payload=activity.model_dump(mode="json"),
                                        timestamp=activity.timestamp,
                                    )
                                )
                            for obx in all_outbox:
                                self._add_outbox_if_missing_sql(session, obx)
                        session.commit()
                        return plan
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed atomic save for plan '{plan.shipment_id}': {exc}"
                ) from exc
        raise ConcurrentUpdateError(
            f"Concurrent conflict while atomically saving plan '{plan.shipment_id}'."
        )

    def save_collaboration_with_outbox(
        self,
        record: CollaborationRecord,
        *,
        activity: Optional[ActivityLogRecord] = None,
        outbox_record: Optional[WorkflowEventOutboxRecord] = None,
    ) -> CollaborationRecord:
        """Persist CollaborationRecord alongside optional activity and outbox record atomically."""
        if self.backend == "json":
            with self._json_lock:
                updates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
                next_colls = dict(self._collaborations_store)
                next_colls[record.collaboration_id] = record
                updates.append(("collaborations", self._collaborations_store, next_colls))
                if activity is not None:
                    next_acts = dict(self._activities_store)
                    next_acts[activity.activity_id] = activity
                    updates.append(("activities", self._activities_store, next_acts))
                if outbox_record is not None:
                    if not any(
                        o.idempotency_key == outbox_record.idempotency_key
                        for o in self._outbox_store.values()
                    ):
                        next_outbox = dict(self._outbox_store)
                        next_outbox[outbox_record.outbox_id] = outbox_record
                        updates.append(("workflow_outbox", self._outbox_store, next_outbox))
                self._write_state_maps_atomic(updates)
                return record

        assert self._session_factory is not None
        for _attempt in range(5):
            try:
                with self._session_factory() as session:
                    try:
                        with session.no_autoflush:
                            existing = session.get(CollaborationORM, record.collaboration_id)
                            payload = record.model_dump(mode="json")
                            if existing is None:
                                session.add(
                                    CollaborationORM(
                                        collaboration_id=record.collaboration_id,
                                        shipment_id=record.shipment_id,
                                        exporter_id=record.exporter_id,
                                        partner_id=record.partner_id,
                                        status=record.status.value,
                                        payload=payload,
                                        created_at=record.created_at,
                                        updated_at=record.updated_at,
                                    )
                                )
                            else:
                                existing.status = record.status.value
                                existing.payload = payload
                                existing.updated_at = record.updated_at
                            if activity is not None and session.get(ActivityLogORM, activity.activity_id) is None:
                                session.add(
                                    ActivityLogORM(
                                        activity_id=activity.activity_id,
                                        shipment_id=activity.shipment_id,
                                        actor_id=activity.actor_id,
                                        action=activity.action.value,
                                        related_record_id=activity.related_record_id,
                                        payload=activity.model_dump(mode="json"),
                                        timestamp=activity.timestamp,
                                    )
                                )
                            if outbox_record is not None:
                                self._add_outbox_if_missing_sql(session, outbox_record)
                        session.commit()
                        return record
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed atomic save for collaboration '{record.collaboration_id}': {exc}"
                ) from exc
        raise ConcurrentUpdateError(
            f"Concurrent conflict while atomically saving collaboration '{record.collaboration_id}'."
        )

    def save_task_idempotent_with_outbox(
        self,
        task: ShipmentTaskRecord,
        *,
        activity: Optional[ActivityLogRecord] = None,
        outbox_record: Optional[WorkflowEventOutboxRecord] = None,
    ) -> Tuple[ShipmentTaskRecord, bool]:
        """Atomically persist idempotent task, activity, and optional outbox record."""
        if not task.idempotency_key and outbox_record is None and activity is None:
            return self.save_task(task), True

        if self.backend == "json":
            with self._json_lock:
                if task.idempotency_key:
                    for existing in self._tasks_store.values():
                        if (
                            existing.shipment_id == task.shipment_id
                            and existing.idempotency_key == task.idempotency_key
                        ):
                            return existing, False
                updates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
                next_tasks = dict(self._tasks_store)
                next_tasks[task.task_id] = task
                updates.append(("tasks", self._tasks_store, next_tasks))
                if activity is not None:
                    next_acts = dict(self._activities_store)
                    next_acts[activity.activity_id] = activity
                    updates.append(("activities", self._activities_store, next_acts))
                if outbox_record is not None:
                    if not any(
                        o.idempotency_key == outbox_record.idempotency_key
                        for o in self._outbox_store.values()
                    ):
                        next_outbox = dict(self._outbox_store)
                        next_outbox[outbox_record.outbox_id] = outbox_record
                        updates.append(("workflow_outbox", self._outbox_store, next_outbox))
                self._write_state_maps_atomic(updates)
                return task, True

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                try:
                    with session.no_autoflush:
                        if task.idempotency_key:
                            row = session.scalars(
                                select(ShipmentTaskORM).where(
                                    ShipmentTaskORM.shipment_id == task.shipment_id,
                                    ShipmentTaskORM.idempotency_key == task.idempotency_key,
                                )
                            ).first()
                            if row is not None:
                                return ShipmentTaskRecord(**row.payload), False
                        session.add(
                            ShipmentTaskORM(
                                task_id=task.task_id,
                                shipment_id=task.shipment_id,
                                status=task.status.value,
                                assigned_to=task.assigned_to,
                                idempotency_key=task.idempotency_key,
                                payload=task.model_dump(mode="json"),
                                created_at=task.created_at,
                                updated_at=task.updated_at,
                            )
                        )

                        if activity is not None and session.get(ActivityLogORM, activity.activity_id) is None:
                            session.add(
                                ActivityLogORM(
                                    activity_id=activity.activity_id,
                                    shipment_id=activity.shipment_id,
                                    actor_id=activity.actor_id,
                                    action=activity.action.value,
                                    related_record_id=activity.related_record_id,
                                    payload=activity.model_dump(mode="json"),
                                    timestamp=activity.timestamp,
                                )
                            )
                        if outbox_record is not None:
                            self._add_outbox_if_missing_sql(session, outbox_record)
                    session.commit()
                    return task, True
                except IntegrityError:
                    session.rollback()
                    if task.idempotency_key:
                        winner = session.scalars(
                            select(ShipmentTaskORM).where(
                                ShipmentTaskORM.shipment_id == task.shipment_id,
                                ShipmentTaskORM.idempotency_key == task.idempotency_key,
                            )
                        ).first()
                        if winner is not None:
                            return ShipmentTaskRecord(**winner.payload), False
                    raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed atomic task save with outbox '{task.task_id}': {exc}"
            ) from exc

    def save_task_with_outbox(
        self,
        task: ShipmentTaskRecord,
        *,
        activity: Optional[ActivityLogRecord] = None,
        outbox_record: Optional[WorkflowEventOutboxRecord] = None,
    ) -> ShipmentTaskRecord:
        """Atomically update an existing ShipmentTaskRecord alongside optional activity and outbox."""
        if self.backend == "json":
            with self._json_lock:
                updates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
                next_tasks = dict(self._tasks_store)
                next_tasks[task.task_id] = task
                updates.append(("tasks", self._tasks_store, next_tasks))
                if activity is not None:
                    next_acts = dict(self._activities_store)
                    next_acts[activity.activity_id] = activity
                    updates.append(("activities", self._activities_store, next_acts))
                if outbox_record is not None:
                    if not any(
                        o.idempotency_key == outbox_record.idempotency_key
                        for o in self._outbox_store.values()
                    ):
                        next_outbox = dict(self._outbox_store)
                        next_outbox[outbox_record.outbox_id] = outbox_record
                        updates.append(("workflow_outbox", self._outbox_store, next_outbox))
                self._write_state_maps_atomic(updates)
                return task

        assert self._session_factory is not None
        for _attempt in range(5):
            try:
                with self._session_factory() as session:
                    try:
                        with session.no_autoflush:
                            existing = session.get(ShipmentTaskORM, task.task_id)
                            payload = task.model_dump(mode="json")
                            if existing is None:
                                session.add(
                                    ShipmentTaskORM(
                                        task_id=task.task_id,
                                        shipment_id=task.shipment_id,
                                        status=task.status.value,
                                        assigned_to=task.assigned_to,
                                        idempotency_key=task.idempotency_key,
                                        payload=payload,
                                        created_at=task.created_at,
                                        updated_at=task.updated_at,
                                    )
                                )
                            else:
                                existing.status = task.status.value
                                existing.assigned_to = task.assigned_to
                                existing.idempotency_key = task.idempotency_key
                                existing.payload = payload
                                existing.updated_at = task.updated_at
                            if activity is not None and session.get(ActivityLogORM, activity.activity_id) is None:
                                session.add(
                                    ActivityLogORM(
                                        activity_id=activity.activity_id,
                                        shipment_id=activity.shipment_id,
                                        actor_id=activity.actor_id,
                                        action=activity.action.value,
                                        related_record_id=activity.related_record_id,
                                        payload=activity.model_dump(mode="json"),
                                        timestamp=activity.timestamp,
                                    )
                                )
                            if outbox_record is not None:
                                self._add_outbox_if_missing_sql(session, outbox_record)
                        session.commit()
                        return task
                    except IntegrityError:
                        session.rollback()
                        continue
            except SQLAlchemyError as exc:
                raise DataLoaderError(
                    f"Failed atomic task update with outbox '{task.task_id}': {exc}"
                ) from exc
        raise ConcurrentUpdateError(
            f"Concurrent conflict while atomically updating task '{task.task_id}'."
        )

    def update_outbox_record(self, record: WorkflowEventOutboxRecord) -> WorkflowEventOutboxRecord:
        """Persist status transitions monotonically (PUBLISHED is terminal and irreversible)."""
        if self.backend == "json":
            with self._json_lock:
                existing = self._outbox_store.get(record.outbox_id)
                if existing is None:
                    raise RecordNotFoundError(f"Outbox record not found: {record.outbox_id}")
                if existing.status == OutboxStatus.PUBLISHED and record.status != OutboxStatus.PUBLISHED:
                    return existing
                self._outbox_store[record.outbox_id] = record
                self._write_state_map("workflow_outbox", self._outbox_store)
                return record

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(WorkflowOutboxORM, record.outbox_id)
                if row is None:
                    raise RecordNotFoundError(f"Outbox record not found: {record.outbox_id}")
                if row.status == OutboxStatus.PUBLISHED.value and record.status != OutboxStatus.PUBLISHED:
                    return WorkflowEventOutboxRecord(**row.payload)
                stmt = (
                    update(WorkflowOutboxORM)
                    .where(
                        WorkflowOutboxORM.outbox_id == record.outbox_id,
                        WorkflowOutboxORM.status != OutboxStatus.PUBLISHED.value,
                    )
                    .values(
                        status=record.status.value,
                        attempt_count=record.attempt_count,
                        payload=record.model_dump(mode="json"),
                        updated_at=record.updated_at,
                    )
                )
                res = session.execute(stmt)
                if res.rowcount != 1:
                    session.rollback()
                    refreshed = session.get(WorkflowOutboxORM, record.outbox_id)
                    if refreshed is not None and refreshed.status == OutboxStatus.PUBLISHED.value:
                        return WorkflowEventOutboxRecord(**refreshed.payload)
                    return record
                session.commit()
                return record
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to update outbox record '{record.outbox_id}': {exc}"
            ) from exc

    def get_outbox_record(self, outbox_id: str) -> WorkflowEventOutboxRecord:
        """Retrieve a WorkflowEventOutboxRecord by outbox_id or raise RecordNotFoundError."""
        if self.backend == "json":
            with self._json_lock:
                rec = self._outbox_store.get(outbox_id)
                if rec is None:
                    raise RecordNotFoundError(f"Outbox record not found: {outbox_id}")
                return rec

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                row = session.get(WorkflowOutboxORM, outbox_id)
                if row is None:
                    raise RecordNotFoundError(f"Outbox record not found: {outbox_id}")
                return WorkflowEventOutboxRecord(**row.payload)
        except RecordNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to retrieve outbox record '{outbox_id}': {exc}"
            ) from exc

    def list_outbox_records(
        self,
        *,
        shipment_id: Optional[str] = None,
        statuses: Optional[Sequence[OutboxStatus]] = None,
    ) -> List[WorkflowEventOutboxRecord]:
        """List WorkflowEventOutboxRecord rows filtered optionally by shipment_id and statuses."""
        allowed = {s.value for s in statuses} if statuses is not None else None
        if self.backend == "json":
            with self._json_lock:
                items = list(self._outbox_store.values())
                if shipment_id is not None:
                    items = [o for o in items if o.shipment_id == shipment_id]
                if allowed is not None:
                    items = [o for o in items if o.status.value in allowed]
                items.sort(key=lambda o: o.created_at)
                return items

        assert self._session_factory is not None
        try:
            with self._session_factory() as session:
                stmt = select(WorkflowOutboxORM).order_by(WorkflowOutboxORM.created_at.asc())
                if shipment_id is not None:
                    stmt = stmt.where(WorkflowOutboxORM.shipment_id == shipment_id)
                if allowed is not None:
                    stmt = stmt.where(WorkflowOutboxORM.status.in_(list(allowed)))
                rows = session.scalars(stmt).all()
                return [WorkflowEventOutboxRecord(**row.payload) for row in rows]
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to list outbox records: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Multi-Provider Ecosystem Relational ORM Persistence (Phase 2)
    # ------------------------------------------------------------------
    _ECOSYSTEM_COLLECTION_KEY_FIELDS: Dict[str, Tuple[str, Optional[str]]] = {
        "service_requests": ("request_id", "shipment_id"),
        "quotations": ("quotation_id", "shipment_id"),
        "warehouse_operations": ("operation_id", "shipment_id"),
        "air_bookings": ("air_booking_id", "shipment_id"),
        "ground_handling_operations": ("handling_id", "shipment_id"),
        "availability_checks": ("check_id", "shipment_id"),
        "carrier_bookings": ("booking_id", "shipment_id"),
        "vehicles": ("vehicle_id", "shipment_id"),
        "vehicle_tracking_events": ("event_id", "shipment_id"),
        "messages": ("message_id", "shipment_id"),
        "notifications": ("notification_id", "shipment_id"),
        "customs_clearances": ("clearance_id", "shipment_id"),
        "container_allocations": ("container_id", "shipment_id"),
    }

    @staticmethod
    def _empty_ecosystem_state_dict() -> Dict[str, List[Dict[str, Any]]]:
        return {
            "users": [],
            "providers": [],
            "shipments": [],
            "service_requests": [],
            "quotations": [],
            "documents": [],
            "warehouse_operations": [],
            "air_bookings": [],
            "ground_handling_operations": [],
            "availability_checks": [],
            "carrier_bookings": [],
            "vehicles": [],
            "vehicle_tracking_events": [],
            "messages": [],
            "notifications": [],
            "activity": [],
            "customs_clearances": [],
            "container_allocations": [],
            "shipment_tasks": [],
        }

    def load_ecosystem_state_dict(
        self,
        fallback_json_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Load persisted ecosystem entities from relational ORM tables.

        If all ecosystem tables are completely empty and a non-empty fallback JSON
        snapshot exists, performs a safe one-time non-destructive import into the
        database without modifying or deleting the JSON file.
        """
        if self._session_factory is None:
            raise DataLoaderError("Database session factory is not initialized for ecosystem persistence.")
        session_factory = self._session_factory
        try:
            with session_factory() as session:
                users = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemUserORM).order_by(EcosystemUserORM.sort_order.asc())
                    ).all()
                ]
                providers = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemProviderORM).order_by(EcosystemProviderORM.sort_order.asc())
                    ).all()
                ]
                shipments = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemShipmentORM).order_by(EcosystemShipmentORM.sort_order.asc())
                    ).all()
                ]
                documents = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemDocumentORM).order_by(EcosystemDocumentORM.sort_order.asc())
                    ).all()
                ]
                tasks = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemTaskORM).order_by(EcosystemTaskORM.sort_order.asc())
                    ).all()
                ]
                activity = [
                    dict(r.payload)
                    for r in session.scalars(
                        select(EcosystemActivityORM).order_by(EcosystemActivityORM.sort_order.asc())
                    ).all()
                ]
                other_rows = session.scalars(
                    select(EcosystemRecordORM).order_by(EcosystemRecordORM.sort_order.asc())
                ).all()

            has_any_db_rows = any(
                (users, providers, shipments, documents, tasks, activity, other_rows)
            )
            if not has_any_db_rows and fallback_json_path is not None and fallback_json_path.exists():
                try:
                    raw = json.loads(fallback_json_path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        has_json_content = any(
                            isinstance(raw.get(k), list) and len(raw.get(k)) > 0
                            for k in self._empty_ecosystem_state_dict()
                        )
                        if has_json_content:
                            normalized = self._empty_ecosystem_state_dict()
                            for k in normalized:
                                if isinstance(raw.get(k), list):
                                    normalized[k] = raw[k]
                            self.save_ecosystem_state_dict(normalized)
                            return normalized
                except Exception:
                    pass

            state = self._empty_ecosystem_state_dict()
            state["users"] = users
            state["providers"] = providers
            state["shipments"] = shipments
            state["documents"] = documents
            state["shipment_tasks"] = tasks
            state["activity"] = activity
            for row in other_rows:
                if row.entity_type in state:
                    state[row.entity_type].append(dict(row.payload))
            return state
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to load ecosystem state from database: {sanitize_db_error(exc)}"
            ) from exc

    def save_ecosystem_state_dict(self, state_dict: Dict[str, Any]) -> None:
        """Persist the full ecosystem state atomically to ORM tables."""
        if self._session_factory is None:
            raise DataLoaderError("Database session factory is not initialized for ecosystem persistence.")
        session_factory = self._session_factory
        now = datetime.now(timezone.utc)

        def _parse_dt(val: Any) -> datetime:
            if isinstance(val, datetime):
                return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
            if isinstance(val, str) and val.strip():
                try:
                    parsed = datetime.fromisoformat(val.replace("Z", "+00:00"))
                    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
                except ValueError:
                    pass
            return now

        try:
            with session_factory() as session:
                for model in (
                    EcosystemRecordORM,
                    EcosystemActivityORM,
                    EcosystemTaskORM,
                    EcosystemDocumentORM,
                    EcosystemShipmentORM,
                    EcosystemProviderORM,
                    EcosystemUserORM,
                ):
                    session.execute(sa_delete(model))

                for idx, item in enumerate(state_dict.get("users") or []):
                    session.add(
                        EcosystemUserORM(
                            user_id=str(item["user_id"]),
                            email=str(item["email"]).lower(),
                            role=str(item["role"]),
                            organization_name=str(item.get("company") or item.get("organization_name") or ""),
                            sort_order=idx,
                            payload=item,
                            updated_at=_parse_dt(item.get("created_at")),
                        )
                    )

                for idx, item in enumerate(state_dict.get("providers") or []):
                    session.add(
                        EcosystemProviderORM(
                            provider_id=str(item["provider_id"]),
                            user_id=str(item["user_id"]),
                            role=str(item["role"]),
                            category=str(item["category"]),
                            verification_status=str(item.get("verification_status") or "pending_verification"),
                            sort_order=idx,
                            payload=item,
                            updated_at=_parse_dt(item.get("created_at")),
                        )
                    )

                for idx, item in enumerate(state_dict.get("shipments") or []):
                    session.add(
                        EcosystemShipmentORM(
                            shipment_id=str(item["shipment_id"]),
                            exporter_user_id=str(item.get("exporter_id") or item.get("exporter_user_id") or ""),
                            transport_mode=str(item.get("transport_mode") or "SEA_FREIGHT"),
                            current_milestone=str(item.get("current_milestone") or ""),
                            sort_order=idx,
                            payload=item,
                            updated_at=_parse_dt(item.get("updated_at") or item.get("created_at")),
                        )
                    )

                for idx, item in enumerate(state_dict.get("documents") or []):
                    session.add(
                        EcosystemDocumentORM(
                            doc_id=str(item.get("document_id") or item.get("doc_id") or f"DOC-{idx}"),
                            shipment_id=str(item["shipment_id"]),
                            doc_type=str(item.get("document_type") or item.get("doc_type") or ""),
                            status=str(item["status"]),
                            uploaded_by_user_id=str(item["uploaded_by_user_id"]),
                            sort_order=idx,
                            payload=item,
                            updated_at=_parse_dt(item.get("uploaded_at")),
                        )
                    )

                for idx, item in enumerate(state_dict.get("shipment_tasks") or []):
                    session.add(
                        EcosystemTaskORM(
                            task_id=str(item["task_id"]),
                            shipment_id=str(item["shipment_id"]),
                            assigned_role=str(item.get("assigned_role") or ""),
                            status=str(item.get("status") or "PENDING"),
                            sort_order=idx,
                            payload=item,
                            updated_at=_parse_dt(item.get("updated_at") or item.get("created_at")),
                        )
                    )

                for idx, item in enumerate(state_dict.get("activity") or []):
                    session.add(
                        EcosystemActivityORM(
                            activity_id=str(item["activity_id"]),
                            shipment_id=str(item["shipment_id"]),
                            actor_user_id=str(item.get("actor_user_id") or ""),
                            sort_order=idx,
                            payload=item,
                            created_at=_parse_dt(item.get("created_at") or item.get("timestamp")),
                        )
                    )

                for entity_type, (id_key, ship_key) in self._ECOSYSTEM_COLLECTION_KEY_FIELDS.items():
                    for idx, item in enumerate(state_dict.get(entity_type) or []):
                        rec_id = str(item.get(id_key) or f"{entity_type}-{idx}")
                        ship_id = str(item[ship_key]) if ship_key and item.get(ship_key) else None
                        session.add(
                            EcosystemRecordORM(
                                row_id=f"{entity_type}:{rec_id}",
                                entity_type=entity_type,
                                record_id=rec_id,
                                shipment_id=ship_id,
                                sort_order=idx,
                                payload=item,
                                updated_at=_parse_dt(
                                    item.get("updated_at")
                                    or item.get("timestamp")
                                    or item.get("created_at")
                                ),
                            )
                        )

                session.commit()
        except SQLAlchemyError as exc:
            raise DataLoaderError(
                f"Failed to save ecosystem state to database: {sanitize_db_error(exc)}"
            ) from exc
