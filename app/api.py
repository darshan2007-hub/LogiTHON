"""FastAPI application exposing the LogiTHON Logistics Planning Agent."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from functools import lru_cache
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Query, Request, Response, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import __version__
from app.blocker_service import (
    BlockerService,
    BlockerValidationError,
    InvalidBlockerStateError,
)
from app.collaboration_service import (
    CollaborationService,
    CollaborationValidationError,
    DemoCollaborationNotAllowedError,
    DuplicateInvitationError,
    InvalidCollaborationStateError,
    UnauthorizedPartnerActionError,
)
from app.data_loader import (
    ConcurrentUpdateError,
    DataLoaderError,
    DeliveryAuthorizationError,
    LogisticsDataLoader,
    RecordNotFoundError,
)
from app.document_agent import DocumentQuarantinedError
from app.document_service import DocumentReviewStateError, DocumentService
from app.document_storage import (
    DocumentValidationError,
    OversizedDocumentError,
    StorageAccessError,
    safe_content_disposition_filename,
)
from app.event_delivery_service import DeliveryStateError, EventDeliveryService
from app.event_service import (
    DuplicateEventError,
    EventService,
    InvalidEventStateError,
    UnauthorizedAgentActionError,
)
from app.planning_agent import LogisticsPlanningAgent, PlanningAgentError
from app.route_recommender import InvalidPortReferenceError
from app.schemas import (
    ActivityListResponse,
    AgentEvent,
    AgentEventCreateRequest,
    AgentEventListResponse,
    AgentEventStatusUpdateRequest,
    AgentEventType,
    AgentName,
    BlockerAnalysisResponse,
    BlockerAssignRequest,
    BlockerCategory,
    BlockerListResponse,
    BlockerRecord,
    BlockerSeverity,
    BlockerStatus,
    BlockerStatusUpdateRequest,
    BlockerSummaryResponse,
    BlockerTaskCreateRequest,
    CollaborationInviteRequest,
    CollaborationRecord,
    CollaborationRespondRequest,
    CollaborationStatus,
    DeliveryClaimRequest,
    DeliveryStatus,
    DeliveryUpdateRequest,
    DocumentExtractionResult,
    DocumentListResponse,
    DocumentMetadata,
    DocumentProcessResponse,
    DocumentReviewRequest,
    DocumentValidationResult,
    EventDelivery,
    EventDeliveryListResponse,
    EventDeliveryStatus,
    LeaseRecoveryResponse,
    LogisticsPlanResponse,
    PartnerRecord,
    PartnerServiceType,
    PortRecord,
    PortType,
    RouteRecord,
    ShipmentCollaborationsResponse,
    ShipmentDocumentRequirementsRecord,
    ShipmentDocumentRequirementsRequest,
    ShipmentRequest,
    ShipmentTaskCreateRequest,
    ShipmentTaskRecord,
    ShipmentTasksListResponse,
    ShipmentTaskUpdateRequest,
)
from app.shipment_analyzer import ShipmentAnalysisError


class ErrorResponse(BaseModel):
    """Consistent JSON error envelope returned across all API error handlers."""

    model_config = ConfigDict(extra="forbid")

    error_code: str
    message: str
    details: Optional[Any] = None


class HealthResponse(BaseModel):
    """Service health and runtime configuration status."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str = "LogiTHON Logistics Planning Agent"
    version: str = __version__
    data_backend: str
    llm_enabled: bool


class PortsListResponse(BaseModel):
    """Structured response for GET /api/v1/ports."""

    model_config = ConfigDict(extra="forbid")

    count: int
    data_source: str
    records: List[PortRecord] = Field(default_factory=list)


class PartnersListResponse(BaseModel):
    """Structured response for GET /api/v1/partners with explicit demo/fictional status."""

    model_config = ConfigDict(extra="forbid")

    count: int
    data_source: str
    contains_fictional_demo_records: bool
    disclaimer: str
    records: List[PartnerRecord] = Field(default_factory=list)


class RoutesListResponse(BaseModel):
    """Structured response for GET /api/v1/routes with explicit verification/schedule status."""

    model_config = ConfigDict(extra="forbid")

    count: int
    data_source: str
    has_verified_schedules: bool
    disclaimer: str
    records: List[RouteRecord] = Field(default_factory=list)


@lru_cache(maxsize=1)
def get_data_loader() -> LogisticsDataLoader:
    """Singleton dependency returning the configured LogisticsDataLoader."""
    return LogisticsDataLoader()


def get_planning_agent(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
) -> LogisticsPlanningAgent:
    """Dependency constructing a LogisticsPlanningAgent with injected data_loader."""
    return LogisticsPlanningAgent(data_loader=data_loader, persist_plan=True)


def get_collaboration_service(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
) -> CollaborationService:
    """Dependency constructing a CollaborationService with injected data_loader."""
    return CollaborationService(data_loader=data_loader)


class UnauthenticatedAgentError(PermissionError):
    """Raised when an unauthenticated request attempts an agent-authenticated action."""


class UnauthorizedShipmentAccessError(PermissionError):
    """Raised when an authenticated actor lacks access to the target shipment or document."""


def get_event_delivery_service(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
) -> EventDeliveryService:
    """Dependency constructing an EventDeliveryService with injected data_loader."""
    return EventDeliveryService(data_loader=data_loader)


def get_event_service(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
    delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
) -> EventService:
    """Dependency constructing an EventService with injected data_loader and delivery_service."""
    return EventService(data_loader=data_loader, delivery_service=delivery_service)


def get_document_service(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
    event_service: EventService = Depends(get_event_service),
) -> DocumentService:
    """Dependency constructing a DocumentService with injected data_loader and event_service."""
    return DocumentService(data_loader=data_loader, event_service=event_service)


def get_blocker_service(
    data_loader: LogisticsDataLoader = Depends(get_data_loader),
    collaboration_service: CollaborationService = Depends(get_collaboration_service),
    event_service: EventService = Depends(get_event_service),
) -> BlockerService:
    """Dependency constructing a BlockerService with injected dependencies."""
    return BlockerService(
        data_loader=data_loader,
        collaboration_service=collaboration_service,
        event_service=event_service,
    )


def get_authenticated_source_agent(request: Request) -> Optional[AgentName]:
    """Derive authenticated agent identity from trusted backend context.

    - In production/staging, requires backend auth middleware (dependency override) or a valid
      INTERNAL_AGENT_AUTH_TOKEN + X-Authenticated-Agent header pair.
    - Development-only simulation (`X-Dev-Agent`) is disabled by default and is strictly
      ignored unless APP_ENV == 'development' AND ALLOW_DEV_AGENT_IMPERSONATION == 'true'.
    """
    internal_token = os.getenv("INTERNAL_AGENT_AUTH_TOKEN", "").strip()
    supplied_token = request.headers.get("X-Internal-Agent-Token", "").strip()
    if internal_token and supplied_token:
        if not hmac.compare_digest(supplied_token, internal_token):
            raise UnauthenticatedAgentError("Invalid internal agent authentication token.")
        agent_header = request.headers.get("X-Authenticated-Agent", "").strip()
        try:
            return AgentName(agent_header)
        except ValueError as exc:
            raise UnauthenticatedAgentError(
                f"Invalid X-Authenticated-Agent header '{agent_header}'."
            ) from exc

    app_env = os.getenv("APP_ENV", "development").strip().lower()
    allow_dev = os.getenv("ALLOW_DEV_AGENT_IMPERSONATION", "false").strip().lower() == "true"
    if app_env == "development" and allow_dev:
        dev_agent = request.headers.get("X-Dev-Agent", "").strip()
        if dev_agent:
            try:
                return AgentName(dev_agent)
            except ValueError as exc:
                raise UnauthenticatedAgentError(
                    f"Invalid X-Dev-Agent header '{dev_agent}'."
                ) from exc

    return None


def require_authenticated_agent(
    agent: Optional[AgentName] = Depends(get_authenticated_source_agent),
) -> AgentName:
    """Enforce that the caller has a verified agent identity."""
    if agent is None:
        raise UnauthenticatedAgentError(
            "Authentication required: unauthenticated requests cannot publish events or modify deliveries."
        )
    return agent


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_signed_user_token(
    user_id: str,
    *,
    role: str = "exporter",
    secret: Optional[str] = None,
    ttl_seconds: int = 3600,
) -> str:
    """Create an HMAC-SHA256 signed end-user bearer token (separate from internal agent auth)."""
    signing_secret = (secret if secret is not None else os.getenv("USER_AUTH_SECRET", "")).strip()
    if not signing_secret:
        raise ValueError("USER_AUTH_SECRET is required to sign end-user authentication tokens.")
    clean_user = user_id.strip()
    if not clean_user:
        raise ValueError("user_id cannot be empty.")

    header_b64 = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = {
        "sub": clean_user,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + int(ttl_seconds),
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def verify_signed_user_token(
    token: str,
    *,
    secret: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify an HMAC-SHA256 signed end-user bearer token and return claims."""
    signing_secret = (secret if secret is not None else os.getenv("USER_AUTH_SECRET", "")).strip()
    if not signing_secret:
        raise UnauthenticatedAgentError("End-user bearer token authentication is not configured.")

    parts = token.strip().split(".")
    if len(parts) != 3:
        raise UnauthenticatedAgentError("Malformed user authentication token.")

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        supplied_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise UnauthenticatedAgentError("Invalid user authentication token encoding.") from exc

    if not hmac.compare_digest(supplied_sig, expected_sig):
        raise UnauthenticatedAgentError("Invalid user authentication token signature.")

    sub = str(payload.get("sub", "")).strip()
    exp = payload.get("exp")
    if not sub:
        raise UnauthenticatedAgentError("User token missing subject ('sub').")
    if not isinstance(exp, (int, float)) or int(exp) < int(time.time()):
        raise UnauthenticatedAgentError("User authentication token has expired.")
    return payload


def get_authenticated_shipment_actor(request: Request) -> Optional[str]:
    """Derive authenticated exporter/partner or internal agent identity cleanly separated.

    1. End-user authentication (browser / API clients):
       Uses trusted server-side auth dependency override OR `Authorization: Bearer <signed token>`
       verified against `USER_AUTH_SECRET`. Client-controlled `X-Authenticated-Actor` is NEVER
       trusted; any mismatched `X-Authenticated-Actor` spoofing attempt is rejected (403).
    2. Internal service-to-service agent authentication:
       Uses `INTERNAL_AGENT_AUTH_TOKEN` + `X-Authenticated-Agent` (must be a valid `AgentName`
       enum). Internal tokens are never valid for end-user `X-Authenticated-Actor` spoofing.
    3. Development simulation (`X-Dev-Actor`):
       Disabled unless APP_ENV == 'development' AND ALLOW_DEV_USER_IMPERSONATION == 'true'.
    """
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header:
        if not auth_header.lower().startswith("bearer "):
            raise UnauthenticatedAgentError("Authorization header must use Bearer scheme.")
        token = auth_header[7:].strip()
        claims = verify_signed_user_token(token)
        verified_user = str(claims["sub"]).strip()
        # Explicitly reject attempts to spoof another exporter via X-Authenticated-Actor
        claimed_actor = request.headers.get("X-Authenticated-Actor", "").strip()
        if claimed_actor and claimed_actor != verified_user:
            raise UnauthorizedShipmentAccessError(
                "Actor impersonation rejected: client header conflicts with authenticated user identity."
            )
        return verified_user

    internal_token = os.getenv("INTERNAL_AGENT_AUTH_TOKEN", "").strip()
    supplied_token = request.headers.get("X-Internal-Agent-Token", "").strip()
    if internal_token and supplied_token:
        if not hmac.compare_digest(supplied_token, internal_token):
            raise UnauthenticatedAgentError("Invalid internal agent authentication token.")
        agent_header = request.headers.get("X-Authenticated-Agent", "").strip()
        if not agent_header:
            raise UnauthenticatedAgentError(
                "Internal service calls require X-Authenticated-Agent; end-users must use Bearer authentication."
            )
        try:
            agent = AgentName(agent_header)
        except ValueError as exc:
            raise UnauthenticatedAgentError(
                f"Invalid X-Authenticated-Agent header '{agent_header}'."
            ) from exc
        return agent.value

    app_env = os.getenv("APP_ENV", "development").strip().lower()
    allow_dev_user = os.getenv("ALLOW_DEV_USER_IMPERSONATION", "false").strip().lower() == "true"
    if app_env == "development" and allow_dev_user:
        dev_actor = request.headers.get("X-Dev-Actor", "").strip()
        if dev_actor:
            return dev_actor

    return None


def require_authenticated_shipment_actor(
    actor_id: Optional[str] = Depends(get_authenticated_shipment_actor),
) -> str:
    """Require an authenticated actor for shipment document operations."""
    if not actor_id:
        raise UnauthenticatedAgentError(
            "Authentication required for shipment document operations."
        )
    return actor_id


def _authorize_shipment_access(
    actor_id: str,
    shipment_id: str,
    data_loader: LogisticsDataLoader,
) -> None:
    """Verify actor_id is the shipment exporter, an active partner, or an internal agent."""
    plan = data_loader.get_plan(shipment_id)
    if plan is None:
        raise RecordNotFoundError(
            f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
        )

    if actor_id in {agent.value for agent in AgentName}:
        return
    if plan.exporter_id == actor_id:
        return

    collabs = data_loader.list_collaborations(shipment_id=shipment_id)
    if any(
        c.partner_id == actor_id
        and c.status == CollaborationStatus.ACCEPTED
        for c in collabs
    ):
        return

    raise UnauthorizedShipmentAccessError(
        f"Actor '{actor_id}' is not authorized to access documents for shipment '{shipment_id}'."
    )


def _parse_cors_origins() -> List[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:3000"]


def _summarize_source(sources: List[str]) -> str:
    unique = set(sources)
    if not unique or unique == {"demo"}:
        return "demo"
    if unique == {"verified"}:
        return "verified"
    return "mixed"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="LogiTHON – Logistics Planning Agent API",
        description=(
            "Advisory logistics planning service for first-time exporters: shipment analysis, "
            "port/route recommendations, and partner discovery without fabricated schedules or auto-booking."
        ),
        version=__version__,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["*"],
    )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Invalid request payload or query parameters.",
            details=jsonable_encoder(exc.errors()),
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(ShipmentAnalysisError)
    async def shipment_analysis_exception_handler(
        request: Request, exc: ShipmentAnalysisError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="SHIPMENT_ANALYSIS_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(InvalidPortReferenceError)
    async def invalid_port_exception_handler(
        request: Request, exc: InvalidPortReferenceError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_PORT_REFERENCE",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(RecordNotFoundError)
    async def record_not_found_exception_handler(
        request: Request, exc: RecordNotFoundError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="RECORD_NOT_FOUND",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(CollaborationValidationError)
    async def collaboration_validation_exception_handler(
        request: Request, exc: CollaborationValidationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="COLLABORATION_VALIDATION_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DemoCollaborationNotAllowedError)
    async def demo_collab_forbidden_handler(
        request: Request, exc: DemoCollaborationNotAllowedError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DEMO_COLLABORATION_FORBIDDEN",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(UnauthorizedPartnerActionError)
    async def unauthorized_partner_handler(
        request: Request, exc: UnauthorizedPartnerActionError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="UNAUTHORIZED_PARTNER",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DuplicateInvitationError)
    async def duplicate_invitation_handler(
        request: Request, exc: DuplicateInvitationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DUPLICATE_INVITATION",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(InvalidCollaborationStateError)
    async def invalid_collab_state_handler(
        request: Request, exc: InvalidCollaborationStateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_STATE_TRANSITION",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DuplicateEventError)
    async def duplicate_event_handler(
        request: Request, exc: DuplicateEventError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DUPLICATE_EVENT_IDEMPOTENCY_KEY",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(InvalidEventStateError)
    async def invalid_event_state_handler(
        request: Request, exc: InvalidEventStateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_EVENT_STATE_TRANSITION",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(UnauthenticatedAgentError)
    async def unauthenticated_agent_handler(
        request: Request, exc: UnauthenticatedAgentError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="UNAUTHENTICATED_AGENT",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(UnauthorizedAgentActionError)
    async def unauthorized_agent_action_handler(
        request: Request, exc: UnauthorizedAgentActionError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="UNAUTHORIZED_AGENT_ACTION",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DeliveryAuthorizationError)
    async def delivery_auth_error_handler(
        request: Request, exc: DeliveryAuthorizationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="UNAUTHORIZED_DELIVERY_ACCESS",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DeliveryStateError)
    async def delivery_state_error_handler(
        request: Request, exc: DeliveryStateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_DELIVERY_STATE",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(ConcurrentUpdateError)
    async def concurrent_update_error_handler(
        request: Request, exc: ConcurrentUpdateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="CONCURRENT_UPDATE_CONFLICT",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(UnauthorizedShipmentAccessError)
    async def unauthorized_shipment_access_handler(
        request: Request, exc: UnauthorizedShipmentAccessError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="UNAUTHORIZED_SHIPMENT_ACCESS",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DocumentQuarantinedError)
    async def document_quarantined_handler(
        request: Request, exc: DocumentQuarantinedError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DOCUMENT_QUARANTINED",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(InvalidBlockerStateError)
    async def invalid_blocker_state_handler(
        request: Request, exc: InvalidBlockerStateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_BLOCKER_STATE_TRANSITION",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(BlockerValidationError)
    async def blocker_validation_handler(
        request: Request, exc: BlockerValidationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="BLOCKER_VALIDATION_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(OversizedDocumentError)
    async def oversized_document_handler(
        request: Request, exc: OversizedDocumentError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DOCUMENT_TOO_LARGE",
            message=str(exc),
        )
        return JSONResponse(
            status_code=413,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DocumentValidationError)
    async def document_validation_handler(
        request: Request, exc: DocumentValidationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_DOCUMENT_UPLOAD",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DocumentReviewStateError)
    async def document_review_state_handler(
        request: Request, exc: DocumentReviewStateError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="INVALID_DOCUMENT_REVIEW",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(StorageAccessError)
    async def storage_access_error_handler(
        request: Request, exc: StorageAccessError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DOCUMENT_STORAGE_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(DataLoaderError)
    async def data_loader_exception_handler(
        request: Request, exc: DataLoaderError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="DATA_BACKEND_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(PlanningAgentError)
    async def planning_agent_exception_handler(
        request: Request, exc: PlanningAgentError
    ) -> JSONResponse:
        body = ErrorResponse(
            error_code="PLANNING_AGENT_ERROR",
            message=str(exc),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        body = ErrorResponse(
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred while processing the request.",
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(mode="json"),
        )

    @application.get(
        "/api/v1/health",
        response_model=HealthResponse,
        tags=["System"],
        summary="Check service health and runtime configuration",
    )
    def health_check(
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
    ) -> HealthResponse:
        llm_enabled = os.getenv("LLM_ENABLED", "false").strip().lower() == "true"
        return HealthResponse(
            status="ok",
            version=__version__,
            data_backend=data_loader.backend,
            llm_enabled=llm_enabled,
        )

    @application.post(
        "/api/v1/planning/generate",
        response_model=LogisticsPlanResponse,
        tags=["Planning"],
        summary="Generate a complete advisory logistics plan for a shipment",
        responses={
            400: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
            500: {"model": ErrorResponse},
            503: {"model": ErrorResponse},
        },
    )
    def generate_planning_recommendations(
        payload: ShipmentRequest,
        agent: LogisticsPlanningAgent = Depends(get_planning_agent),
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> LogisticsPlanResponse:
        plan = agent.generate_plan(payload)
        collab_service.record_plan_generated(plan)
        return plan

    @application.post(
        "/api/v1/planning/collaborations/invite",
        response_model=CollaborationRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["Collaborations"],
        summary="Invite a logistics partner to collaborate on a shipment (status='invited')",
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def invite_partner(
        payload: CollaborationInviteRequest,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> CollaborationRecord:
        return collab_service.invite_partner(payload)

    @application.post(
        "/api/v1/planning/collaborations/respond",
        response_model=CollaborationRecord,
        tags=["Collaborations"],
        summary="Record a partner's acceptance or rejection for a pending invitation",
        responses={
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def respond_to_collaboration(
        payload: CollaborationRespondRequest,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> CollaborationRecord:
        return collab_service.respond_to_invitation(payload)

    @application.get(
        "/api/v1/planning/{shipment_id}/collaborations",
        response_model=ShipmentCollaborationsResponse,
        tags=["Collaborations"],
        summary="Retrieve all collaboration invitations and responses for a shipment",
        responses={404: {"model": ErrorResponse}},
    )
    def get_shipment_collaborations(
        shipment_id: str,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> ShipmentCollaborationsResponse:
        return collab_service.list_shipment_collaborations(shipment_id)

    @application.get(
        "/api/v1/planning/{shipment_id}/activities",
        response_model=ActivityListResponse,
        tags=["Activities"],
        summary="Retrieve stored chronological activity history for a shipment",
        responses={404: {"model": ErrorResponse}},
    )
    def get_shipment_activities(
        shipment_id: str,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> ActivityListResponse:
        return collab_service.list_shipment_activities(shipment_id)

    @application.post(
        "/api/v1/planning/{shipment_id}/tasks",
        response_model=ShipmentTaskRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["Tasks"],
        summary="Create a preparation task linked to a shipment",
        responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    )
    def create_shipment_task(
        shipment_id: str,
        payload: ShipmentTaskCreateRequest,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> ShipmentTaskRecord:
        return collab_service.create_task(shipment_id, payload)

    @application.get(
        "/api/v1/planning/{shipment_id}/tasks",
        response_model=ShipmentTasksListResponse,
        tags=["Tasks"],
        summary="List all tasks for a shipment",
        responses={404: {"model": ErrorResponse}},
    )
    def list_shipment_tasks(
        shipment_id: str,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> ShipmentTasksListResponse:
        return collab_service.list_tasks(shipment_id)

    @application.patch(
        "/api/v1/planning/{shipment_id}/tasks/{task_id}",
        response_model=ShipmentTaskRecord,
        tags=["Tasks"],
        summary="Update status or details of an existing shipment task",
        responses={
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def update_shipment_task(
        shipment_id: str,
        task_id: str,
        payload: ShipmentTaskUpdateRequest,
        collab_service: CollaborationService = Depends(get_collaboration_service),
    ) -> ShipmentTaskRecord:
        return collab_service.update_task(shipment_id, task_id, payload)

    @application.post(
        "/api/v1/events",
        response_model=AgentEvent,
        status_code=status.HTTP_201_CREATED,
        tags=["Events"],
        summary="Publish a validated, idempotent inter-agent event (requires agent auth)",
        responses={
            200: {"model": AgentEvent, "description": "Idempotent replay of existing event"},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def publish_agent_event(
        payload: AgentEventCreateRequest,
        response: Response,
        event_service: EventService = Depends(get_event_service),
        authenticated_source_agent: AgentName = Depends(require_authenticated_agent),
    ) -> AgentEvent:
        event, created_new = event_service.publish_event_with_status(
            payload,
            authenticated_source_agent=authenticated_source_agent,
        )
        if not created_new:
            response.status_code = status.HTTP_200_OK
        return event

    @application.get(
        "/api/v1/events/{event_id}",
        response_model=AgentEvent,
        tags=["Events"],
        summary="Retrieve a single persisted event by event_id",
        responses={404: {"model": ErrorResponse}},
    )
    def get_agent_event(
        event_id: str,
        event_service: EventService = Depends(get_event_service),
    ) -> AgentEvent:
        return event_service.get_event(event_id)

    @application.get(
        "/api/v1/shipments/{shipment_id}/events",
        response_model=AgentEventListResponse,
        tags=["Events"],
        summary="List chronological events associated with a shipment",
        responses={404: {"model": ErrorResponse}},
    )
    def list_shipment_events(
        shipment_id: str,
        event_type: Optional[AgentEventType] = Query(default=None),
        delivery_status: Optional[EventDeliveryStatus] = Query(default=None),
        event_service: EventService = Depends(get_event_service),
    ) -> AgentEventListResponse:
        events = event_service.list_events(
            shipment_id=shipment_id,
            event_type=event_type,
            delivery_status=delivery_status,
            validate_shipment=True,
        )
        return AgentEventListResponse(
            count=len(events),
            shipment_id=shipment_id,
            events=events,
        )

    @application.get(
        "/api/v1/agents/{agent_name}/events",
        response_model=AgentEventListResponse,
        tags=["Events"],
        summary="List targeted and broadcast events for a specific agent",
        responses={422: {"model": ErrorResponse}},
    )
    def list_agent_events(
        agent_name: AgentName,
        include_broadcast: bool = Query(default=True),
        shipment_id: Optional[str] = Query(default=None),
        delivery_status: Optional[EventDeliveryStatus] = Query(default=None),
        event_service: EventService = Depends(get_event_service),
    ) -> AgentEventListResponse:
        events = event_service.list_events_for_agent(
            agent_name=agent_name,
            include_broadcast=include_broadcast,
            shipment_id=shipment_id,
            delivery_status=delivery_status,
        )
        return AgentEventListResponse(
            count=len(events),
            shipment_id=shipment_id,
            agent_name=agent_name,
            events=events,
        )

    @application.patch(
        "/api/v1/events/{event_id}/status",
        response_model=AgentEvent,
        deprecated=True,
        tags=["Events"],
        summary="Legacy global event status update (prefer PATCH /api/v1/deliveries/{delivery_id})",
        responses={
            401: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def update_agent_event_status(
        event_id: str,
        payload: AgentEventStatusUpdateRequest,
        event_service: EventService = Depends(get_event_service),
        _acting_agent: AgentName = Depends(require_authenticated_agent),
    ) -> AgentEvent:
        if payload.delivery_status == "delivered":
            return event_service.mark_event_delivered(event_id)
        if payload.delivery_status == "processed":
            return event_service.mark_event_processed(event_id)
        assert payload.error_detail is not None
        return event_service.mark_event_failed(event_id, payload.error_detail)

    @application.get(
        "/api/v1/events/{event_id}/deliveries",
        response_model=EventDeliveryListResponse,
        tags=["Deliveries"],
        summary="List independent per-recipient delivery records for an event",
        responses={404: {"model": ErrorResponse}},
    )
    def list_event_deliveries(
        event_id: str,
        delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
    ) -> EventDeliveryListResponse:
        deliveries = delivery_service.list_deliveries_for_event(event_id)
        return EventDeliveryListResponse(
            count=len(deliveries),
            event_id=event_id,
            deliveries=deliveries,
        )

    @application.get(
        "/api/v1/agents/{agent_name}/deliveries",
        response_model=EventDeliveryListResponse,
        tags=["Deliveries"],
        summary="List deliveries assigned to the authenticated agent",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    def list_agent_deliveries(
        agent_name: AgentName,
        pending_only: bool = Query(default=False),
        delivery_status: Optional[DeliveryStatus] = Query(default=None),
        acting_agent: AgentName = Depends(require_authenticated_agent),
        delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
    ) -> EventDeliveryListResponse:
        if acting_agent != agent_name:
            raise UnauthorizedAgentActionError(
                f"Agent '{acting_agent.value}' cannot inspect deliveries for '{agent_name.value}'."
            )
        deliveries = delivery_service.list_deliveries_for_agent(
            agent_name=agent_name,
            delivery_status=delivery_status,
            pending_only=pending_only,
        )
        return EventDeliveryListResponse(
            count=len(deliveries),
            agent_name=agent_name,
            deliveries=deliveries,
        )

    @application.post(
        "/api/v1/deliveries/{delivery_id}/claim",
        response_model=EventDelivery,
        tags=["Deliveries"],
        summary="Atomically claim an event delivery with a processing lease",
        responses={
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
        },
    )
    def claim_agent_delivery(
        delivery_id: str,
        payload: Optional[DeliveryClaimRequest] = None,
        acting_agent: AgentName = Depends(require_authenticated_agent),
        delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
    ) -> EventDelivery:
        req = payload or DeliveryClaimRequest()
        return delivery_service.claim_delivery(
            delivery_id=delivery_id,
            acting_agent=acting_agent,
            worker_id=req.worker_id,
            lease_seconds=req.lease_seconds,
        )

    @application.patch(
        "/api/v1/deliveries/{delivery_id}",
        response_model=EventDelivery,
        tags=["Deliveries"],
        summary="Mark a claimed delivery as processed or failed (retryable or terminal)",
        responses={
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
        },
    )
    def update_agent_delivery(
        delivery_id: str,
        payload: DeliveryUpdateRequest,
        acting_agent: AgentName = Depends(require_authenticated_agent),
        delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
    ) -> EventDelivery:
        if payload.status == "processed":
            return delivery_service.mark_delivery_processed(
                delivery_id=delivery_id,
                acting_agent=acting_agent,
            )
        assert payload.error_detail is not None
        return delivery_service.mark_delivery_failed(
            delivery_id=delivery_id,
            acting_agent=acting_agent,
            error_detail=payload.error_detail,
            retryable=payload.retryable,
        )

    @application.post(
        "/api/v1/deliveries/recover-leases",
        response_model=LeaseRecoveryResponse,
        tags=["Deliveries"],
        summary="Recover expired processing leases for retry or mark max-attempts failed",
        responses={401: {"model": ErrorResponse}},
    )
    def recover_delivery_leases(
        _acting_agent: AgentName = Depends(require_authenticated_agent),
        delivery_service: EventDeliveryService = Depends(get_event_delivery_service),
    ) -> LeaseRecoveryResponse:
        return delivery_service.recover_expired_leases()

    @application.post(
        "/api/v1/shipments/{shipment_id}/documents",
        response_model=DocumentMetadata,
        status_code=status.HTTP_201_CREATED,
        tags=["Documents"],
        summary="Upload a shipment document (validates extension, MIME, and file signature)",
        responses={
            400: {"model": ErrorResponse},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            413: {"model": ErrorResponse},
        },
    )
    async def upload_shipment_document(
        shipment_id: str,
        file: UploadFile = File(...),
        auto_process: bool = Query(default=False),
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentMetadata:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        max_allowed = doc_service.storage_config.max_bytes
        chunks: List[bytes] = []
        total_read = 0
        while True:
            chunk = await file.read(65536)
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > max_allowed:
                raise OversizedDocumentError(
                    f"Uploaded file exceeds max allowed size ({doc_service.storage_config.max_document_size_mb:g} MB)."
                )
            chunks.append(chunk)
        raw_bytes = b"".join(chunks)
        metadata, _ = doc_service.upload_document(
            shipment_id=shipment_id,
            filename=file.filename,
            content_type=file.content_type,
            data=raw_bytes,
            uploaded_by=actor_id,
            auto_process=auto_process,
        )
        return metadata

    @application.get(
        "/api/v1/shipments/{shipment_id}/documents",
        response_model=DocumentListResponse,
        tags=["Documents"],
        summary="List documents uploaded for a shipment",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def list_shipment_documents(
        shipment_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentListResponse:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return doc_service.list_shipment_documents(shipment_id)

    @application.get(
        "/api/v1/documents/{document_id}",
        response_model=DocumentMetadata,
        tags=["Documents"],
        summary="Retrieve document metadata and processing status",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_document_metadata(
        document_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentMetadata:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        return doc

    @application.get(
        "/api/v1/documents/{document_id}/extraction",
        response_model=DocumentExtractionResult,
        tags=["Documents"],
        summary="Retrieve extracted document fields and source evidence",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_document_extraction(
        document_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentExtractionResult:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        return doc_service.get_extraction(document_id)

    @application.get(
        "/api/v1/documents/{document_id}/validation",
        response_model=DocumentValidationResult,
        tags=["Documents"],
        summary="Retrieve document validation results and field evidence",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_document_validation(
        document_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentValidationResult:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        return doc_service.get_validation(document_id)

    @application.post(
        "/api/v1/documents/{document_id}/process",
        response_model=DocumentProcessResponse,
        tags=["Documents"],
        summary="Trigger or safely retry Document Agent processing",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def process_shipment_document(
        document_id: str,
        force_reprocess: bool = Query(default=False),
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentProcessResponse:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        return doc_service.process_document(document_id, force_reprocess=force_reprocess)

    @application.get(
        "/api/v1/documents/{document_id}/download",
        tags=["Documents"],
        summary="Securely download the original uploaded file after authorization",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def download_shipment_document(
        document_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> Response:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        metadata, raw_bytes = doc_service.download_document(document_id)
        ascii_name = safe_content_disposition_filename(metadata.original_filename)
        encoded_utf8_name = quote(metadata.original_filename, safe="")
        return Response(
            content=raw_bytes,
            media_type=metadata.mime_type,
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_utf8_name}'
                ),
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "sandbox",
            },
        )

    @application.post(
        "/api/v1/shipments/{shipment_id}/document-requirements",
        response_model=ShipmentDocumentRequirementsRecord,
        tags=["Documents"],
        summary="Configure the expected document checklist for a shipment",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def configure_shipment_document_requirements(
        shipment_id: str,
        payload: ShipmentDocumentRequirementsRequest,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> ShipmentDocumentRequirementsRecord:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return doc_service.configure_requirements(shipment_id, payload, actor_id=actor_id)

    @application.get(
        "/api/v1/shipments/{shipment_id}/document-requirements",
        response_model=ShipmentDocumentRequirementsRecord,
        tags=["Documents"],
        summary="Retrieve configured expected document checklist and missing types",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_shipment_document_requirements(
        shipment_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> ShipmentDocumentRequirementsRecord:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return doc_service.get_requirements(shipment_id)

    @application.patch(
        "/api/v1/documents/{document_id}/review",
        response_model=DocumentProcessResponse,
        tags=["Documents"],
        summary="Confirm or correct extracted fields and record reviewer audit log",
        responses={
            400: {"model": ErrorResponse},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def review_shipment_document(
        document_id: str,
        payload: DocumentReviewRequest,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        doc_service: DocumentService = Depends(get_document_service),
    ) -> DocumentProcessResponse:
        doc = doc_service.get_document(document_id)
        _authorize_shipment_access(actor_id, doc.shipment_id, data_loader)
        return doc_service.review_document(document_id, payload, reviewer_id=actor_id)

    @application.post(
        "/api/v1/shipments/{shipment_id}/blockers/analyze",
        response_model=BlockerAnalysisResponse,
        tags=["Blockers"],
        summary="Run deterministic and evidence-validated Blocker Agent analysis for a shipment",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def analyze_shipment_blockers(
        shipment_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerAnalysisResponse:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return blocker_service.analyze_shipment(shipment_id, actor_id=actor_id)

    @application.get(
        "/api/v1/shipments/{shipment_id}/blockers",
        response_model=BlockerListResponse,
        tags=["Blockers"],
        summary="List persisted blockers for a shipment",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def list_shipment_blockers(
        shipment_id: str,
        blocker_status: Optional[BlockerStatus] = Query(default=None, alias="status"),
        severity: Optional[BlockerSeverity] = Query(default=None),
        category: Optional[BlockerCategory] = Query(default=None),
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerListResponse:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return blocker_service.list_shipment_blockers(
            shipment_id,
            status=blocker_status,
            severity=severity,
            category=category,
        )

    @application.get(
        "/api/v1/shipments/{shipment_id}/blockers/summary",
        response_model=BlockerSummaryResponse,
        tags=["Blockers"],
        summary="Retrieve blocker summary counts by severity, status, and risk nature",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_shipment_blocker_summary(
        shipment_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerSummaryResponse:
        _authorize_shipment_access(actor_id, shipment_id, data_loader)
        return blocker_service.get_shipment_summary(shipment_id)

    @application.get(
        "/api/v1/blockers/{blocker_id}",
        response_model=BlockerRecord,
        tags=["Blockers"],
        summary="Retrieve details and audit history for a single blocker",
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def get_blocker_details(
        blocker_id: str,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerRecord:
        blocker = blocker_service.get_blocker(blocker_id)
        _authorize_shipment_access(actor_id, blocker.shipment_id, data_loader)
        return blocker

    @application.patch(
        "/api/v1/blockers/{blocker_id}/status",
        response_model=BlockerRecord,
        tags=["Blockers"],
        summary="Update blocker lifecycle status (acknowledge, resolve, dismiss, reopen, escalate)",
        responses={
            400: {"model": ErrorResponse},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
        },
    )
    def update_blocker_status(
        blocker_id: str,
        payload: BlockerStatusUpdateRequest,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerRecord:
        blocker = blocker_service.get_blocker(blocker_id)
        _authorize_shipment_access(actor_id, blocker.shipment_id, data_loader)
        return blocker_service.update_blocker_status(blocker_id, payload, actor_id=actor_id)

    @application.patch(
        "/api/v1/blockers/{blocker_id}/assign",
        response_model=BlockerRecord,
        tags=["Blockers"],
        summary="Assign responsible stakeholder role or user ID to a blocker",
        responses={
            400: {"model": ErrorResponse},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def assign_blocker_stakeholder(
        blocker_id: str,
        payload: BlockerAssignRequest,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> BlockerRecord:
        blocker = blocker_service.get_blocker(blocker_id)
        _authorize_shipment_access(actor_id, blocker.shipment_id, data_loader)
        return blocker_service.assign_blocker(blocker_id, payload, actor_id=actor_id)

    @application.post(
        "/api/v1/blockers/{blocker_id}/tasks",
        response_model=ShipmentTaskRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["Blockers"],
        summary="Idempotently create a resolution ShipmentTaskRecord linked to a blocker",
        responses={
            200: {"model": ShipmentTaskRecord, "description": "Existing linked task reused idempotently"},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            409: {"model": ErrorResponse},
        },
    )
    def create_blocker_resolution_task(
        blocker_id: str,
        response: Response,
        payload: Optional[BlockerTaskCreateRequest] = None,
        actor_id: str = Depends(require_authenticated_shipment_actor),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
        blocker_service: BlockerService = Depends(get_blocker_service),
    ) -> ShipmentTaskRecord:
        blocker = blocker_service.get_blocker(blocker_id)
        _authorize_shipment_access(actor_id, blocker.shipment_id, data_loader)
        before_ids = set(blocker.linked_task_ids)
        task, _updated = blocker_service.create_task_for_blocker(
            blocker_id, payload, actor_id=actor_id
        )
        if task.task_id in before_ids:
            response.status_code = status.HTTP_200_OK
        return task

    @application.get(
        "/api/v1/ports",
        response_model=PortsListResponse,
        tags=["Catalog"],
        summary="List available port and air-cargo hub records",
        responses={503: {"model": ErrorResponse}},
    )
    def list_ports(
        port_type: Optional[PortType] = Query(default=None, description="Optional filter: sea, air, multimodal"),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
    ) -> PortsListResponse:
        ports = data_loader.load_ports()
        if port_type is not None:
            ports = [p for p in ports if p.port_type == port_type]
        return PortsListResponse(
            count=len(ports),
            data_source=_summarize_source([p.data_source for p in ports]),
            records=ports,
        )

    @application.get(
        "/api/v1/partners",
        response_model=PartnersListResponse,
        tags=["Catalog"],
        summary="List logistics partner directory records with demo/verification flags",
        responses={503: {"model": ErrorResponse}},
    )
    def list_partners(
        service_type: Optional[PartnerServiceType] = Query(
            default=None, description="Optional filter by partner service role"
        ),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
    ) -> PartnersListResponse:
        partners = data_loader.load_partners()
        if service_type is not None:
            partners = [p for p in partners if p.service_type == service_type]
        has_fictional = any(p.is_fictional_demo for p in partners)
        disclaimer = (
            "Contains fictional demonstration partner records with unverified availability; "
            "do not treat demo entries as live verified providers."
            if has_fictional
            else "All returned records are from verified partner data."
        )
        return PartnersListResponse(
            count=len(partners),
            data_source=_summarize_source([p.data_source for p in partners]),
            contains_fictional_demo_records=has_fictional,
            disclaimer=disclaimer,
            records=partners,
        )

    @application.get(
        "/api/v1/routes",
        response_model=RoutesListResponse,
        tags=["Catalog"],
        summary="List shipping route corridors with verification and schedule status",
        responses={503: {"model": ErrorResponse}},
    )
    def list_routes(
        mode: Optional[Literal["sea", "air"]] = Query(default=None, description="Optional filter: sea or air"),
        data_loader: LogisticsDataLoader = Depends(get_data_loader),
    ) -> RoutesListResponse:
        routes = data_loader.load_routes()
        if mode is not None:
            routes = [r for r in routes if r.mode == mode]
        has_verified_schedules = any(
            r.verified and r.estimated_transit_days_min is not None for r in routes
        )
        disclaimer = (
            "Verified schedule data is present for at least one route."
            if has_verified_schedules
            else "Demo corridor catalog only: transit times and sailing/flight schedules are unverified (null)."
        )
        return RoutesListResponse(
            count=len(routes),
            data_source=_summarize_source([r.data_source for r in routes]),
            has_verified_schedules=has_verified_schedules,
            disclaimer=disclaimer,
            records=routes,
        )

    return application


app = create_app()
