"""Service layer for LogiConnect multi-provider logistics collaboration ecosystem."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import LogisticsDataLoader
from app.ecosystem.demo_providers import (
    build_static_demo_providers,
    get_allowed_demo_email_events,
    resolve_stakeholder_notification_email,
)
from app.ecosystem.document_template_service import (
    DRAFT_DISCLAIMER,
    TEMPLATE_CATALOG,
    build_template_prefill,
    list_permitted_templates,
    render_template_pdf,
    validate_required_fields,
)
from app.document_storage import (
    DocumentStorageBackend,
    DocumentStorageConfig,
    DocumentValidationError,
    OversizedDocumentError,
    StorageAccessError,
    create_default_document_storage,
    validate_uploaded_file,
)
from app.ecosystem.ecosystem_schemas import (
    AdminVerificationDecisionRequest,
    AirBookingRecord,
    AirBookingRequest,
    AirBookingUpdateRequest,
    AssignedProviderSlot,
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthUserPublic,
    CarrierAvailabilityCheckRecord,
    CarrierAvailabilityCheckRequest,
    CarrierBookingCreateRequest,
    CarrierBookingRecord,
    CarrierScheduleQueryResponse,
    DocumentReviewDecisionRequest,
    DocumentReviewHistoryEntry,
    DocumentTemplateId,
    DocumentTemplatePrefillResponse,
    DocumentTemplateRenderRequest,
    DocumentTemplateSummary,
    EcosystemContainerAllocationRecord,
    EcosystemContainerAllocationRequest,
    EcosystemCustomsClearanceRecord,
    EcosystemCustomsClearanceRequest,
    EcosystemDocumentRecord,
    EcosystemDocumentStatus,
    EcosystemDocumentType,
    EcosystemDocumentUploadRequest,
    EcosystemNotificationRecord,
    EcosystemOverviewResponse,
    EcosystemShipmentCreateRequest,
    EcosystemShipmentRecord,
    EcosystemShipmentTaskCreateRequest,
    EcosystemShipmentTaskRecord,
    EcosystemShipmentTaskUpdateRequest,
    GroundHandlingOperationRecord,
    GroundHandlingOperationRequest,
    MilestoneDocumentEligibility,
    MilestoneHistoryEntry,
    MilestoneUpdateRequest,
    ProviderAccount,
    ProviderCategory,
    ProviderDirectoryResponse,
    ProviderMatchResult,
    ProviderRegisterRequest,
    ProviderReview,
    ProviderReviewCreateRequest,
    ProviderVerificationSubmitRequest,
    QuotationComparisonResponse,
    QuotationCreateRequest,
    QuotationRecord,
    QuotationReviseRequest,
    QuotationStatus,
    RegisteredUserRecord,
    ServiceAssignmentRequest,
    ServiceCategory,
    ServiceRequestCreateRequest,
    ServiceRequestRecord,
    ServiceRequestResponseAction,
    ServiceRequestStatus,
    ShipmentActivityEntry,
    ShipmentCommunicationMessage,
    ShipmentCommunicationRequest,
    ShipmentMilestoneStage,
    ShipmentTransportMode,
    UserProfileUpdateRequest,
    VehicleDetailsConfirmRequest,
    VehicleDetailsRecord,
    VehicleDetailsSubmitRequest,
    VehicleTrackingEventRecord,
    VehicleTrackingUpdateRequest,
    VehicleTrackingViewResponse,
    VerificationHistoryEntry,
    VerificationStatusEnum,
    WarehouseOperationRecord,
    WarehouseOperationRequest,
)
from app.n8n.n8n_schemas import N8nWorkflowType
from app.n8n.n8n_service import N8nConfig, dispatch_n8n_webhook_payload
from app.schemas import NotificationChannel, NotificationRecord, NotificationStatus, StakeholderRole, UpdateSeverity

logger = logging.getLogger(__name__)

_CATEGORY_TO_EVENT_GROUP: Dict[str, str] = {
    "service_request": "rfq",
    "service_request_update": "rfq",
    "quotation_submitted": "quotation",
    "transporter_quotation_submitted": "quotation",
    "quotation_revised": "quotation",
    "quotation_accepted": "quotation",
    "quotation_rejected": "quotation",
    "quotation_unselected": "quotation",
    "assignment": "assignment",
    "transporter_assigned": "assignment",
    "vehicle_submitted": "assignment",
    "vehicle_confirmed": "assignment",
    "vehicle_rejected": "assignment",
    "document_uploaded": "document",
    "document_reviewed": "document",
    "milestone_updated": "milestone",
    "booking_confirmed": "milestone",
    "air_booking": "milestone",
    "air_booking_updated": "milestone",
    "flight_delay": "milestone",
    "warehouse_operation": "milestone",
    "ground_handling": "milestone",
    "customs_clearance_updated": "milestone",
    "vehicle_tracking": "milestone",
}


def _mask_email(email: str) -> str:
    """Mask email local part for safe logging without exposing full inbox addresses."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


class EcosystemAccessError(PermissionError):
    """Raised when an actor attempts an unauthorized operation or cross-provider access."""


class EcosystemNotFoundError(KeyError):
    """Raised when an ecosystem entity does not exist."""


class EcosystemValidationError(ValueError):
    """Raised when an invalid state transition or payload is supplied."""


SEA_MILESTONE_ORDER: List[ShipmentMilestoneStage] = [
    ShipmentMilestoneStage.SHIPMENT_CREATED,
    ShipmentMilestoneStage.REQUEST_SUBMITTED,
    ShipmentMilestoneStage.UNDER_REVIEW,
    ShipmentMilestoneStage.QUOTATION_SUBMITTED,
    ShipmentMilestoneStage.QUOTATION_ACCEPTED,
    ShipmentMilestoneStage.BOOKING_CONFIRMED,
    ShipmentMilestoneStage.CARGO_READY,
    ShipmentMilestoneStage.PICKUP_SCHEDULED,
    ShipmentMilestoneStage.CARGO_PICKED_UP,
    ShipmentMilestoneStage.PORT_RECEIVED,
    ShipmentMilestoneStage.CUSTOMS_CLEARED,
    ShipmentMilestoneStage.VESSEL_LOADED,
    ShipmentMilestoneStage.BILL_OF_LADING_ISSUED,
    ShipmentMilestoneStage.VESSEL_DEPARTED,
    ShipmentMilestoneStage.DESTINATION_ARRIVED,
    ShipmentMilestoneStage.IMPORT_CLEARED,
    ShipmentMilestoneStage.OUT_FOR_DELIVERY,
    ShipmentMilestoneStage.DELIVERED,
    ShipmentMilestoneStage.SHIPMENT_CLOSED,
]

AIR_MILESTONE_ORDER: List[ShipmentMilestoneStage] = [
    ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
    ShipmentMilestoneStage.AIR_QUOTATION_REQUESTED,
    ShipmentMilestoneStage.AIR_QUOTATION_RECEIVED,
    ShipmentMilestoneStage.AIR_QUOTATION_ACCEPTED,
    ShipmentMilestoneStage.AIR_BOOKING_REQUESTED,
    ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
    ShipmentMilestoneStage.CARGO_READY,
    ShipmentMilestoneStage.PICKUP_SCHEDULED,
    ShipmentMilestoneStage.CARGO_PICKED_UP,
    ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED,
    ShipmentMilestoneStage.SECURITY_SCREENING_COMPLETED,
    ShipmentMilestoneStage.EXPORT_CUSTOMS_CLEARED,
    ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
    ShipmentMilestoneStage.AWB_ISSUED,
    ShipmentMilestoneStage.CARGO_LOADED,
    ShipmentMilestoneStage.FLIGHT_DEPARTED,
    ShipmentMilestoneStage.IN_TRANSIT,
    ShipmentMilestoneStage.FLIGHT_ARRIVED,
    ShipmentMilestoneStage.DESTINATION_CARGO_RECEIVED,
    ShipmentMilestoneStage.IMPORT_CUSTOMS_CLEARED,
    ShipmentMilestoneStage.CARGO_RELEASED,
    ShipmentMilestoneStage.OUT_FOR_DELIVERY,
    ShipmentMilestoneStage.DELIVERED,
    ShipmentMilestoneStage.AIR_SHIPMENT_CLOSED,
]

SEA_MILESTONE_INDEX: Dict[ShipmentMilestoneStage, int] = {
    stage: idx for idx, stage in enumerate(SEA_MILESTONE_ORDER)
}
AIR_MILESTONE_INDEX: Dict[ShipmentMilestoneStage, int] = {
    stage: idx for idx, stage in enumerate(AIR_MILESTONE_ORDER)
}
MILESTONE_ORDER: List[ShipmentMilestoneStage] = SEA_MILESTONE_ORDER
MILESTONE_INDEX: Dict[ShipmentMilestoneStage, int] = SEA_MILESTONE_INDEX


def _mode_milestone_index(mode: ShipmentTransportMode, stage: ShipmentMilestoneStage) -> int:
    mapping = AIR_MILESTONE_INDEX if mode == ShipmentTransportMode.AIR_FREIGHT else SEA_MILESTONE_INDEX
    return mapping.get(stage, -1)


SERVICE_TO_PROVIDER_CATEGORY: Dict[ServiceCategory, ProviderCategory] = {
    ServiceCategory.FREIGHT_QUOTATION: ProviderCategory.FREIGHT_FORWARDER,
    ServiceCategory.CUSTOMS_CLEARANCE: ProviderCategory.CUSTOMS_BROKER,
    ServiceCategory.CARGO_TRANSPORTATION: ProviderCategory.TRANSPORTER,
    ServiceCategory.WAREHOUSING: ProviderCategory.WAREHOUSE,
    ServiceCategory.SHIPPING_LINE_BOOKING: ProviderCategory.SHIPPING_LINE,
    ServiceCategory.AIRLINE_BOOKING: ProviderCategory.AIRLINE,
    ServiceCategory.AIRPORT_GROUND_HANDLING: ProviderCategory.GROUND_HANDLER,
    ServiceCategory.DESTINATION_HANDLING: ProviderCategory.DESTINATION_AGENT,
}

CATEGORY_TO_CANONICAL_ROLE: Dict[ProviderCategory, str] = {
    ProviderCategory.FREIGHT_FORWARDER: "freight_forwarder",
    ProviderCategory.CUSTOMS_BROKER: "customs_broker",
    ProviderCategory.TRANSPORTER: "transporter",
    ProviderCategory.SHIPPING_LINE: "shipping_line",
    ProviderCategory.WAREHOUSE: "warehouse",
    ProviderCategory.AIRLINE: "airline",
    ProviderCategory.GROUND_HANDLER: "ground_handler",
    ProviderCategory.DESTINATION_AGENT: "destination_agent",
    ProviderCategory.IMPORTER: "importer",
}

MILESTONE_AUTHORIZED_ROLES: Dict[ShipmentMilestoneStage, Set[str]] = {
    ShipmentMilestoneStage.SHIPMENT_CREATED: {"exporter"},
    ShipmentMilestoneStage.REQUEST_SUBMITTED: {"exporter"},
    ShipmentMilestoneStage.UNDER_REVIEW: {"freight_forwarder", "customs_broker", "exporter"},
    ShipmentMilestoneStage.QUOTATION_SUBMITTED: {"freight_forwarder"},
    ShipmentMilestoneStage.QUOTATION_ACCEPTED: {"exporter"},
    ShipmentMilestoneStage.BOOKING_CONFIRMED: {"freight_forwarder", "shipping_line"},
    ShipmentMilestoneStage.CARGO_READY: {"exporter", "warehouse", "ground_handler"},
    ShipmentMilestoneStage.PICKUP_SCHEDULED: {"transporter", "freight_forwarder"},
    ShipmentMilestoneStage.CARGO_PICKED_UP: {"transporter"},
    ShipmentMilestoneStage.PORT_RECEIVED: {"warehouse", "transporter", "freight_forwarder"},
    ShipmentMilestoneStage.CUSTOMS_CLEARED: {"customs_broker"},
    ShipmentMilestoneStage.VESSEL_LOADED: {"shipping_line"},
    ShipmentMilestoneStage.BILL_OF_LADING_ISSUED: {"shipping_line", "freight_forwarder"},
    ShipmentMilestoneStage.VESSEL_DEPARTED: {"shipping_line"},
    ShipmentMilestoneStage.DESTINATION_ARRIVED: {"shipping_line", "freight_forwarder"},
    ShipmentMilestoneStage.IMPORT_CLEARED: {"customs_broker", "destination_agent"},
    ShipmentMilestoneStage.OUT_FOR_DELIVERY: {"transporter", "warehouse", "destination_agent"},
    ShipmentMilestoneStage.DELIVERED: {"transporter", "warehouse", "destination_agent", "importer"},
    ShipmentMilestoneStage.SHIPMENT_CLOSED: {"exporter", "freight_forwarder"},
    # Air Freight 24-stage conditional milestones
    ShipmentMilestoneStage.AIR_SHIPMENT_CREATED: {"exporter"},
    ShipmentMilestoneStage.AIR_QUOTATION_REQUESTED: {"exporter"},
    ShipmentMilestoneStage.AIR_QUOTATION_RECEIVED: {"freight_forwarder"},
    ShipmentMilestoneStage.AIR_QUOTATION_ACCEPTED: {"exporter"},
    ShipmentMilestoneStage.AIR_BOOKING_REQUESTED: {"freight_forwarder", "exporter"},
    ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED: {"airline", "freight_forwarder"},
    ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED: {"ground_handler", "airline"},
    ShipmentMilestoneStage.SECURITY_SCREENING_COMPLETED: {"ground_handler"},
    ShipmentMilestoneStage.EXPORT_CUSTOMS_CLEARED: {"customs_broker"},
    ShipmentMilestoneStage.IMPORT_CUSTOMS_CLEARED: {"customs_broker", "destination_agent"},
    ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE: {"airline", "ground_handler"},
    ShipmentMilestoneStage.AWB_ISSUED: {"airline", "freight_forwarder"},
    ShipmentMilestoneStage.CARGO_LOADED: {"airline", "ground_handler"},
    ShipmentMilestoneStage.FLIGHT_DEPARTED: {"airline"},
    ShipmentMilestoneStage.IN_TRANSIT: {"airline", "freight_forwarder"},
    ShipmentMilestoneStage.FLIGHT_ARRIVED: {"airline", "destination_agent"},
    ShipmentMilestoneStage.DESTINATION_CARGO_RECEIVED: {"destination_agent", "ground_handler", "airline"},
    ShipmentMilestoneStage.CARGO_RELEASED: {"destination_agent", "airline", "ground_handler", "customs_broker"},
    ShipmentMilestoneStage.AIR_SHIPMENT_CLOSED: {"exporter", "freight_forwarder"},
}

DOCUMENT_RULES: Dict[EcosystemDocumentType, Dict[str, Any]] = {
    EcosystemDocumentType.PROFORMA_INVOICE: {
        "label": "Proforma Invoice",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "allowed_uploader_roles": {"exporter", "freight_forwarder"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.COMMERCIAL_INVOICE: {
        "label": "Commercial Invoice",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT],
        "allowed_uploader_roles": {"exporter", "freight_forwarder"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.PACKING_LIST: {
        "label": "Packing List",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.WAREHOUSE,
            ProviderCategory.GROUND_HANDLER,
        ],
        "allowed_uploader_roles": {"exporter", "freight_forwarder"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.PURCHASE_ORDER: {
        "label": "Purchase Order",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER],
        "allowed_uploader_roles": {"exporter", "importer"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.CERTIFICATE_OF_ORIGIN: {
        "label": "Certificate of Origin",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "air_required_stage": ShipmentMilestoneStage.AIR_QUOTATION_ACCEPTED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "allowed_uploader_roles": {"exporter", "freight_forwarder", "customs_broker"},
        "external_issuer_note": "Issued by authorized Chamber of Commerce; LogiConnect stores and shares the verified copy.",
    },
    EcosystemDocumentType.VGM_DECLARATION: {
        "label": "VGM Declaration",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.CARGO_READY,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE],
        "allowed_uploader_roles": {"exporter", "freight_forwarder", "warehouse"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.SHIPPING_INSTRUCTIONS: {
        "label": "Shipping Instructions",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "air_required_stage": ShipmentMilestoneStage.AIR_BOOKING_REQUESTED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE, ProviderCategory.AIRLINE],
        "allowed_uploader_roles": {"exporter", "freight_forwarder"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.GATE_IN_RECEIPT: {
        "label": "Gate-in Receipt",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.PORT_RECEIVED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
            ProviderCategory.SHIPPING_LINE,
        ],
        "allowed_uploader_roles": {"warehouse", "transporter", "shipping_line"},
        "external_issuer_note": "Issued by terminal/CFS gate operator; stored and shared in workspace.",
    },
    EcosystemDocumentType.SHIPPING_BILL: {
        "label": "Shipping Bill",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.PORT_RECEIVED,
        "air_required_stage": ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.GROUND_HANDLER],
        "allowed_uploader_roles": {"customs_broker"},
        "external_issuer_note": "Filed via ICEGATE customs authority by licensed Customs Broker; LogiConnect does not issue official government filings.",
    },
    EcosystemDocumentType.LET_EXPORT_ORDER: {
        "label": "Let Export Order (LEO)",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.CUSTOMS_CLEARED,
        "air_required_stage": ShipmentMilestoneStage.EXPORT_CUSTOMS_CLEARED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.SHIPPING_LINE,
            ProviderCategory.AIRLINE,
            ProviderCategory.GROUND_HANDLER,
        ],
        "allowed_uploader_roles": {"customs_broker"},
        "external_issuer_note": "Granted by Customs Authority (ICEGATE); recorded and shared by authorized Customs Broker.",
    },
    EcosystemDocumentType.BILL_OF_LADING: {
        "label": "Bill of Lading",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.VESSEL_LOADED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE],
        "allowed_uploader_roles": {"shipping_line", "freight_forwarder"},
        "external_issuer_note": "Issued by authorized Carrier / Shipping Line; LogiConnect securely stores and distributes copies.",
    },
    EcosystemDocumentType.MASTER_BILL_OF_LADING: {
        "label": "Master Bill of Lading (MBL)",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.VESSEL_LOADED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT],
        "allowed_uploader_roles": {"shipping_line", "freight_forwarder"},
        "external_issuer_note": "Issued by operating Shipping Line; either MBL or HBL may be uploaded as applicable without forcing both.",
    },
    EcosystemDocumentType.HOUSE_BILL_OF_LADING: {
        "label": "House Bill of Lading (HBL)",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT, ProviderCategory.IMPORTER],
        "allowed_uploader_roles": {"freight_forwarder"},
        "external_issuer_note": "Optional: issued by Freight Forwarder only when acting as contractual NVOCC/consolidator.",
    },
    EcosystemDocumentType.SEA_BOOKING_CONFIRMATION: {
        "label": "Sea Freight Booking Confirmation",
        "modes": [ShipmentTransportMode.SEA_FREIGHT],
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE, ProviderCategory.WAREHOUSE, ProviderCategory.TRANSPORTER],
        "allowed_uploader_roles": {"shipping_line", "freight_forwarder"},
        "external_issuer_note": "Issued by Carrier / Shipping Line upon vessel space allocation.",
    },
    EcosystemDocumentType.FREIGHT_QUOTATION_DOC: {
        "label": "Freight Quotation Document",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER],
        "allowed_uploader_roles": {"freight_forwarder", "exporter"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.TRANSPORT_ASSIGNMENT_DOC: {
        "label": "Transport Assignment & LR",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.QUOTATION_ACCEPTED,
        "air_required_stage": ShipmentMilestoneStage.AIR_QUOTATION_ACCEPTED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.TRANSPORTER, ProviderCategory.WAREHOUSE],
        "allowed_uploader_roles": {"transporter", "freight_forwarder"},
        "external_issuer_note": None,
    },
    EcosystemDocumentType.ARRIVAL_NOTICE: {
        "label": "Arrival Notice",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.DESTINATION_ARRIVED,
        "air_required_stage": ShipmentMilestoneStage.FLIGHT_ARRIVED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.SHIPPING_LINE,
            ProviderCategory.AIRLINE,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.DESTINATION_AGENT,
            ProviderCategory.IMPORTER,
        ],
        "allowed_uploader_roles": {"shipping_line", "airline", "destination_agent", "freight_forwarder"},
        "external_issuer_note": "Issued by destination carrier/handling agent; uploaded for clearance coordination.",
    },
    EcosystemDocumentType.DELIVERY_ORDER: {
        "label": "Delivery Order",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.IMPORT_CLEARED,
        "air_required_stage": ShipmentMilestoneStage.IMPORT_CUSTOMS_CLEARED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.SHIPPING_LINE,
            ProviderCategory.AIRLINE,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
            ProviderCategory.DESTINATION_AGENT,
            ProviderCategory.IMPORTER,
        ],
        "allowed_uploader_roles": {"shipping_line", "airline", "destination_agent", "warehouse"},
        "external_issuer_note": "Issued by authorized carrier/terminal release desk.",
    },
    EcosystemDocumentType.PROOF_OF_DELIVERY: {
        "label": "Proof of Delivery",
        "modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.OUT_FOR_DELIVERY,
        "air_required_stage": ShipmentMilestoneStage.OUT_FOR_DELIVERY,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
            ProviderCategory.DESTINATION_AGENT,
            ProviderCategory.IMPORTER,
        ],
        "allowed_uploader_roles": {"transporter", "destination_agent", "warehouse"},
        "external_issuer_note": None,
    },
    # Air Cargo Specific Documents
    EcosystemDocumentType.FLIGHT_BOOKING_CONFIRMATION: {
        "label": "Flight Booking Confirmation",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
        "air_required_stage": ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER],
        "allowed_uploader_roles": {"airline", "freight_forwarder"},
        "external_issuer_note": "Confirmed by operating Airline; LogiConnect tracks flight space confirmation.",
    },
    EcosystemDocumentType.DANGEROUS_GOODS_DECLARATION: {
        "label": "Dangerous Goods Declaration (IATA DGD)",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "air_required_stage": ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER, ProviderCategory.CUSTOMS_BROKER],
        "allowed_uploader_roles": {"exporter", "freight_forwarder"},
        "external_issuer_note": "Shipper's IATA DGD signed by certified DG specialist; airline acceptance required.",
    },
    EcosystemDocumentType.CARGO_ACCEPTANCE_RECEIPT: {
        "label": "Air Cargo Acceptance Receipt",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED,
        "air_required_stage": ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER, ProviderCategory.CUSTOMS_BROKER],
        "allowed_uploader_roles": {"ground_handler", "airline"},
        "external_issuer_note": "Issued by Airport Cargo Terminal / Ground Handler upon physical receipt.",
    },
    EcosystemDocumentType.SECURITY_SCREENING: {
        "label": "Air Cargo Security Screening Certificate",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.SECURITY_SCREENING_COMPLETED,
        "air_required_stage": ShipmentMilestoneStage.SECURITY_SCREENING_COMPLETED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER],
        "allowed_uploader_roles": {"ground_handler"},
        "external_issuer_note": "Recorded by regulated Airport Security Screening Facility (X-Ray/ETD).",
    },
    EcosystemDocumentType.AWB: {
        "label": "Air Waybill (AWB)",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
        "air_required_stage": ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT, ProviderCategory.IMPORTER],
        "allowed_uploader_roles": {"airline", "freight_forwarder"},
        "external_issuer_note": "Issued by Airline or authorized IATA cargo agent; LogiConnect does not generate official AWBs.",
    },
    EcosystemDocumentType.MAWB: {
        "label": "Master Air Waybill (MAWB)",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
        "air_required_stage": ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT],
        "allowed_uploader_roles": {"airline", "freight_forwarder"},
        "external_issuer_note": "Issued by operating Airline (or its authorized IATA agent); LogiConnect stores and shares the official copy.",
    },
    EcosystemDocumentType.HAWB: {
        "label": "House Air Waybill (HAWB)",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
        "air_required_stage": ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER, ProviderCategory.DESTINATION_AGENT, ProviderCategory.IMPORTER],
        "allowed_uploader_roles": {"freight_forwarder"},
        "external_issuer_note": "Optional: issued by Freight Forwarder only when acting as contractual consolidator.",
    },
    EcosystemDocumentType.CARGO_LOADING_CONFIRMATION: {
        "label": "Aircraft Cargo Loading Confirmation",
        "modes": [ShipmentTransportMode.AIR_FREIGHT],
        "required_stage": ShipmentMilestoneStage.CARGO_LOADED,
        "air_required_stage": ShipmentMilestoneStage.CARGO_LOADED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER],
        "allowed_uploader_roles": {"airline", "ground_handler"},
        "external_issuer_note": "Issued by Airline / Ground Handling Load Control after ULD aircraft loading.",
    },
}


class EcosystemPersistedState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    users: List[RegisteredUserRecord] = Field(default_factory=list)
    providers: List[ProviderAccount] = Field(default_factory=list)
    shipments: List[EcosystemShipmentRecord] = Field(default_factory=list)
    service_requests: List[ServiceRequestRecord] = Field(default_factory=list)
    quotations: List[QuotationRecord] = Field(default_factory=list)
    documents: List[EcosystemDocumentRecord] = Field(default_factory=list)
    warehouse_operations: List[WarehouseOperationRecord] = Field(default_factory=list)
    air_bookings: List[AirBookingRecord] = Field(default_factory=list)
    ground_handling_operations: List[GroundHandlingOperationRecord] = Field(default_factory=list)
    availability_checks: List[CarrierAvailabilityCheckRecord] = Field(default_factory=list)
    carrier_bookings: List[CarrierBookingRecord] = Field(default_factory=list)
    vehicles: List[VehicleDetailsRecord] = Field(default_factory=list)
    vehicle_tracking_events: List[VehicleTrackingEventRecord] = Field(default_factory=list)
    messages: List[ShipmentCommunicationMessage] = Field(default_factory=list)
    notifications: List[EcosystemNotificationRecord] = Field(default_factory=list)
    activity: List[ShipmentActivityEntry] = Field(default_factory=list)
    customs_clearances: List[EcosystemCustomsClearanceRecord] = Field(default_factory=list)
    container_allocations: List[EcosystemContainerAllocationRecord] = Field(default_factory=list)
    shipment_tasks: List[EcosystemShipmentTaskRecord] = Field(default_factory=list)


_CANONICAL_ROLE_TO_CATEGORY: Dict[str, ProviderCategory] = {
    "freight_forwarder": ProviderCategory.FREIGHT_FORWARDER,
    "customs_broker": ProviderCategory.CUSTOMS_BROKER,
    "transporter": ProviderCategory.TRANSPORTER,
    "shipping_line": ProviderCategory.SHIPPING_LINE,
    "warehouse": ProviderCategory.WAREHOUSE,
    "airline": ProviderCategory.AIRLINE,
    "ground_handler": ProviderCategory.GROUND_HANDLER,
    "destination_agent": ProviderCategory.DESTINATION_AGENT,
    "importer": ProviderCategory.IMPORTER,
}


def _hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    salt = salt_hex or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        200_000,
    ).hex()
    return digest, salt


def _canonical_role(raw_role: Optional[str]) -> str:
    clean = str(raw_role or "").strip().lower()
    if clean in {"customs", "customs_broker", "origin_customs_broker", "destination_customs_broker"}:
        return "customs_broker"
    if clean in {"shipping_line", "shipping_liner"}:
        return "shipping_line"
    if clean in {"freight_forwarder", "forwarder"}:
        return "freight_forwarder"
    if clean in {"ground_handler", "air_terminal"}:
        return "ground_handler"
    if clean in {"destination_agent", "dest_agent"}:
        return "destination_agent"
    if clean in {"airline", "air_carrier"}:
        return "airline"
    if clean in {"importer", "consignee"}:
        return "importer"
    if clean == "transporter":
        return "transporter"
    if clean == "warehouse":
        return "warehouse"
    if clean == "exporter":
        return "exporter"
    if clean in {"admin", "administrator", "platform_admin"}:
        return "admin"
    return clean or "exporter"


def build_demo_seed_state() -> EcosystemPersistedState:
    """Construct explicit demonstration seed data (for dev seed scripts/tests only; never auto-loaded)."""
    now = datetime.now(timezone.utc)
    providers = [
        ProviderAccount(
            provider_id="PRV-FF-A",
            user_id="USR-FF-A",
            role="freight_forwarder",
            company_name="NordicBridge Logistics Pvt. Ltd.",
            logo_initials="NB",
            category=ProviderCategory.FREIGHT_FORWARDER,
            location="Chennai",
            country="India",
            latitude=13.0827,
            longitude=80.2707,
            services_offered=["Sea Freight FCL/LCL", "Reefer Coordination", "Door-to-Port Consolidation"],
            operating_regions=["South India", "Northern Europe"],
            trade_lanes=["Chennai - Rotterdam", "Tuticorin - Hamburg", "Cochin - Antwerp"],
            supported_cargo_types=["Spices", "Agri", "General Cargo", "Textiles", "Pharmaceuticals"],
            contact_name="Arjun Deshmukh",
            contact_email="demo@forwarder.com",
            contact_phone="+91 44 2819 4400",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.8,
            review_count=2,
            reviews=[
                ProviderReview(
                    review_id="REV-1",
                    author_name="Southern Spice & Herb Exports",
                    rating=4.9,
                    comment="On-time VGM and slot coordination for European spice corridors.",
                    created_at=now,
                ),
                ProviderReview(
                    review_id="REV-2",
                    author_name="Cauvery Fine Organics",
                    rating=4.7,
                    comment="Clear documentation checklists and responsive handoffs.",
                    created_at=now,
                ),
            ],
            estimated_base_rate_inr=45000,
            avg_transit_days=23,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-FF-B",
            user_id="USR-FF-B",
            role="freight_forwarder",
            company_name="Coromandel Global Freight",
            logo_initials="CG",
            category=ProviderCategory.FREIGHT_FORWARDER,
            location="Mumbai",
            country="India",
            latitude=19.0760,
            longitude=72.8777,
            services_offered=["Express Sea Freight", "Multimodal Export", "Priority Vessel Allocation"],
            operating_regions=["West India", "South India", "Germany & Benelux"],
            trade_lanes=["Nhava Sheva - Rotterdam", "Chennai - Rotterdam", "Tuticorin - Hamburg"],
            supported_cargo_types=["Textiles", "Machinery", "Spices", "Auto Components"],
            contact_name="Meera Nair",
            contact_email="forwarder-b@forwarder.com",
            contact_phone="+91 22 4091 7720",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.6,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-3",
                    author_name="LoomCraft Exports",
                    rating=4.6,
                    comment="Strong Hamburg slot availability even in peak season.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=48000,
            avg_transit_days=21,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-FF-C",
            user_id="USR-FF-C",
            role="freight_forwarder",
            company_name="Apex Meridian Shipping & Forwarding",
            logo_initials="AM",
            category=ProviderCategory.FREIGHT_FORWARDER,
            location="Kochi",
            country="India",
            latitude=9.9312,
            longitude=76.2673,
            services_offered=["LCL Consolidation", "MSME Export Desk", "Port-to-Port Ocean"],
            operating_regions=["Kerala", "Tamil Nadu", "Western Europe"],
            trade_lanes=["Cochin - Antwerp", "Chennai - Rotterdam", "Tuticorin - Hamburg"],
            supported_cargo_types=["Spices", "Coffee", "Perishables", "General Cargo"],
            contact_name="Vikram Menon",
            contact_email="forwarder-c@forwarder.com",
            contact_phone="+91 484 266 9100",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.5,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-4",
                    author_name="Malabar Roasters Pvt Ltd",
                    rating=4.5,
                    comment="Competitive MSME rates for coffee and pepper exports.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=42000,
            avg_transit_days=26,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-CB-1",
            user_id="USR-CB-1",
            role="customs_broker",
            company_name="Meridian Customs & Trade Advisory",
            logo_initials="MC",
            category=ProviderCategory.CUSTOMS_BROKER,
            location="Chennai",
            country="India",
            latitude=13.0950,
            longitude=80.2920,
            services_offered=["ICEGATE Shipping Bill", "LEO Clearance", "Phytosanitary & COO Audit"],
            operating_regions=["Chennai Port", "Kattupalli", "Tuticorin"],
            trade_lanes=["Chennai - Rotterdam", "Tuticorin - Hamburg"],
            supported_cargo_types=["Spices", "Agri", "Textiles", "Pharmaceuticals", "General Cargo"],
            contact_name="Priya Subramanian",
            contact_email="demo@customs.com",
            contact_phone="+91 44 2522 3311",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.9,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-5",
                    author_name="Southern Spice & Herb Exports",
                    rating=4.9,
                    comment="Rapid query resolution on phytosanitary and HS 0904 filings.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=8500,
            avg_transit_days=2,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-CB-2",
            user_id="USR-CB-2",
            role="customs_broker",
            company_name="Bharati Port Clearances LLP",
            logo_initials="BP",
            category=ProviderCategory.CUSTOMS_BROKER,
            location="Mumbai",
            country="India",
            latitude=18.9500,
            longitude=72.9500,
            services_offered=["Export Customs", "Hazardous Goods Clearance", "Drawback & RoDTEP"],
            operating_regions=["Nhava Sheva", "Mundra", "Cochin"],
            trade_lanes=["Nhava Sheva - Rotterdam", "Cochin - Antwerp"],
            supported_cargo_types=["Machinery", "Textiles", "Coffee", "Chemicals"],
            contact_name="Suresh Kulkarni",
            contact_email="customs-b@customs.com",
            contact_phone="+91 22 2724 5510",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.7,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=9200,
            avg_transit_days=2,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-TR-1",
            user_id="USR-TR-1",
            role="transporter",
            company_name="Deccan Haulage & Cold Chain Fleet",
            logo_initials="DH",
            category=ProviderCategory.TRANSPORTER,
            location="Chennai",
            country="India",
            latitude=13.0604,
            longitude=80.2496,
            services_offered=["Factory Pickup", "20ft/40ft Container Trailer", "Port Gate-In Drayage"],
            operating_regions=["Tamil Nadu", "Karnataka", "Andhra Pradesh"],
            trade_lanes=["Chennai - Rotterdam", "Tuticorin - Hamburg", "Bangalore ICD - Chennai"],
            supported_cargo_types=["Spices", "Agri", "Perishables", "General Cargo", "Textiles"],
            contact_name="Karthik Rajan",
            contact_email="demo@transporter.com",
            contact_phone="+91 44 2644 1900",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.7,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-6",
                    author_name="NordicBridge Logistics",
                    rating=4.7,
                    comment="Zero missed port cut-offs across 40+ drayage dispatches.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=16500,
            avg_transit_days=2,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-TR-2",
            user_id="USR-TR-2",
            role="transporter",
            company_name="WestCoast Container Movers",
            logo_initials="WC",
            category=ProviderCategory.TRANSPORTER,
            location="Pune",
            country="India",
            latitude=18.5204,
            longitude=73.8567,
            services_offered=["ICD Shuttle", "Heavy Axle Hauling", "Bonded Cargo Transport"],
            operating_regions=["Maharashtra", "Gujarat", "Kerala"],
            trade_lanes=["Nhava Sheva - Rotterdam", "Cochin - Antwerp"],
            supported_cargo_types=["Machinery", "Auto Components", "Textiles", "Coffee"],
            contact_name="Rohan Patwardhan",
            contact_email="transporter-b@transporter.com",
            contact_phone="+91 20 2748 9921",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.5,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=18000,
            avg_transit_days=2,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-SL-1",
            user_id="USR-SL-1",
            role="shipping_line",
            company_name="Horizon Marine Container Line",
            logo_initials="HM",
            category=ProviderCategory.SHIPPING_LINE,
            location="Chennai",
            country="India",
            latitude=13.1050,
            longitude=80.3010,
            services_offered=["Direct Europe Weekly Loop", "Reefer Vessel Slots", "Electronic B/L Release"],
            operating_regions=["Indian Ocean", "Mediterranean", "North Europe"],
            trade_lanes=["Chennai - Rotterdam", "Tuticorin - Hamburg", "Cochin - Antwerp"],
            supported_cargo_types=["Spices", "Textiles", "Coffee", "General Cargo", "Pharmaceuticals"],
            contact_name="Capt. Anirudh Rao",
            contact_email="demo@shippingline.com",
            contact_phone="+91 44 4299 8100",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.8,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-7",
                    author_name="NordicBridge Logistics",
                    rating=4.8,
                    comment="Reliable MV Crest Horizon direct fortnightly sailing.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=115000,
            avg_transit_days=21,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-SL-2",
            user_id="USR-SL-2",
            role="shipping_line",
            company_name="EuroAsia Container Express",
            logo_initials="EA",
            category=ProviderCategory.SHIPPING_LINE,
            location="Kochi",
            country="India",
            latitude=9.9670,
            longitude=76.2400,
            services_offered=["Feeder & Trunk Connect", "40ft High Cube Allocation", "Rotterdam Terminal Direct"],
            operating_regions=["West Coast India", "Red Sea", "Northern Europe"],
            trade_lanes=["Nhava Sheva - Rotterdam", "Cochin - Antwerp", "Tuticorin - Hamburg"],
            supported_cargo_types=["Coffee", "Spices", "Machinery", "General Cargo"],
            contact_name="Elena Varghese",
            contact_email="liner-b@shippingline.com",
            contact_phone="+91 484 238 4490",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.6,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=108000,
            avg_transit_days=24,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-WH-1",
            user_id="USR-WH-1",
            role="warehouse",
            company_name="Ennore CFS & Temperature-Controlled Warehouse",
            logo_initials="EC",
            category=ProviderCategory.WAREHOUSE,
            location="Chennai",
            country="India",
            latitude=13.2100,
            longitude=80.3200,
            services_offered=["Export Stuffing CFS", "Humidity-Controlled Storage", "Barcode Palletization"],
            operating_regions=["Chennai Port", "Ennore", "Kattupalli"],
            trade_lanes=["Chennai - Rotterdam", "Tuticorin - Hamburg"],
            supported_cargo_types=["Spices", "Agri", "Coffee", "Textiles", "General Cargo"],
            contact_name="Sathish Kumar",
            contact_email="demo@warehouse.com",
            contact_phone="+91 44 2792 3300",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.8,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-8",
                    author_name="Southern Spice & Herb Exports",
                    rating=4.8,
                    comment="Maintains <55% relative humidity for export black pepper lots.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=12000,
            avg_transit_days=1,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-WH-2",
            user_id="USR-WH-2",
            role="warehouse",
            company_name="Rotterdam Maasvlakte Distribution Hub",
            logo_initials="RM",
            category=ProviderCategory.WAREHOUSE,
            location="Rotterdam",
            country="Netherlands",
            latitude=51.9550,
            longitude=4.0550,
            services_offered=["Import Deconsolidation", "EU Bonded Storage", "Cross-Dock Dispatch"],
            operating_regions=["Netherlands", "Germany", "Belgium"],
            trade_lanes=["Chennai - Rotterdam", "Nhava Sheva - Rotterdam", "Cochin - Antwerp"],
            supported_cargo_types=["Spices", "Coffee", "Textiles", "Machinery", "General Cargo"],
            contact_name="Hendrik Van Der Berg",
            contact_email="warehouse-eu@warehouse.com",
            contact_phone="+31 10 492 8810",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.7,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=22000,
            avg_transit_days=1,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-AL-1",
            user_id="USR-AL-1",
            role="airline",
            company_name="Emirates SkyCargo (Demo Carrier)",
            logo_initials="EK",
            category=ProviderCategory.AIRLINE,
            location="Chennai / Dubai",
            country="UAE",
            latitude=25.2532,
            longitude=55.3657,
            services_offered=["Maindeck Freighter", "Widebody Belly Cargo", "CoolCell Pharma", "MAWB Issuance Desk"],
            operating_regions=["South India", "Middle East", "Europe", "UAE"],
            trade_lanes=["Chennai - Dubai (MAA -> DXB)", "Chennai - London (MAA -> LHR)", "Mumbai - Frankfurt (BOM -> FRA)"],
            supported_cargo_types=["Perishables", "Pharmaceuticals", "Temperature-Controlled", "General Cargo", "Dangerous Goods", "Fragile"],
            contact_name="Tariq Al-Mansoor",
            contact_email="demo@airline.com",
            contact_phone="+971 4 218 8800",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.9,
            review_count=1,
            reviews=[
                ProviderReview(
                    review_id="REV-9",
                    author_name="NordicBridge Logistics",
                    rating=4.9,
                    comment="Daily MAA -> DXB EK545 widebody belly and freighter capacity.",
                    created_at=now,
                )
            ],
            estimated_base_rate_inr=62000,
            avg_transit_days=1,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-AL-2",
            user_id="USR-AL-2",
            role="airline",
            company_name="Air India Cargo Express (Demo Carrier)",
            logo_initials="AI",
            category=ProviderCategory.AIRLINE,
            location="Chennai",
            country="India",
            latitude=12.9941,
            longitude=80.1709,
            services_offered=["General Air Cargo", "Perishable Express", "MAWB Issuance Desk"],
            operating_regions=["India", "Middle East", "Singapore", "Europe"],
            trade_lanes=["Chennai - Dubai (MAA -> DXB)", "Chennai - Singapore (MAA -> SIN)"],
            supported_cargo_types=["General Cargo", "Perishables", "Textiles", "Fragile", "Spices"],
            contact_name="Capt. Kavita Sharma",
            contact_email="airline-b@airline.com",
            contact_phone="+91 44 2256 7700",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.6,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=56000,
            avg_transit_days=2,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-GH-1",
            user_id="USR-GH-1",
            role="ground_handler",
            company_name="AAICLAS Air Cargo Terminal & Ground Handling",
            logo_initials="AA",
            category=ProviderCategory.GROUND_HANDLER,
            location="Chennai Airport (MAA)",
            country="India",
            latitude=12.9941,
            longitude=80.1709,
            services_offered=["Export Cargo Acceptance", "X-Ray & ETD Security Screening", "ULD Build-Up & Aircraft Loading"],
            operating_regions=["Chennai Airport (MAA)", "South India"],
            trade_lanes=["Chennai - Dubai (MAA -> DXB)", "Chennai - Singapore (MAA -> SIN)"],
            supported_cargo_types=["General Cargo", "Perishables", "Pharmaceuticals", "Dangerous Goods", "Fragile", "Temperature-Controlled"],
            contact_name="Raghavan Iyer",
            contact_email="demo@groundhandler.com",
            contact_phone="+91 44 2256 4900",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.8,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=7500,
            avg_transit_days=1,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-DA-1",
            user_id="USR-DA-1",
            role="destination_agent",
            company_name="Al Maktoum Air Cargo & Destination Agents",
            logo_initials="AM",
            category=ProviderCategory.DESTINATION_AGENT,
            location="Dubai (DXB)",
            country="UAE",
            latitude=25.2532,
            longitude=55.3657,
            services_offered=["DXB Destination Terminal Receiving", "Import Customs Pre-Filing", "Consignee Release & Last-Mile"],
            operating_regions=["Dubai", "UAE", "GCC"],
            trade_lanes=["Chennai - Dubai (MAA -> DXB)"],
            supported_cargo_types=["General Cargo", "Perishables", "Pharmaceuticals", "Dangerous Goods", "Fragile", "Temperature-Controlled"],
            contact_name="Nadia Al-Hashimi",
            contact_email="demo@destagent.com",
            contact_phone="+971 4 299 4410",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=4.7,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=14000,
            avg_transit_days=1,
            created_at=now,
        ),
        ProviderAccount(
            provider_id="PRV-IM-1",
            user_id="USR-IM-1",
            role="importer",
            company_name="Emirates Botanicals & Diagnostics Trading LLC",
            logo_initials="EB",
            category=ProviderCategory.IMPORTER,
            location="Dubai",
            country="UAE",
            latitude=25.2048,
            longitude=55.2708,
            services_offered=["Authorized Consignee Receiving", "Import License Verification"],
            operating_regions=["Dubai", "UAE"],
            trade_lanes=["Chennai - Dubai (MAA -> DXB)"],
            supported_cargo_types=["General Cargo", "Perishables", "Pharmaceuticals", "Spices", "Temperature-Controlled"],
            contact_name="Faisal Al-Suwaidi",
            contact_email="demo@importer.com",
            contact_phone="+971 4 331 9020",
            verification_status=VerificationStatusEnum.VERIFIED,
            rating=None,
            review_count=0,
            reviews=[],
            estimated_base_rate_inr=None,
            avg_transit_days=None,
            created_at=now,
        ),
    ]

    shipments = [
        EcosystemShipmentRecord(
            shipment_id="EXP-2026-0418",
            shipment_name="Malabar Black Pepper & Turmeric Consignment",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            origin="Erode, Tamil Nadu",
            origin_port="Chennai Port (INMAA)",
            destination="Rotterdam, Netherlands",
            destination_port="Port of Rotterdam (NLRTM)",
            cargo_name="Malabar Black Pepper & Turmeric",
            cargo_type="Spices",
            hs_code="0904.11",
            gross_weight_kg=18400.0,
            container_type="20ft Reefer (Humidity Controlled)",
            required_service_date="2026-05-12",
            current_milestone=ShipmentMilestoneStage.CUSTOMS_CLEARED,
            milestone_history=[
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.SHIPMENT_CREATED,
                    responsible_provider_id=None,
                    responsible_provider_name="Southern Spice & Herb Exports Pvt. Ltd.",
                    responsible_role="exporter",
                    updated_by_user_id="USR-EXPORTER-01",
                    notes="Initial export shipment created.",
                    updated_at=now,
                ),
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.QUOTATION_ACCEPTED,
                    responsible_provider_id="PRV-FF-A",
                    responsible_provider_name="NordicBridge Logistics Pvt. Ltd.",
                    responsible_role="exporter",
                    updated_by_user_id="USR-EXPORTER-01",
                    notes="Accepted NordicBridge quotation QT-SEED-01.",
                    updated_at=now,
                ),
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.CUSTOMS_CLEARED,
                    responsible_provider_id="PRV-CB-1",
                    responsible_provider_name="Meridian Customs & Trade Advisory",
                    responsible_role="customs_broker",
                    updated_by_user_id="USR-CB-1",
                    notes="Shipping Bill & LEO verified against HS 0904.11.",
                    updated_at=now,
                ),
            ],
            assigned_providers={
                ProviderCategory.FREIGHT_FORWARDER.value: AssignedProviderSlot(
                    category=ProviderCategory.FREIGHT_FORWARDER,
                    provider_id="PRV-FF-A",
                    provider_user_id="USR-FF-A",
                    company_name="NordicBridge Logistics Pvt. Ltd.",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                    quotation_id="QT-SEED-01",
                ),
                ProviderCategory.CUSTOMS_BROKER.value: AssignedProviderSlot(
                    category=ProviderCategory.CUSTOMS_BROKER,
                    provider_id="PRV-CB-1",
                    provider_user_id="USR-CB-1",
                    company_name="Meridian Customs & Trade Advisory",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.TRANSPORTER.value: AssignedProviderSlot(
                    category=ProviderCategory.TRANSPORTER,
                    provider_id="PRV-TR-1",
                    provider_user_id="USR-TR-1",
                    company_name="Deccan Haulage & Cold Chain Fleet",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.SHIPPING_LINE.value: AssignedProviderSlot(
                    category=ProviderCategory.SHIPPING_LINE,
                    provider_id="PRV-SL-1",
                    provider_user_id="USR-SL-1",
                    company_name="Horizon Marine Container Line",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.WAREHOUSE.value: AssignedProviderSlot(
                    category=ProviderCategory.WAREHOUSE,
                    provider_id="PRV-WH-1",
                    provider_user_id="USR-WH-1",
                    company_name="Ennore CFS & Temperature-Controlled Warehouse",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
            },
            created_at=now,
            updated_at=now,
        ),
        EcosystemShipmentRecord(
            shipment_id="EXP-2026-0419",
            shipment_name="Coimbatore Organic Cotton Textiles Lot",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            origin="Coimbatore, Tamil Nadu",
            origin_port="Tuticorin Port (INTUT)",
            destination="Hamburg, Germany",
            destination_port="Port of Hamburg (DEHAM)",
            cargo_name="Woven Organic Cotton Textiles",
            cargo_type="Textiles",
            hs_code="5208.12",
            gross_weight_kg=12200.0,
            container_type="40ft High Cube",
            required_service_date="2026-05-24",
            current_milestone=ShipmentMilestoneStage.QUOTATION_SUBMITTED,
            milestone_history=[
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.SHIPMENT_CREATED,
                    responsible_provider_id=None,
                    responsible_provider_name="Southern Spice & Herb Exports Pvt. Ltd.",
                    responsible_role="exporter",
                    updated_by_user_id="USR-EXPORTER-01",
                    notes="Shipment created for multi-forwarder RFQ comparison.",
                    updated_at=now,
                ),
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.QUOTATION_SUBMITTED,
                    responsible_provider_id="PRV-FF-A",
                    responsible_provider_name="NordicBridge Logistics Pvt. Ltd.",
                    responsible_role="freight_forwarder",
                    updated_by_user_id="USR-FF-A",
                    notes="Three forwarder quotations ready for exporter comparison.",
                    updated_at=now,
                ),
            ],
            assigned_providers={},
            created_at=now,
            updated_at=now,
        ),
        EcosystemShipmentRecord(
            shipment_id="EXP-2026-0429",
            transport_mode=ShipmentTransportMode.AIR_FREIGHT,
            shipment_name="Sterile Diagnostic Reagent Kits — MAA to DXB Air Express",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            origin="Chennai, Tamil Nadu",
            origin_port="Chennai International Airport (MAA)",
            destination="Dubai, UAE",
            destination_port="Dubai International Air Cargo (DXB)",
            cargo_name="Temperature-Controlled Diagnostic Reagents",
            cargo_type="Temperature-Controlled",
            hs_code="3822.19",
            packages_count=64,
            gross_weight_kg=1860.0,
            chargeable_weight_kg=2100.0,
            dimensions_cm="60 x 40 x 45 cm (64 boxes)",
            container_type="Active Thermal Air ULD (RKN)",
            cargo_ready_date="2026-06-18",
            required_service_date="2026-06-20",
            shipper_details="Southern Spice & Biotech Export Desk, Chennai",
            consignee_details="Emirates Botanicals & Diagnostics Trading LLC, Dubai",
            is_dangerous_goods=False,
            special_handling="2°C to 8°C CoolCell priority tarmac transfer",
            current_milestone=ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
            milestone_history=[
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
                    responsible_provider_id=None,
                    responsible_provider_name="Southern Spice & Herb Exports Pvt. Ltd.",
                    responsible_role="exporter",
                    updated_by_user_id="USR-EXPORTER-01",
                    notes="Air freight consignment created for MAA -> DXB corridor.",
                    updated_at=now,
                ),
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
                    responsible_provider_id="PRV-AL-1",
                    responsible_provider_name="Emirates SkyCargo (Demo Carrier)",
                    responsible_role="airline",
                    updated_by_user_id="USR-AL-1",
                    notes="Confirmed flight EK-545 space allocation for RKN ULD.",
                    updated_at=now,
                ),
            ],
            assigned_providers={
                ProviderCategory.FREIGHT_FORWARDER.value: AssignedProviderSlot(
                    category=ProviderCategory.FREIGHT_FORWARDER,
                    provider_id="PRV-FF-A",
                    provider_user_id="USR-FF-A",
                    company_name="NordicBridge Logistics Pvt. Ltd.",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.AIRLINE.value: AssignedProviderSlot(
                    category=ProviderCategory.AIRLINE,
                    provider_id="PRV-AL-1",
                    provider_user_id="USR-AL-1",
                    company_name="Emirates SkyCargo (Demo Carrier)",
                    assigned_by="USR-FF-A",
                    assigned_at=now,
                ),
                ProviderCategory.GROUND_HANDLER.value: AssignedProviderSlot(
                    category=ProviderCategory.GROUND_HANDLER,
                    provider_id="PRV-GH-1",
                    provider_user_id="USR-GH-1",
                    company_name="AAICLAS Air Cargo Terminal & Ground Handling",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.CUSTOMS_BROKER.value: AssignedProviderSlot(
                    category=ProviderCategory.CUSTOMS_BROKER,
                    provider_id="PRV-CB-1",
                    provider_user_id="USR-CB-1",
                    company_name="Meridian Customs & Trade Advisory",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.TRANSPORTER.value: AssignedProviderSlot(
                    category=ProviderCategory.TRANSPORTER,
                    provider_id="PRV-TR-1",
                    provider_user_id="USR-TR-1",
                    company_name="Deccan Haulage & Cold Chain Fleet",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.DESTINATION_AGENT.value: AssignedProviderSlot(
                    category=ProviderCategory.DESTINATION_AGENT,
                    provider_id="PRV-DA-1",
                    provider_user_id="USR-DA-1",
                    company_name="Al Maktoum Air Cargo & Destination Agents",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
                ProviderCategory.IMPORTER.value: AssignedProviderSlot(
                    category=ProviderCategory.IMPORTER,
                    provider_id="PRV-IM-1",
                    provider_user_id="USR-IM-1",
                    company_name="Emirates Botanicals & Diagnostics Trading LLC",
                    assigned_by="USR-EXPORTER-01",
                    assigned_at=now,
                ),
            },
            created_at=now,
            updated_at=now,
        ),
    ]

    service_requests = [
        ServiceRequestRecord(
            request_id="SRQ-SEED-419A",
            shipment_id="EXP-2026-0419",
            shipment_name="Coimbatore Organic Cotton Textiles Lot",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            service_category=ServiceCategory.FREIGHT_QUOTATION,
            provider_id="PRV-FF-A",
            provider_user_id="USR-FF-A",
            provider_name="NordicBridge Logistics Pvt. Ltd.",
            origin="Tuticorin Port (INTUT)",
            destination="Port of Hamburg (DEHAM)",
            cargo_summary="Woven Organic Cotton Textiles · 12,200 kg · 40ft High Cube",
            required_service_date="2026-05-24",
            additional_instructions="Direct Hamburg sailing preferred with moisture-proof liner.",
            status=ServiceRequestStatus.QUOTATION_SUBMITTED,
            provider_response_note="Quotation submitted for Tuticorin–Hamburg express loop.",
            created_at=now,
            updated_at=now,
        ),
        ServiceRequestRecord(
            request_id="SRQ-SEED-419B",
            shipment_id="EXP-2026-0419",
            shipment_name="Coimbatore Organic Cotton Textiles Lot",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            service_category=ServiceCategory.FREIGHT_QUOTATION,
            provider_id="PRV-FF-B",
            provider_user_id="USR-FF-B",
            provider_name="Coromandel Global Freight",
            origin="Tuticorin Port (INTUT)",
            destination="Port of Hamburg (DEHAM)",
            cargo_summary="Woven Organic Cotton Textiles · 12,200 kg · 40ft High Cube",
            required_service_date="2026-05-24",
            additional_instructions="Direct Hamburg sailing preferred with moisture-proof liner.",
            status=ServiceRequestStatus.QUOTATION_SUBMITTED,
            provider_response_note="Priority Hamburg allocation included.",
            created_at=now,
            updated_at=now,
        ),
        ServiceRequestRecord(
            request_id="SRQ-SEED-419C",
            shipment_id="EXP-2026-0419",
            shipment_name="Coimbatore Organic Cotton Textiles Lot",
            exporter_id="USR-EXPORTER-01",
            exporter_name="Southern Spice & Herb Exports Pvt. Ltd.",
            service_category=ServiceCategory.FREIGHT_QUOTATION,
            provider_id="PRV-FF-C",
            provider_user_id="USR-FF-C",
            provider_name="Apex Meridian Shipping & Forwarding",
            origin="Tuticorin Port (INTUT)",
            destination="Port of Hamburg (DEHAM)",
            cargo_summary="Woven Organic Cotton Textiles · 12,200 kg · 40ft High Cube",
            required_service_date="2026-05-24",
            additional_instructions="Direct Hamburg sailing preferred with moisture-proof liner.",
            status=ServiceRequestStatus.QUOTATION_SUBMITTED,
            provider_response_note="Economy Colombo transshipment option submitted.",
            created_at=now,
            updated_at=now,
        ),
    ]

    quotations = [
        QuotationRecord(
            quotation_id="QT-SEED-01",
            service_request_id="SRQ-SEED-418A",
            shipment_id="EXP-2026-0418",
            provider_id="PRV-FF-A",
            provider_user_id="USR-FF-A",
            provider_name="NordicBridge Logistics Pvt. Ltd.",
            currency="INR",
            total_cost=45000.0,
            transit_time_days=23,
            service_details="Chennai -> Rotterdam Direct Reefer Service + VGM Coordination",
            included_charges=["Origin THC", "Bill of Lading Fee", "VGM Filing"],
            excluded_charges=["Destination Customs Duty", "Marine Insurance"],
            validity_until="2026-06-30",
            terms="Payment within 15 days of B/L issuance.",
            status=QuotationStatus.ACCEPTED,
            created_at=now,
            decided_at=now,
        ),
        QuotationRecord(
            quotation_id="QT-SEED-419A",
            service_request_id="SRQ-SEED-419A",
            shipment_id="EXP-2026-0419",
            provider_id="PRV-FF-A",
            provider_user_id="USR-FF-A",
            provider_name="NordicBridge Logistics Pvt. Ltd.",
            currency="INR",
            total_cost=45000.0,
            transit_time_days=24,
            service_details="Tuticorin -> Hamburg Direct FCL with Moisture Barrier Prep",
            included_charges=["Origin THC", "Seal & VGM", "Carrier Booking Desk"],
            excluded_charges=["Origin Trucking", "Customs Duty"],
            validity_until="2026-06-30",
            terms="14 days free detention at Hamburg.",
            status=QuotationStatus.SUBMITTED,
            created_at=now,
        ),
        QuotationRecord(
            quotation_id="QT-SEED-419B",
            service_request_id="SRQ-SEED-419B",
            shipment_id="EXP-2026-0419",
            provider_id="PRV-FF-B",
            provider_user_id="USR-FF-B",
            provider_name="Coromandel Global Freight",
            currency="INR",
            total_cost=48000.0,
            transit_time_days=21,
            service_details="Priority Express Loop Tuticorin -> Hamburg + Guaranteed Slot",
            included_charges=["Origin THC", "Priority Slot Guarantee", "Electronic B/L"],
            excluded_charges=["Port Demurrage beyond 7 days"],
            validity_until="2026-06-30",
            terms="Priority rolling protection included.",
            status=QuotationStatus.SUBMITTED,
            created_at=now,
        ),
        QuotationRecord(
            quotation_id="QT-SEED-419C",
            service_request_id="SRQ-SEED-419C",
            shipment_id="EXP-2026-0419",
            provider_id="PRV-FF-C",
            provider_user_id="USR-FF-C",
            provider_name="Apex Meridian Shipping & Forwarding",
            currency="INR",
            total_cost=42000.0,
            transit_time_days=28,
            service_details="Economy Consolidation via Colombo Transshipment",
            included_charges=["Origin CFS Stuffing", "Ocean Freight Base"],
            excluded_charges=["Destination THC", "VGM Inspection"],
            validity_until="2026-06-25",
            terms="Standard MSME economy terms; transshipment subject to feeder sync.",
            status=QuotationStatus.SUBMITTED,
            created_at=now,
        ),
    ]

    documents = [
        EcosystemDocumentRecord(
            document_id="EDOC-SEED-01",
            shipment_id="EXP-2026-0418",
            document_type=EcosystemDocumentType.COMMERCIAL_INVOICE,
            file_name="CI_EXP_2026_0418_SouthernSpice.pdf",
            mime_type="application/pdf",
            file_size_bytes=245120,
            version=1,
            status=EcosystemDocumentStatus.APPROVED,
            uploaded_by_user_id="USR-EXPORTER-01",
            uploaded_by_name="Southern Spice & Herb Exports Pvt. Ltd.",
            uploaded_by_role="exporter",
            uploaded_at=now,
            summary="Commercial Invoice INV-SS-2026-0418 for 18,400 kg Malabar Black Pepper (EUR 64,200).",
            review_note="Verified against packing list and HS code 0904.11.",
            allowed_categories=[ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        ),
        EcosystemDocumentRecord(
            document_id="EDOC-SEED-02",
            shipment_id="EXP-2026-0418",
            document_type=EcosystemDocumentType.PACKING_LIST,
            file_name="PL_EXP_2026_0418_360Bags.pdf",
            mime_type="application/pdf",
            file_size_bytes=182400,
            version=1,
            status=EcosystemDocumentStatus.APPROVED,
            uploaded_by_user_id="USR-EXPORTER-01",
            uploaded_by_name="Southern Spice & Herb Exports Pvt. Ltd.",
            uploaded_by_role="exporter",
            uploaded_at=now,
            summary="360 moisture-sealed woven bags across 1x20ft Reefer container.",
            allowed_categories=[
                ProviderCategory.FREIGHT_FORWARDER,
                ProviderCategory.CUSTOMS_BROKER,
                ProviderCategory.WAREHOUSE,
            ],
        ),
        EcosystemDocumentRecord(
            document_id="EDOC-SEED-03",
            shipment_id="EXP-2026-0418",
            document_type=EcosystemDocumentType.LET_EXPORT_ORDER,
            file_name="LEO_INMAA_2026_881204.pdf",
            mime_type="application/pdf",
            file_size_bytes=139800,
            version=1,
            status=EcosystemDocumentStatus.APPROVED,
            uploaded_by_user_id="USR-CB-1",
            uploaded_by_name="Meridian Customs & Trade Advisory",
            uploaded_by_role="customs_broker",
            uploaded_at=now,
            summary="ICEGATE Let Export Order recorded by licensed Customs Broker.",
            allowed_categories=[
                ProviderCategory.FREIGHT_FORWARDER,
                ProviderCategory.CUSTOMS_BROKER,
                ProviderCategory.SHIPPING_LINE,
            ],
            requires_authorized_external_issuance=True,
            issuance_notice=DOCUMENT_RULES[EcosystemDocumentType.LET_EXPORT_ORDER]["external_issuer_note"],
        ),
    ]

    warehouse_ops = [
        WarehouseOperationRecord(
            operation_id="WOP-SEED-01",
            shipment_id="EXP-2026-0418",
            provider_id="PRV-WH-1",
            provider_name="Ennore CFS & Temperature-Controlled Warehouse",
            operation_type="cargo_receiving",
            bay_location="Ennore Cold-Bay C2",
            packages_received=360,
            temperature_c=16.5,
            humidity_pct=52.0,
            storage_status="released",
            remarks="360 bags stuffed into MSCU4829104 under dry humidity threshold.",
            recorded_by_user_id="USR-WH-1",
            recorded_at=now,
        )
    ]

    messages = [
        ShipmentCommunicationMessage(
            message_id="MSG-SEED-01",
            shipment_id="EXP-2026-0418",
            sender_user_id="USR-CB-1",
            sender_name="Meridian Customs & Trade Advisory",
            sender_role="customs_broker",
            message_type="chat",
            body="Export LEO cleared on ICEGATE for EXP-2026-0418. Shipping line cleared for loading.",
            created_at=now,
        )
    ]

    return EcosystemPersistedState(
        providers=providers,
        shipments=shipments,
        service_requests=service_requests,
        quotations=quotations,
        documents=documents,
        warehouse_operations=warehouse_ops,
        air_bookings=[
            AirBookingRecord(
                air_booking_id="ABK-SEED-0429",
                shipment_id="EXP-2026-0429",
                airline_provider_id="PRV-AL-1",
                airline_user_id="USR-AL-1",
                airline_name="Emirates SkyCargo (Demo Carrier)",
                flight_number="EK-545",
                booking_reference="EK-BKG-0429",
                departure_airport="Chennai International Airport (MAA)",
                arrival_airport="Dubai International Air Cargo (DXB)",
                scheduled_departure="2026-06-20 04:15 IST",
                scheduled_arrival="2026-06-20 07:05 GST",
                space_status="confirmed",
                booking_status="confirmed",
                awb_number="176-77401922",
                mawb_number="176-77401922",
                tracking_provenance="manual_milestone",
                remarks="Seed demo air booking (manual status updates; live airline API not integrated).",
                updated_by_user_id="USR-AL-1",
                created_at=now,
                updated_at=now,
            )
        ],
        ground_handling_operations=[],
        messages=messages,
        notifications=[],
        activity=[
            ShipmentActivityEntry(
                activity_id="ACT-SEED-01",
                shipment_id="EXP-2026-0418",
                actor_user_id="USR-CB-1",
                actor_name="Meridian Customs & Trade Advisory",
                actor_role="customs_broker",
                action="MILESTONE_UPDATED",
                description="Updated shipment milestone to CUSTOMS_CLEARED.",
                created_at=now,
            )
        ],
    )


class EcosystemService:
    """Thread-safe persisted service for LogiConnect multi-provider collaboration."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        storage: Optional[DocumentStorageBackend] = None,
        storage_config: Optional[DocumentStorageConfig] = None,
        n8n_dispatcher: Optional[Any] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.storage_config = storage_config or DocumentStorageConfig.from_env()
        self.storage = storage or create_default_document_storage(self.storage_config.storage_dir)
        self._n8n_dispatcher = n8n_dispatcher
        self._lock = threading.RLock()
        self._state_path: Path = self.data_loader.state_dir / "ecosystem_state.json"

    def _load_state(self) -> EcosystemPersistedState:
        with self._lock:
            if getattr(self.data_loader, "backend", "json") in {"sqlite", "postgresql"}:
                raw = self.data_loader.load_ecosystem_state_dict(fallback_json_path=self._state_path)
                return EcosystemPersistedState(**raw)
            if not self._state_path.exists():
                return EcosystemPersistedState()
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
            return EcosystemPersistedState(**raw)

    def seed_demo_state(self, *, overwrite: bool = False) -> EcosystemPersistedState:
        """Explicitly populate demonstration records for dev/test scenarios (never runs at startup)."""
        with self._lock:
            seed = build_demo_seed_state()
            if overwrite or (getattr(self.data_loader, "backend", "json") == "json" and not self._state_path.exists()):
                self._save_state(seed)
                return seed
            state = self._load_state()
            existing_ids = {p.provider_id for p in state.providers}
            existing_shp_ids = {s.shipment_id for s in state.shipments}
            existing_abk_ids = {b.air_booking_id for b in state.air_bookings}
            for sp in seed.providers:
                if sp.provider_id not in existing_ids:
                    state.providers.append(sp)
            for ss in seed.shipments:
                if ss.shipment_id not in existing_shp_ids:
                    state.shipments.append(ss)
            for sb in seed.air_bookings:
                if sb.air_booking_id not in existing_abk_ids:
                    state.air_bookings.append(sb)
            self._save_state(state)
            return state

    def clear_demo_state(self) -> EcosystemPersistedState:
        """Reset operational ecosystem records while preserving genuine registered user/provider accounts."""
        with self._lock:
            current = self._load_state()
            cleaned = EcosystemPersistedState(
                users=list(current.users),
                providers=[
                    p
                    for p in current.providers
                    if not (
                        p.is_demo
                        or p.provider_id.startswith("PRV-DEMO-")
                        or (p.provider_id.startswith("PRV-") and p.user_id.startswith("USR-") and len(p.provider_id) <= 9)
                    )
                ],
            )
            self._save_state(cleaned)
            return cleaned

    def seed_demo_providers(self) -> Dict[str, Any]:
        """Idempotently insert the static DEMO provider dataset without touching genuine providers.

        Blocked in production (`APP_ENV=production`) so demo companies never enter production DBs.
        """
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        if app_env == "production":
            raise EcosystemValidationError(
                "Static demo provider seeding is disabled in production environments."
            )
        with self._lock:
            state = self._load_state()
            existing_ids = {p.provider_id for p in state.providers}
            added = 0
            skipped = 0
            for demo_prov in build_static_demo_providers():
                if demo_prov.provider_id in existing_ids:
                    skipped += 1
                    continue
                state.providers.append(demo_prov)
                existing_ids.add(demo_prov.provider_id)
                added += 1
            if added > 0:
                self._save_state(state)
            return {
                "inserted": added,
                "skipped_existing": skipped,
                "total_providers": len(state.providers),
                "total_demo_providers": sum(
                    1 for p in state.providers if p.is_demo or p.provider_id.startswith("PRV-DEMO-")
                ),
            }

    def clear_demo_providers(self) -> Dict[str, Any]:
        """Remove ONLY static demo providers while preserving all genuine users, providers & shipments."""
        with self._lock:
            state = self._load_state()
            before = len(state.providers)
            state.providers = [
                p
                for p in state.providers
                if not (
                    p.is_demo
                    or p.provider_id.startswith("PRV-DEMO-")
                    or (p.provider_id.startswith("PRV-") and p.user_id.startswith("USR-") and len(p.provider_id) <= 9)
                )
            ]
            removed = before - len(state.providers)
            if removed > 0:
                self._save_state(state)
            return {
                "removed": removed,
                "remaining_providers": len(state.providers),
            }

    def _save_state(self, state: EcosystemPersistedState) -> None:
        with self._lock:
            if getattr(self.data_loader, "backend", "json") in {"sqlite", "postgresql"}:
                self.data_loader.save_ecosystem_state_dict(state.model_dump(mode="json"))
                return
            self.data_loader.state_dir.mkdir(parents=True, exist_ok=True)
            serialized = json.dumps(state.model_dump(mode="json"), indent=2)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.data_loader.state_dir),
                prefix="ecosystem_state_",
                suffix=".tmp",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(serialized)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, self._state_path)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

    @staticmethod
    def _find_provider(state: EcosystemPersistedState, provider_id: str) -> ProviderAccount:
        for provider in state.providers:
            if provider.provider_id == provider_id:
                return provider
        raise EcosystemNotFoundError(f"Provider '{provider_id}' not found.")

    @staticmethod
    def _find_provider_by_user(state: EcosystemPersistedState, user_id: str) -> Optional[ProviderAccount]:
        for provider in state.providers:
            if provider.user_id == user_id:
                return provider
        return None

    @staticmethod
    def _find_shipment(state: EcosystemPersistedState, shipment_id: str) -> EcosystemShipmentRecord:
        for shipment in state.shipments:
            if shipment.shipment_id == shipment_id:
                return shipment
        raise EcosystemNotFoundError(f"Shipment '{shipment_id}' not found.")

    @staticmethod
    def _is_assigned_provider(shipment: EcosystemShipmentRecord, actor_user_id: str) -> Optional[AssignedProviderSlot]:
        for slot in shipment.assigned_providers.values():
            if slot.provider_user_id == actor_user_id:
                return slot
        return None

    def _require_shipment_participant(
        self,
        state: EcosystemPersistedState,
        shipment: EcosystemShipmentRecord,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> str:
        """Allow exporter owner, assigned service providers, or providers holding an open service request."""
        canonical = _canonical_role(actor_role)
        if shipment.exporter_id == actor_user_id:
            return "exporter"
        slot = self._is_assigned_provider(shipment, actor_user_id)
        if slot is not None:
            return CATEGORY_TO_CANONICAL_ROLE[slot.category]
        for req in state.service_requests:
            if req.shipment_id == shipment.shipment_id and req.provider_user_id == actor_user_id:
                if req.status not in {ServiceRequestStatus.REJECTED, ServiceRequestStatus.CLOSED}:
                    provider = self._find_provider_by_user(state, actor_user_id)
                    if provider:
                        return CATEGORY_TO_CANONICAL_ROLE[provider.category]
        raise EcosystemAccessError(
            f"User '{actor_user_id}' ({canonical}) is not authorized to access shipment '{shipment.shipment_id}'."
        )

    @staticmethod
    def _record_activity(
        state: EcosystemPersistedState,
        *,
        shipment_id: str,
        actor_user_id: str,
        actor_name: str,
        actor_role: str,
        action: str,
        description: str,
    ) -> None:
        state.activity.insert(
            0,
            ShipmentActivityEntry(
                activity_id=f"ACT-{uuid.uuid4().hex[:10].upper()}",
                shipment_id=shipment_id,
                actor_user_id=actor_user_id,
                actor_name=actor_name,
                actor_role=actor_role,
                action=action,
                description=description,
            ),
        )

    def _emit_notification(
        self,
        state: EcosystemPersistedState,
        *,
        recipient_user_id: str,
        recipient_role: str,
        shipment_id: str,
        category: str,
        title: str,
        message: str,
    ) -> None:
        notif_id = f"NTF-{uuid.uuid4().hex[:10].upper()}"
        state.notifications.insert(
            0,
            EcosystemNotificationRecord(
                notification_id=notif_id,
                recipient_user_id=recipient_user_id,
                recipient_role=recipient_role,
                shipment_id=shipment_id,
                category=category,
                title=title,
                message=message,
            ),
        )
        # Also persist into core data_loader if matching StakeholderRole exists
        try:
            role_enum = StakeholderRole(_canonical_role(recipient_role))
            core_record = NotificationRecord(
                notification_id=notif_id,
                update_id=f"UPD-ECO-{uuid.uuid4().hex[:8].upper()}",
                shipment_id=shipment_id,
                event_id=f"EVT-ECO-{uuid.uuid4().hex[:8].upper()}",
                recipient_user_id=recipient_user_id,
                recipient_role=role_enum,
                channel=NotificationChannel.IN_APP,
                title=title[:250],
                message=message[:1200],
                severity=UpdateSeverity.INFO,
                status=NotificationStatus.SENT,
                idempotency_key=f"eco:{notif_id}",
            )
            self.data_loader.save_notification_idempotent(core_record)
        except Exception:
            # Core store notification is best-effort; primary ecosystem inbox always persists.
            pass

        self._dispatch_n8n_partner_notification(
            state,
            notification_id=notif_id,
            recipient_user_id=recipient_user_id,
            recipient_role=recipient_role,
            shipment_id=shipment_id,
            category=category,
            title=title,
            message=message,
        )

    def _dispatch_n8n_partner_notification(
        self,
        state: EcosystemPersistedState,
        *,
        notification_id: str,
        recipient_user_id: str,
        recipient_role: str,
        shipment_id: str,
        category: str,
        title: str,
        message: str,
    ) -> None:
        """Route role-specific shipment notifications to n8n Cloud without exposing secrets."""
        event_group = _CATEGORY_TO_EVENT_GROUP.get(category)
        if not event_group:
            return

        cfg = N8nConfig.from_env()
        if not cfg.enabled and self._n8n_dispatcher is None:
            return

        provider = self._find_provider_by_user(state, recipient_user_id)
        user = next((u for u in state.users if u.user_id == recipient_user_id), None)
        recipient_email, source_tag = resolve_stakeholder_notification_email(
            provider, user=user, recipient_role=recipient_role
        )

        provider_id = provider.provider_id if provider else recipient_user_id
        provider_company = (
            provider.company_name
            if provider
            else (user.company if user else recipient_role)
        )
        is_demo_recipient = source_tag.startswith("demo_")

        if is_demo_recipient:
            allowed_events = get_allowed_demo_email_events()
            if event_group not in allowed_events:
                logger.info(
                    "n8n demo notification skipped (event_filtered): event=%s category=%s shipment=%s provider=%s",
                    event_group,
                    category,
                    shipment_id,
                    provider_id,
                )
                return

        if not recipient_email:
            logger.info(
                "n8n notification skipped: event=%s category=%s shipment=%s provider=%s reason=%s",
                event_group,
                category,
                shipment_id,
                provider_id,
                source_tag,
            )
            return

        workflow_type = (
            N8nWorkflowType.DOCUMENT_UPLOAD
            if event_group == "document"
            else N8nWorkflowType.SHIPMENT_UPDATE
        )
        payload: Dict[str, Any] = {
            "notification_id": notification_id,
            "shipment_id": shipment_id,
            "event_group": event_group,
            "category": category,
            "recipient_role": recipient_role,
            "recipient_provider_id": provider_id,
            "recipient_company": provider_company,
            "recipient_email": recipient_email,
            "recipient_source": source_tag,
            "is_demo_recipient": is_demo_recipient,
            "title": title,
            "message": message,
            "channels": ["gmail"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if self._n8n_dispatcher is not None:
            ok, _, err_msg = self._n8n_dispatcher(
                workflow_type=workflow_type,
                payload=payload,
                idempotency_key=f"eco-n8n:{notification_id}",
            )
        else:
            ok, _, err_msg = dispatch_n8n_webhook_payload(
                workflow_type=workflow_type,
                payload=payload,
                idempotency_key=f"eco-n8n:{notification_id}",
            )

        logger.info(
            "n8n partner notification event=%s category=%s shipment=%s provider=%s (%s) source=%s recipient=%s status=%s%s",
            event_group,
            category,
            shipment_id,
            provider_id,
            provider_company,
            source_tag,
            _mask_email(recipient_email),
            "dispatched" if ok else "not_delivered",
            f" detail={err_msg}" if err_msg else "",
        )

    def _resolve_actor_name(self, state: EcosystemPersistedState, user_id: str, fallback: str) -> str:
        user = next((u for u in state.users if u.user_id == user_id), None)
        if user:
            return user.company or user.name
        provider = self._find_provider_by_user(state, user_id)
        if provider:
            return provider.company_name
        return fallback

    # ------------------------------------------------------------------
    # Authentication & Organization Onboarding
    # ------------------------------------------------------------------
    @staticmethod
    def _to_public_user(user: RegisteredUserRecord) -> AuthUserPublic:
        return AuthUserPublic(
            user_id=user.user_id,
            email=user.email,
            name=user.name,
            company=user.company,
            role=user.role,
            title=user.title,
            phone=user.phone,
            location=user.location,
            country=user.country,
            provider_id=user.provider_id,
            created_at=user.created_at,
        )

    def register_user(
        self, payload: AuthRegisterRequest
    ) -> Tuple[AuthUserPublic, Optional[ProviderAccount]]:
        clean_email = payload.email.strip().lower()
        canonical_role = _canonical_role(payload.role)
        if canonical_role == "admin":
            raise EcosystemAccessError("Administrator accounts cannot be self-registered publicly.")
        with self._lock:
            state = self._load_state()
            if any(u.email.lower() == clean_email for u in state.users):
                raise EcosystemValidationError(
                    f"An account for '{clean_email}' is already registered."
                )

            prefix = "EXP" if canonical_role == "exporter" else canonical_role[:3].upper()
            user_id = f"USR-{prefix}-{uuid.uuid4().hex[:8].upper()}"
            pw_hash, pw_salt = _hash_password(payload.password)

            provider_account: Optional[ProviderAccount] = None
            provider_id: Optional[str] = None
            category = _CANONICAL_ROLE_TO_CATEGORY.get(canonical_role)
            if category is not None:
                initials = "".join(part[0].upper() for part in payload.company.split()[:2]) or "LC"
                provider_id = f"PRV-{category.value[:2].upper()}-{uuid.uuid4().hex[:6].upper()}"
                default_modes = payload.supported_modes
                if category == ProviderCategory.SHIPPING_LINE:
                    default_modes = ["SEA_FREIGHT"]
                elif category in {ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER}:
                    default_modes = ["AIR_FREIGHT"]
                provider_account = ProviderAccount(
                    provider_id=provider_id,
                    user_id=user_id,
                    role=canonical_role,
                    company_name=payload.company.strip(),
                    logo_initials=initials,
                    category=category,
                    location=(payload.location or "Chennai").strip(),
                    country=(payload.country or "India").strip(),
                    latitude=13.0827,
                    longitude=80.2707,
                    services_offered=payload.services_offered or [category.value.replace("_", " ").title()],
                    supported_modes=default_modes,
                    operating_regions=payload.operating_regions or [(payload.location or "India").strip()],
                    trade_lanes=payload.trade_lanes,
                    supported_cargo_types=payload.supported_cargo_types or ["General Cargo"],
                    available_vehicle_types=payload.available_vehicle_types,
                    max_vehicle_capacity_kg=payload.max_vehicle_capacity_kg,
                    is_available=payload.is_available,
                    availability_note=payload.availability_note.strip(),
                    contact_name=payload.name.strip(),
                    contact_email=clean_email,
                    contact_phone=(payload.phone or "").strip(),
                    verification_status=VerificationStatusEnum.PENDING_VERIFICATION,
                    rating=None,
                    rating_source="none",
                    review_count=0,
                    reviews=[],
                    completed_jobs_count=0,
                )
                state.providers.append(provider_account)

            user_record = RegisteredUserRecord(
                user_id=user_id,
                email=clean_email,
                password_hash=pw_hash,
                password_salt=pw_salt,
                name=payload.name.strip(),
                company=payload.company.strip(),
                role=canonical_role,
                title=(payload.title or "Operations Lead").strip(),
                phone=(payload.phone or "").strip(),
                location=(payload.location or "").strip(),
                country=(payload.country or "India").strip(),
                provider_id=provider_id,
            )
            state.users.append(user_record)
            self._save_state(state)
            return self._to_public_user(user_record), provider_account

    def create_admin_user_internal(
        self,
        *,
        email: str,
        password: str,
        name: str,
        company: str = "LogiConnect Platform Governance",
    ) -> AuthUserPublic:
        """Internal/CLI provisioning for Administrator accounts (never exposed via public signup)."""
        clean_email = email.strip().lower()
        with self._lock:
            state = self._load_state()
            existing = next((u for u in state.users if u.email.lower() == clean_email), None)
            if existing is not None:
                if existing.role != "admin":
                    raise EcosystemValidationError(f"User '{clean_email}' already exists with non-admin role.")
                return self._to_public_user(existing)
            pw_hash, pw_salt = _hash_password(password)
            user_record = RegisteredUserRecord(
                user_id=f"USR-ADM-{uuid.uuid4().hex[:8].upper()}",
                email=clean_email,
                password_hash=pw_hash,
                password_salt=pw_salt,
                name=name.strip(),
                company=company.strip(),
                role="admin",
                title="Platform Administrator",
                location="Chennai",
                country="India",
            )
            state.users.append(user_record)
            self._save_state(state)
            return self._to_public_user(user_record)

    def authenticate_user(
        self, payload: AuthLoginRequest
    ) -> Tuple[AuthUserPublic, Optional[ProviderAccount]]:
        clean_email = payload.email.strip().lower()
        with self._lock:
            state = self._load_state()
            user = next((u for u in state.users if u.email.lower() == clean_email), None)
            if user is None:
                raise EcosystemAccessError("Invalid email or password.")
            expected_hash, _ = _hash_password(payload.password, user.password_salt)
            if not hmac.compare_digest(expected_hash, user.password_hash):
                raise EcosystemAccessError("Invalid email or password.")
            provider = self._find_provider_by_user(state, user.user_id)
            return self._to_public_user(user), provider

    def update_user_profile(
        self, user_id: str, payload: UserProfileUpdateRequest
    ) -> Tuple[AuthUserPublic, Optional[ProviderAccount]]:
        with self._lock:
            state = self._load_state()
            user = next((u for u in state.users if u.user_id == user_id), None)
            if user is None:
                raise EcosystemNotFoundError(f"User '{user_id}' not found.")
            if payload.name is not None:
                user.name = payload.name.strip()
            if payload.company is not None:
                user.company = payload.company.strip()
            if payload.title is not None:
                user.title = payload.title.strip()
            if payload.phone is not None:
                user.phone = payload.phone.strip()
            if payload.location is not None:
                user.location = payload.location.strip()
            if payload.country is not None:
                user.country = payload.country.strip()

            provider = self._find_provider_by_user(state, user.user_id)
            if provider is not None:
                if payload.company is not None:
                    provider.company_name = user.company
                    provider.logo_initials = (
                        "".join(part[0].upper() for part in user.company.split()[:2]) or "LC"
                    )
                if payload.name is not None:
                    provider.contact_name = user.name
                if payload.phone is not None:
                    provider.contact_phone = user.phone
                if payload.location is not None:
                    provider.location = user.location
                if payload.country is not None:
                    provider.country = user.country
                if payload.services_offered is not None:
                    provider.services_offered = payload.services_offered
                if payload.supported_modes is not None:
                    provider.supported_modes = payload.supported_modes
                if payload.operating_regions is not None:
                    provider.operating_regions = payload.operating_regions
                if payload.trade_lanes is not None:
                    provider.trade_lanes = payload.trade_lanes
                if payload.supported_cargo_types is not None:
                    provider.supported_cargo_types = payload.supported_cargo_types
                if payload.available_vehicle_types is not None:
                    provider.available_vehicle_types = payload.available_vehicle_types
                if payload.max_vehicle_capacity_kg is not None:
                    provider.max_vehicle_capacity_kg = payload.max_vehicle_capacity_kg
                if payload.is_available is not None:
                    provider.is_available = payload.is_available
                if payload.availability_note is not None:
                    provider.availability_note = payload.availability_note.strip()

            self._save_state(state)
            return self._to_public_user(user), provider

    # ------------------------------------------------------------------
    # Provider Directory & Rule-Based Smart Partner Matching
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_place_tokens(raw_place: Optional[str]) -> List[str]:
        if not raw_place:
            return []
        cleaned = re.sub(r"\([^)]*\)", " ", raw_place.lower())
        noise = {"port", "of", "international", "airport", "cargo", "terminal", "india", "hub", "city", "icd"}
        tokens = [
            tok.strip()
            for tok in re.split(r"[,/\-\s]+", cleaned)
            if len(tok.strip()) >= 3 and tok.strip() not in noise
        ]
        # Map common alternative Indian port spellings
        alias_map = {
            "cochin": "kochi",
            "thoothukudi": "tuticorin",
            "jnpt": "mumbai",
            "nhava": "mumbai",
            "sheva": "mumbai",
            "sahar": "mumbai",
            "madras": "chennai",
            "vizag": "visakhapatnam",
            "bangalore": "bengaluru",
            "new": "delhi",
        }
        expanded = list(tokens)
        for t in tokens:
            if t in alias_map and alias_map[t] not in expanded:
                expanded.append(alias_map[t])
        return expanded

    @classmethod
    def _provider_covers_place(cls, provider: ProviderAccount, query_place: Optional[str]) -> bool:
        tokens = cls._extract_place_tokens(query_place)
        if not tokens:
            return False
        haystack = " | ".join(
            [
                provider.location.lower(),
                provider.country.lower(),
                *[loc.lower() for loc in provider.service_locations],
                *[reg.lower() for reg in provider.operating_regions],
                *[lane.lower() for lane in provider.trade_lanes],
            ]
        )
        return any(tok in haystack for tok in tokens)

    @staticmethod
    def _normalize_cargo_token(raw_cargo: str) -> str:
        c = raw_cargo.strip().lower()
        synonyms = {
            "spices": "agricultural & food products",
            "agri": "agricultural & food products",
            "food": "agricultural & food products",
            "perishable": "perishable cargo",
            "temperature": "temperature-controlled cargo",
            "reefer": "temperature-controlled cargo",
            "cold": "temperature-controlled cargo",
            "pharma": "pharmaceuticals & medical supplies",
            "medical": "pharmaceuticals & medical supplies",
            "machinery": "industrial machinery & components",
            "industrial": "industrial machinery & components",
            "textile": "textiles & apparel",
            "apparel": "textiles & apparel",
            "garment": "textiles & apparel",
            "electronic": "electronics & energy systems",
            "chemical": "chemicals & specialty materials",
            "dangerous": "dangerous goods",
            "dg": "dangerous goods",
            "hazmat": "dangerous goods",
            "fragile": "fragile cargo",
        }
        for key, canonical in synonyms.items():
            if key in c and len(c) < 18:
                return canonical
        return c

    def list_providers(
        self,
        *,
        category: Optional[ProviderCategory] = None,
        search: Optional[str] = None,
        location: Optional[str] = None,
        service_type: Optional[str] = None,
        trade_lane: Optional[str] = None,
        cargo_type: Optional[str] = None,
        origin: Optional[str] = None,
        destination: Optional[str] = None,
        transport_mode: Optional[str] = None,
        weight_kg: Optional[float] = None,
        vehicle_type: Optional[str] = None,
        special_handling: Optional[str] = None,
        service_category: Optional[ServiceCategory] = None,
    ) -> ProviderDirectoryResponse:
        state = self._load_state()
        results: List[ProviderMatchResult] = []
        q = (search or "").strip().lower()
        loc_q = (location or "").strip().lower()
        srv_q = (service_type or "").strip().lower()
        lane_q = (trade_lane or "").strip().lower()
        cargo_q = self._normalize_cargo_token(cargo_type or "")
        orig_q = (origin or "").strip().lower()
        dest_q = (destination or "").strip().lower()
        veh_q = (vehicle_type or "").strip().lower()
        spec_q = (special_handling or "").strip().lower()
        raw_mode = (
            transport_mode.value if isinstance(transport_mode, ShipmentTransportMode) else (transport_mode or "")
        ).strip().upper()
        is_road_mode = raw_mode in {"ROAD_TRANSPORT", "ROAD", "ROAD FREIGHT"}
        mode_val = raw_mode if raw_mode in {"SEA_FREIGHT", "AIR_FREIGHT"} else None
        req_cat_from_srv = SERVICE_TO_PROVIDER_CATEGORY.get(service_category) if service_category else None
        effective_category = category or req_cat_from_srv

        for provider in state.providers:
            if effective_category and provider.category != effective_category:
                continue
            if is_road_mode and provider.category != ProviderCategory.TRANSPORTER:
                continue
            if mode_val and mode_val not in provider.supported_modes:
                continue
            if weight_kg is not None and provider.max_vehicle_capacity_kg is not None:
                if provider.max_vehicle_capacity_kg < weight_kg:
                    continue
            if veh_q and provider.available_vehicle_types:
                if not any(veh_q in v.lower() for v in provider.available_vehicle_types):
                    continue
            if q and q not in provider.company_name.lower() and q not in provider.location.lower() and q not in provider.description.lower():
                continue
            if loc_q and not self._provider_covers_place(provider, location):
                continue
            if srv_q and not any(
                srv_q in s.lower()
                for s in [*provider.services_offered, *provider.special_handling_capabilities]
            ):
                continue
            if lane_q and not any(lane_q in l.lower() for l in provider.trade_lanes):
                continue
            # Strict cargo category exclusion: do NOT match General Cargo to specialized cargo requirements
            if cargo_q:
                provider_cargos = [self._normalize_cargo_token(c) for c in provider.supported_cargo_types]
                if not any(
                    cargo_q in pc or pc in cargo_q
                    for pc in provider_cargos
                ):
                    continue
            if spec_q:
                handling_pool = [
                    h.lower()
                    for h in [*provider.special_handling_capabilities, *provider.services_offered]
                ]
                if not any(spec_q in h or h in spec_q for h in handling_pool):
                    continue

            # Rule-based Smart Partner Matching score (separate from verification_status & ratings)
            score = 0
            reasons: List[str] = []
            if is_road_mode:
                score += 20
                reasons.append("Supports road cargo transportation.")
            elif mode_val and mode_val in provider.supported_modes:
                score += 20
                reasons.append(
                    "Supports sea freight." if mode_val == "SEA_FREIGHT" else "Supports air cargo."
                )

            if effective_category:
                score += 15
                reasons.append("Provides the requested logistics service.")

            if cargo_q:
                score += 25
                reasons.append(f"Supports your selected cargo category ({cargo_type}).")

            orig_matched = bool(orig_q and self._provider_covers_place(provider, origin))
            dest_matched = bool(dest_q and self._provider_covers_place(provider, destination))
            if orig_matched and dest_matched:
                score += 50
                reasons.append("Matches your origin and destination.")
            elif orig_matched:
                score += 25
                reasons.append(f"Covers origin location ({origin}).")
            elif dest_matched:
                score += 25
                reasons.append(f"Covers destination location ({destination}).")

            if lane_q and any(lane_q in lane.lower() for lane in provider.trade_lanes):
                score += 15
                reasons.append("Exact trade lane coverage.")

            if spec_q:
                score += 15
                reasons.append(f"Has the required handling capability ({special_handling}).")

            if weight_kg is not None and provider.max_vehicle_capacity_kg is not None and provider.max_vehicle_capacity_kg >= weight_kg:
                score += 15
                reasons.append(f"Vehicle capacity up to {provider.max_vehicle_capacity_kg:g} kg.")

            if provider.is_available:
                score += 10
                reasons.append("Currently marked as available.")

            if provider.rating is not None and provider.rating >= 4.0:
                score += 10
                src_note = "Demo sample data" if provider.rating_is_demo else provider.rating_source
                reasons.append(f"Rated {provider.rating:.1f}/5 ({src_note}).")

            if provider.completed_jobs_count > 0:
                score += min(10, provider.completed_jobs_count // 10 + 2)
                demo_tag = "demo sample" if provider.is_demo else "recorded"
                reasons.append(f"{provider.completed_jobs_count} completed shipment(s) ({demo_tag}).")

            if not (cargo_q or orig_q or dest_q or lane_q or mode_val or is_road_mode or weight_kg or spec_q):
                if len(provider.trade_lanes) >= 2:
                    score += 55
                    reasons.append("Multi-corridor service coverage.")

            is_recommended = score >= 45
            results.append(
                ProviderMatchResult(
                    provider=provider,
                    is_recommended=is_recommended,
                    match_score=score,
                    match_reasons=reasons,
                )
            )

        results.sort(
            key=lambda item: (
                item.is_recommended,
                item.match_score,
                item.provider.rating or 0.0,
                item.provider.completed_jobs_count,
            ),
            reverse=True,
        )
        return ProviderDirectoryResponse(total=len(results), providers=results)

    def register_provider(self, payload: ProviderRegisterRequest, *, actor_user_id: Optional[str] = None) -> ProviderAccount:
        state = self._load_state()
        initials = "".join(part[0].upper() for part in payload.company_name.split()[:2]) or "LC"
        user_id = actor_user_id or payload.user_id or f"USR-{payload.category.value[:3].upper()}-{uuid.uuid4().hex[:6].upper()}"
        default_modes = payload.supported_modes
        if payload.category == ProviderCategory.SHIPPING_LINE:
            default_modes = ["SEA_FREIGHT"]
        elif payload.category in {ProviderCategory.AIRLINE, ProviderCategory.GROUND_HANDLER}:
            default_modes = ["AIR_FREIGHT"]
        new_provider = ProviderAccount(
            provider_id=f"PRV-{payload.category.value[:2].upper()}-{uuid.uuid4().hex[:6].upper()}",
            user_id=user_id,
            role=CATEGORY_TO_CANONICAL_ROLE[payload.category],
            company_name=payload.company_name.strip(),
            logo_initials=initials,
            category=payload.category,
            location=payload.location.strip(),
            country=payload.country.strip(),
            latitude=payload.latitude if payload.latitude is not None else 13.0827,
            longitude=payload.longitude if payload.longitude is not None else 80.2707,
            services_offered=payload.services_offered or [payload.category.value.replace("_", " ").title()],
            supported_modes=default_modes,
            operating_regions=payload.operating_regions or [payload.location.strip()],
            trade_lanes=payload.trade_lanes,
            supported_cargo_types=payload.supported_cargo_types or ["General Cargo"],
            available_vehicle_types=payload.available_vehicle_types,
            max_vehicle_capacity_kg=payload.max_vehicle_capacity_kg,
            is_available=payload.is_available,
            availability_note=payload.availability_note.strip(),
            contact_name=payload.contact_name.strip(),
            contact_email=payload.contact_email.strip().lower(),
            contact_phone=payload.contact_phone.strip(),
            # Never fabricate verification or ratings for newly registered accounts
            verification_status=VerificationStatusEnum.PENDING_VERIFICATION,
            rating=None,
            rating_source="none",
            review_count=0,
            reviews=[],
            completed_jobs_count=0,
        )
        state.providers.append(new_provider)
        self._save_state(state)
        return new_provider

    def add_provider_review(
        self,
        provider_id: str,
        payload: ProviderReviewCreateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ProviderAccount:
        canonical = _canonical_role(actor_role)
        if canonical not in {"exporter", "freight_forwarder"}:
            raise EcosystemAccessError("Only Exporters or Freight Forwarders can submit partner reviews.")
        state = self._load_state()
        provider = self._find_provider(state, provider_id)
        if payload.shipment_id:
            shipment = self._find_shipment(state, payload.shipment_id)
            self._require_shipment_participant(state, shipment, actor_user_id, actor_role)

        for existing in provider.reviews:
            same_user = (
                existing.author_user_id == actor_user_id
                if existing.author_user_id is not None
                else False
            )
            if same_user and (existing.shipment_id or None) == (payload.shipment_id or None):
                raise EcosystemValidationError(
                    "Duplicate review blocked: you have already submitted a review for this provider and shipment."
                )

        author_name = self._resolve_actor_name(state, actor_user_id, actor_user_id)
        review = ProviderReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            author_user_id=actor_user_id,
            author_name=author_name,
            author_role=canonical,
            shipment_id=payload.shipment_id,
            rating=payload.rating,
            comment=payload.comment.strip(),
            source=payload.source,
            created_at=datetime.now(timezone.utc),
        )
        provider.reviews.insert(0, review)
        provider.review_count = len(provider.reviews)
        provider.rating = round(
            sum(r.rating for r in provider.reviews) / provider.review_count, 2
        )
        sources = {r.source for r in provider.reviews}
        provider.rating_source = "platform" if sources == {"platform"} else (
            "external" if sources == {"external"} else "platform"
        )
        self._save_state(state)
        return provider

    # ------------------------------------------------------------------
    # Provider & Admin Verification Workflow (Phase 5)
    # ------------------------------------------------------------------
    def get_my_provider_profile(self, *, actor_user_id: str) -> ProviderAccount:
        state = self._load_state()
        provider = self._find_provider_by_user(state, actor_user_id)
        if provider is None:
            raise EcosystemNotFoundError("No service provider profile is associated with this account.")
        return provider

    def submit_provider_verification(
        self,
        payload: ProviderVerificationSubmitRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ProviderAccount:
        canonical = _canonical_role(actor_role)
        if canonical in {"exporter", "admin"}:
            raise EcosystemAccessError("Only service provider accounts can submit verification credentials.")
        with self._lock:
            state = self._load_state()
            provider = self._find_provider_by_user(state, actor_user_id)
            if provider is None:
                raise EcosystemNotFoundError("Provider profile not found for your user account.")
            now = datetime.now(timezone.utc)
            provider.registration_number = payload.registration_number.strip()
            provider.tax_id = payload.tax_id.strip()
            provider.verification_notes = payload.verification_notes.strip()
            provider.verification_documents = list(payload.document_references)
            provider.verification_submitted_at = now
            provider.verification_status = VerificationStatusEnum.PENDING_VERIFICATION
            provider.verification_history.insert(
                0,
                VerificationHistoryEntry(
                    decision=VerificationStatusEnum.PENDING_VERIFICATION,
                    reviewer_user_id=actor_user_id,
                    reviewer_name=provider.company_name,
                    notes=payload.verification_notes.strip() or f"Submitted registration {provider.registration_number} for verification.",
                    decided_at=now,
                ),
            )
            # Notify admin accounts if present
            for admin_user in state.users:
                if _canonical_role(admin_user.role) == "admin":
                    self._emit_notification(
                        state,
                        recipient_user_id=admin_user.user_id,
                        recipient_role="admin",
                        shipment_id="VERIFICATION",
                        category="provider_verification_submitted",
                        title=f"Verification Submitted: {provider.company_name}",
                        message=f"{provider.company_name} ({provider.category.value}) submitted registration {provider.registration_number} for review.",
                    )
            self._save_state(state)
            return provider

    def admin_list_providers(
        self,
        *,
        actor_role: Optional[str],
        status_filter: Optional[str] = None,
    ) -> List[ProviderAccount]:
        if _canonical_role(actor_role) != "admin":
            raise EcosystemAccessError("Administrator privileges required to review provider verification queue.")
        state = self._load_state()
        providers = list(state.providers)
        if status_filter:
            target = status_filter.strip().lower()
            providers = [p for p in providers if p.verification_status.value.lower() == target]
        return providers

    def admin_verify_provider(
        self,
        provider_id: str,
        payload: AdminVerificationDecisionRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ProviderAccount:
        if _canonical_role(actor_role) != "admin":
            raise EcosystemAccessError("Only an authorized Administrator may approve or reject provider verification.")
        with self._lock:
            state = self._load_state()
            provider = self._find_provider(state, provider_id)
            reviewer_name = self._resolve_actor_name(state, actor_user_id, "Platform Administrator")
            now = datetime.now(timezone.utc)
            decision_enum = (
                VerificationStatusEnum.VERIFIED
                if payload.decision == "verified"
                else VerificationStatusEnum.REJECTED
            )
            notes = payload.notes.strip()
            if decision_enum == VerificationStatusEnum.REJECTED and not notes:
                notes = "Verification documents require correction or additional statutory details."
            provider.verification_status = decision_enum
            provider.verification_notes = notes or provider.verification_notes
            provider.verification_history.insert(
                0,
                VerificationHistoryEntry(
                    decision=decision_enum,
                    reviewer_user_id=actor_user_id,
                    reviewer_name=reviewer_name,
                    notes=notes,
                    decided_at=now,
                ),
            )
            self._emit_notification(
                state,
                recipient_user_id=provider.user_id,
                recipient_role=provider.role,
                shipment_id="VERIFICATION",
                category="provider_verification_result",
                title=(
                    f"Verification Approved: {provider.company_name}"
                    if decision_enum == VerificationStatusEnum.VERIFIED
                    else f"Verification Rejected: {provider.company_name}"
                ),
                message=(
                    f"Your organization '{provider.company_name}' has been verified by {reviewer_name}."
                    if decision_enum == VerificationStatusEnum.VERIFIED
                    else f"Verification for '{provider.company_name}' was rejected: {notes}"
                ),
            )
            self._save_state(state)
            return provider

    # ------------------------------------------------------------------
    # Shipments
    # ------------------------------------------------------------------
    def create_shipment(
        self,
        payload: EcosystemShipmentCreateRequest,
        *,
        exporter_user_id: str,
        exporter_role: Optional[str],
    ) -> EcosystemShipmentRecord:
        if _canonical_role(exporter_role) != "exporter":
            raise EcosystemAccessError("Only an Exporter may create a new export shipment.")
        if payload.origin_port.strip().lower() == payload.destination_port.strip().lower():
            raise EcosystemValidationError("Origin port/airport and destination port/airport cannot be identical.")
        if payload.transport_mode == ShipmentTransportMode.SEA_FREIGHT and not payload.container_type.strip():
            raise EcosystemValidationError("Container type is required for SEA_FREIGHT shipments.")
        state = self._load_state()
        shipment_id = payload.shipment_id or f"EXP-2026-{uuid.uuid4().hex[:4].upper()}"
        if any(s.shipment_id == shipment_id for s in state.shipments):
            raise EcosystemValidationError(f"Shipment '{shipment_id}' already exists.")
        exporter_name = payload.exporter_name or self._resolve_actor_name(state, exporter_user_id, exporter_user_id)
        now = datetime.now(timezone.utc)
        initial_stage = (
            ShipmentMilestoneStage.AIR_SHIPMENT_CREATED
            if payload.transport_mode == ShipmentTransportMode.AIR_FREIGHT
            else ShipmentMilestoneStage.SHIPMENT_CREATED
        )
        record = EcosystemShipmentRecord(
            shipment_id=shipment_id,
            transport_mode=payload.transport_mode,
            shipment_name=payload.shipment_name,
            exporter_id=exporter_user_id,
            exporter_name=exporter_name,
            origin=payload.origin,
            origin_port=payload.origin_port,
            destination=payload.destination,
            destination_port=payload.destination_port,
            cargo_name=payload.cargo_name,
            cargo_type=payload.cargo_type,
            hs_code=payload.hs_code,
            packages_count=payload.packages_count,
            gross_weight_kg=payload.gross_weight_kg,
            chargeable_weight_kg=payload.chargeable_weight_kg or payload.gross_weight_kg,
            dimensions_cm=payload.dimensions_cm,
            container_type=payload.container_type,
            service_mode_detail=payload.service_mode_detail,
            container_quantity=payload.container_quantity,
            cargo_ready_date=payload.cargo_ready_date,
            required_service_date=payload.required_service_date,
            preferred_vessel_date=payload.preferred_vessel_date,
            preferred_flight_date=payload.preferred_flight_date,
            shipper_details=payload.shipper_details,
            consignee_details=payload.consignee_details,
            is_dangerous_goods=payload.is_dangerous_goods,
            dg_un_number=payload.dg_un_number,
            special_handling=payload.special_handling,
            additional_instructions=payload.additional_instructions,
            quotation_status="pending",
            carrier_booking_status="pending",
            transport_assignment_status="pending",
            current_milestone=initial_stage,
            milestone_history=[
                MilestoneHistoryEntry(
                    stage=initial_stage,
                    responsible_provider_id=None,
                    responsible_provider_name=exporter_name,
                    responsible_role="exporter",
                    updated_by_user_id=exporter_user_id,
                    notes=f"{payload.transport_mode.value} shipment created in LogiConnect multi-provider ecosystem.",
                    updated_at=now,
                )
            ],
            assigned_providers={},
            created_at=now,
            updated_at=now,
        )
        state.shipments.insert(0, record)

        matching_forwarders = [
            p
            for p in state.providers
            if p.category == ProviderCategory.FREIGHT_FORWARDER
            and payload.transport_mode.value in p.supported_modes
        ]
        if matching_forwarders:
            self._emit_notification(
                state,
                recipient_user_id=exporter_user_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="recommendation_ready",
                title=f"{len(matching_forwarders)} Forwarder Recommendation(s) Ready",
                message=f"Found {len(matching_forwarders)} registered {payload.transport_mode.value.replace('_', ' ').title()} forwarder(s) for {shipment_id}.",
            )

        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=exporter_user_id,
            actor_name=exporter_name,
            actor_role="exporter",
            action="SHIPMENT_CREATED",
            description=f"Created shipment {shipment_id} ({payload.origin_port} -> {payload.destination_port}).",
        )
        self._save_state(state)
        return record

    def list_shipments_for_actor(
        self,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> List[EcosystemShipmentRecord]:
        state = self._load_state()
        visible: List[EcosystemShipmentRecord] = []
        for shipment in state.shipments:
            try:
                self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
                visible.append(shipment)
            except EcosystemAccessError:
                continue
        return visible

    def get_overview_for_actor(
        self,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemOverviewResponse:
        state = self._load_state()
        shipments = self.list_shipments_for_actor(actor_user_id=actor_user_id, actor_role=actor_role)
        shipment_ids = {s.shipment_id for s in shipments}
        canonical = _canonical_role(actor_role)

        assigned_ff_shipments = {
            s.shipment_id
            for s in shipments
            if (
                ProviderCategory.FREIGHT_FORWARDER.value in s.assigned_providers
                and s.assigned_providers[ProviderCategory.FREIGHT_FORWARDER.value].provider_user_id == actor_user_id
            )
        }
        requests = [
            req
            for req in state.service_requests
            if req.exporter_id == actor_user_id
            or req.provider_user_id == actor_user_id
            or (canonical == "freight_forwarder" and req.shipment_id in assigned_ff_shipments)
        ]
        quotations = [
            q
            for q in state.quotations
            if (q.shipment_id in shipment_ids and canonical == "exporter")
            or q.provider_user_id == actor_user_id
            or (
                canonical == "freight_forwarder"
                and q.shipment_id in assigned_ff_shipments
                and q.quotation_type == "transporter"
            )
        ]
        # Filter documents strictly by role & shipment assignment
        documents: List[EcosystemDocumentRecord] = []
        for doc in state.documents:
            if doc.shipment_id not in shipment_ids:
                continue
            shipment = self._find_shipment(state, doc.shipment_id)
            if self._can_view_document(shipment, doc, actor_user_id):
                documents.append(doc)

        warehouse_ops = [op for op in state.warehouse_operations if op.shipment_id in shipment_ids]
        air_bookings = [ab for ab in state.air_bookings if ab.shipment_id in shipment_ids]
        ground_ops = [gh for gh in state.ground_handling_operations if gh.shipment_id in shipment_ids]
        availability_checks = [
            chk for chk in state.availability_checks if chk.shipment_id in shipment_ids
        ]
        carrier_bookings = [
            cb for cb in state.carrier_bookings if cb.shipment_id in shipment_ids
        ]
        vehicles: List[VehicleDetailsRecord] = []
        for veh in state.vehicles:
            if veh.shipment_id not in shipment_ids:
                continue
            # Privacy: Exporter sees assigned vehicle/driver details only after Forwarder confirms & shares
            if canonical == "exporter" and not (
                veh.shared_with_exporter and veh.confirmation_status == "confirmed"
            ):
                continue
            vehicles.append(veh)
        visible_vehicle_ids = {v.vehicle_id for v in vehicles}
        vehicle_tracking_events = [
            ev
            for ev in state.vehicle_tracking_events
            if ev.shipment_id in shipment_ids and ev.vehicle_id in visible_vehicle_ids
        ]
        messages = [msg for msg in state.messages if msg.shipment_id in shipment_ids]
        notifications = [n for n in state.notifications if n.recipient_user_id == actor_user_id]
        activity = [act for act in state.activity if act.shipment_id in shipment_ids]
        customs_clearances = [c for c in state.customs_clearances if c.shipment_id in shipment_ids]
        container_allocations = [c for c in state.container_allocations if c.shipment_id in shipment_ids]
        shipment_tasks = [t for t in state.shipment_tasks if t.shipment_id in shipment_ids]

        return EcosystemOverviewResponse(
            shipments=shipments,
            service_requests=requests,
            quotations=quotations,
            documents=documents,
            warehouse_operations=warehouse_ops,
            air_bookings=air_bookings,
            ground_handling_operations=ground_ops,
            availability_checks=availability_checks,
            carrier_bookings=carrier_bookings,
            vehicles=vehicles,
            vehicle_tracking_events=vehicle_tracking_events,
            customs_clearances=customs_clearances,
            container_allocations=container_allocations,
            shipment_tasks=shipment_tasks,
            messages=messages,
            notifications=notifications,
            activity=activity,
        )

    # ------------------------------------------------------------------
    # Service Requests & Multi-Provider Assignments
    # ------------------------------------------------------------------
    def create_service_request(
        self,
        payload: ServiceRequestCreateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ServiceRequestRecord:
        canonical = _canonical_role(actor_role)
        if canonical not in {"exporter", "freight_forwarder"}:
            raise EcosystemAccessError("Only an Exporter or authorized primary Freight Forwarder can send service requests.")
        state = self._load_state()
        shipment = self._find_shipment(state, payload.shipment_id)
        if shipment.exporter_id != actor_user_id:
            assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
            if not assigned_ff or assigned_ff.provider_user_id != actor_user_id:
                raise EcosystemAccessError("Not authorized to dispatch service requests for this shipment.")

        provider = self._find_provider(state, payload.provider_id)
        expected_cat = SERVICE_TO_PROVIDER_CATEGORY[payload.service_category]
        if provider.category != expected_cat:
            raise EcosystemValidationError(
                f"Provider '{provider.company_name}' ({provider.category.value}) cannot handle '{payload.service_category.value}'."
            )
        if payload.service_category in {
            ServiceCategory.FREIGHT_QUOTATION,
            ServiceCategory.SHIPPING_LINE_BOOKING,
            ServiceCategory.AIRLINE_BOOKING,
        } and shipment.transport_mode.value not in provider.supported_modes:
            raise EcosystemValidationError(
                f"Provider '{provider.company_name}' does not support {shipment.transport_mode.value}."
            )

        now = datetime.now(timezone.utc)
        req = ServiceRequestRecord(
            request_id=f"SRQ-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment.shipment_id,
            shipment_name=shipment.shipment_name,
            exporter_id=shipment.exporter_id,
            exporter_name=shipment.exporter_name,
            service_category=payload.service_category,
            provider_id=provider.provider_id,
            provider_user_id=provider.user_id,
            provider_name=provider.company_name,
            origin=shipment.origin_port,
            destination=shipment.destination_port,
            cargo_summary=f"{shipment.cargo_name} · {shipment.gross_weight_kg:g} kg · {shipment.container_type}",
            required_service_date=payload.required_service_date,
            additional_instructions=payload.additional_instructions,
            status=ServiceRequestStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        state.service_requests.insert(0, req)
        if payload.service_category == ServiceCategory.CARGO_TRANSPORTATION and shipment.transport_assignment_status == "pending":
            shipment.transport_assignment_status = "requested"
            shipment.updated_at = now
        if shipment.current_milestone in {
            ShipmentMilestoneStage.SHIPMENT_CREATED,
            ShipmentMilestoneStage.AIR_SHIPMENT_CREATED,
        }:
            next_stage = (
                ShipmentMilestoneStage.AIR_QUOTATION_REQUESTED
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else ShipmentMilestoneStage.REQUEST_SUBMITTED
            )
            shipment.current_milestone = next_stage
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=next_stage,
                    responsible_provider_id=provider.provider_id,
                    responsible_provider_name=shipment.exporter_name,
                    responsible_role=canonical,
                    updated_by_user_id=actor_user_id,
                    notes=f"Sent {payload.service_category.value} request to {provider.company_name}.",
                    updated_at=now,
                )
            )
            shipment.updated_at = now

        self._emit_notification(
            state,
            recipient_user_id=provider.user_id,
            recipient_role=provider.role,
            shipment_id=shipment.shipment_id,
            category="service_request",
            title=f"New {payload.service_category.value.replace('_', ' ').title()} Request",
            message=f"{shipment.exporter_name} requested {payload.service_category.value.replace('_', ' ')} for {shipment.shipment_id} ({shipment.origin_port} -> {shipment.destination_port}).",
        )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, shipment.exporter_name),
            actor_role=canonical,
            action="SERVICE_REQUEST_SENT",
            description=f"Sent {payload.service_category.value} request to {provider.company_name}.",
        )
        self._save_state(state)
        return req

    def respond_to_service_request(
        self,
        request_id: str,
        payload: ServiceRequestResponseAction,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ServiceRequestRecord:
        state = self._load_state()
        req = next((r for r in state.service_requests if r.request_id == request_id), None)
        if req is None:
            raise EcosystemNotFoundError(f"Service request '{request_id}' not found.")
        if req.provider_user_id != actor_user_id and req.exporter_id != actor_user_id:
            raise EcosystemAccessError("Only the requested provider or exporter may update this service request.")

        now = datetime.now(timezone.utc)
        action_map = {
            "accept": ServiceRequestStatus.ACCEPTED,
            "reject": ServiceRequestStatus.REJECTED,
            "request_info": ServiceRequestStatus.INFO_REQUESTED,
            "close": ServiceRequestStatus.CLOSED,
        }
        req.status = action_map[payload.action]
        note_parts: List[str] = []
        if payload.available is not None:
            note_parts.append("Available for dispatch" if payload.available else "Currently unavailable")
        if payload.availability_note.strip():
            note_parts.append(payload.availability_note.strip())
        if payload.note.strip():
            note_parts.append(payload.note.strip())
        if note_parts:
            req.provider_response_note = " — ".join(note_parts)
        req.updated_at = now

        # Direct non-forwarder acceptance (except Freight Forwarder and Transporter, which use quotation comparison/assignment)
        shipment = self._find_shipment(state, req.shipment_id)
        if payload.action == "accept":
            provider = self._find_provider(state, req.provider_id)
            if provider.category not in {ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.TRANSPORTER}:
                shipment.assigned_providers[provider.category.value] = AssignedProviderSlot(
                    category=provider.category,
                    provider_id=provider.provider_id,
                    provider_user_id=provider.user_id,
                    company_name=provider.company_name,
                    assigned_by=req.exporter_id,
                    assigned_at=now,
                )
                shipment.updated_at = now

        self._emit_notification(
            state,
            recipient_user_id=req.exporter_id,
            recipient_role="exporter",
            shipment_id=req.shipment_id,
            category="service_request_update",
            title=f"{req.provider_name} {payload.action.replace('_', ' ').title()}",
            message=f"Service request {req.request_id} for {req.shipment_id} is now {req.status.value}.",
        )
        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if assigned_ff and assigned_ff.provider_user_id not in {req.exporter_id, actor_user_id}:
            self._emit_notification(
                state,
                recipient_user_id=assigned_ff.provider_user_id,
                recipient_role="freight_forwarder",
                shipment_id=req.shipment_id,
                category="service_request_update",
                title=f"{req.provider_name} {payload.action.replace('_', ' ').title()}",
                message=f"Service request {req.request_id} for {req.shipment_id} is now {req.status.value}.",
            )
        self._record_activity(
            state,
            shipment_id=req.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, req.provider_name),
            actor_role=_canonical_role(actor_role),
            action="SERVICE_REQUEST_UPDATED",
            description=f"{req.provider_name} marked request {req.request_id} as {req.status.value}.",
        )
        self._save_state(state)
        return req

    def assign_provider_direct(
        self,
        shipment_id: str,
        payload: ServiceAssignmentRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemShipmentRecord:
        canonical = _canonical_role(actor_role)
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        if shipment.exporter_id != actor_user_id:
            assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
            if not assigned_ff or assigned_ff.provider_user_id != actor_user_id:
                raise EcosystemAccessError("Only the Exporter or primary Freight Forwarder can assign providers.")

        provider = self._find_provider(state, payload.provider_id)
        if provider.category != payload.category:
            raise EcosystemValidationError(
                f"Provider '{provider.company_name}' is category '{provider.category.value}', not '{payload.category.value}'."
            )

        now = datetime.now(timezone.utc)
        shipment.assigned_providers[payload.category.value] = AssignedProviderSlot(
            category=payload.category,
            provider_id=provider.provider_id,
            provider_user_id=provider.user_id,
            company_name=provider.company_name,
            assigned_by=actor_user_id,
            assigned_at=now,
        )
        if payload.category == ProviderCategory.TRANSPORTER:
            shipment.transport_assignment_status = "accepted"
        shipment.updated_at = now
        self._emit_notification(
            state,
            recipient_user_id=provider.user_id,
            recipient_role=provider.role,
            shipment_id=shipment_id,
            category="assignment",
            title=f"Assigned to Shipment {shipment_id}",
            message=f"You have been assigned as {payload.category.value.replace('_', ' ')} for {shipment.shipment_name}.",
        )
        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment_id,
            category="assignment",
            title=f"Partner Assignment Confirmed: {provider.company_name}",
            message=f"{provider.company_name} assigned as {payload.category.value.replace('_', ' ')} for {shipment_id}.",
        )
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, shipment.exporter_name),
            actor_role=canonical,
            action="PROVIDER_ASSIGNED",
            description=f"Assigned {provider.company_name} ({payload.category.value}) to {shipment_id}.",
        )
        self._save_state(state)
        return shipment

    # ------------------------------------------------------------------
    # Multi-Forwarder Quotations & Primary Forwarder Selection
    # ------------------------------------------------------------------
    def submit_quotation(
        self,
        payload: QuotationCreateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> QuotationRecord:
        state = self._load_state()
        req = next((r for r in state.service_requests if r.request_id == payload.service_request_id), None)
        if req is None:
            raise EcosystemNotFoundError(f"Service request '{payload.service_request_id}' not found.")
        if req.provider_user_id != actor_user_id:
            raise EcosystemAccessError("Only the requested provider account may submit a quotation for this request.")

        shipment = self._find_shipment(state, req.shipment_id)
        canonical = _canonical_role(actor_role)
        q_type = (
            "transporter"
            if req.service_category == ServiceCategory.CARGO_TRANSPORTATION or canonical == "transporter"
            else "freight_forwarder"
        )
        now = datetime.now(timezone.utc)
        quote = QuotationRecord(
            quotation_id=f"QT-{uuid.uuid4().hex[:8].upper()}",
            service_request_id=req.request_id,
            shipment_id=req.shipment_id,
            provider_id=req.provider_id,
            provider_user_id=req.provider_user_id,
            provider_name=req.provider_name,
            quotation_type=q_type,
            currency=payload.currency.upper(),
            freight_charges=payload.freight_charges,
            transport_charges=payload.transport_charges,
            handling_charges=payload.handling_charges,
            customs_charges=payload.customs_charges,
            other_charges=payload.other_charges,
            total_cost=payload.total_cost,
            transit_time_days=payload.transit_time_days,
            origin=payload.origin or shipment.origin_port,
            destination=payload.destination or shipment.destination_port,
            service_details=payload.service_details,
            included_charges=payload.included_charges,
            excluded_charges=payload.excluded_charges,
            validity_until=payload.validity_until,
            terms=payload.terms,
            carrier_or_shipping_line=payload.carrier_or_shipping_line,
            vessel_or_flight_info=payload.vessel_or_flight_info,
            airline_name=payload.airline_name,
            flight_routing=payload.flight_routing,
            chargeable_weight_kg=payload.chargeable_weight_kg,
            rate_per_kg=payload.rate_per_kg,
            fuel_surcharge=payload.fuel_surcharge,
            security_surcharge=payload.security_surcharge,
            revision_number=1,
            is_estimate=payload.is_estimate,
            status=QuotationStatus.SUBMITTED,
            created_at=now,
        )
        state.quotations.insert(0, quote)
        req.status = ServiceRequestStatus.QUOTATION_SUBMITTED
        req.updated_at = now

        if q_type == "freight_forwarder":
            shipment.quotation_status = "submitted"
            target_quote_stage = (
                ShipmentMilestoneStage.AIR_QUOTATION_RECEIVED
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else ShipmentMilestoneStage.QUOTATION_SUBMITTED
            )
            if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
                shipment.transport_mode, target_quote_stage
            ):
                shipment.current_milestone = target_quote_stage
                shipment.milestone_history.append(
                    MilestoneHistoryEntry(
                        stage=target_quote_stage,
                        responsible_provider_id=req.provider_id,
                        responsible_provider_name=req.provider_name,
                        responsible_role=canonical,
                        updated_by_user_id=actor_user_id,
                        notes=f"Quotation {quote.quotation_id} submitted ({quote.currency} {quote.total_cost:,.0f}).",
                        updated_at=now,
                    )
                )
            shipment.updated_at = now
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment.shipment_id,
                category="quotation_submitted",
                title=f"New Quotation from {req.provider_name}",
                message=f"{req.provider_name} quoted {quote.currency} {quote.total_cost:,.0f} ({quote.transit_time_days} days transit) for {shipment.shipment_id}.",
            )
        else:
            shipment.transport_assignment_status = "quoted"
            shipment.updated_at = now
            assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
            recipient_id = assigned_ff.provider_user_id if assigned_ff else shipment.exporter_id
            recipient_role = "freight_forwarder" if assigned_ff else "exporter"
            self._emit_notification(
                state,
                recipient_user_id=recipient_id,
                recipient_role=recipient_role,
                shipment_id=shipment.shipment_id,
                category="transporter_quotation_submitted",
                title=f"Transporter Quote from {req.provider_name}",
                message=f"{req.provider_name} submitted a transport estimate of {quote.currency} {quote.total_cost:,.0f} for {shipment.shipment_id}.",
            )

        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=req.provider_name,
            actor_role=canonical,
            action="QUOTATION_SUBMITTED",
            description=f"{req.provider_name} submitted {q_type.replace('_', ' ')} quotation {quote.quotation_id} for {quote.currency} {quote.total_cost:,.0f}.",
        )
        self._save_state(state)
        return quote

    def revise_quotation(
        self,
        quotation_id: str,
        payload: QuotationReviseRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> QuotationRecord:
        state = self._load_state()
        quote = next((q for q in state.quotations if q.quotation_id == quotation_id), None)
        if quote is None:
            raise EcosystemNotFoundError(f"Quotation '{quotation_id}' not found.")
        if quote.provider_user_id != actor_user_id:
            raise EcosystemAccessError("Only the issuing provider can revise this quotation.")
        if quote.status in {QuotationStatus.ACCEPTED, QuotationStatus.UNSELECTED}:
            raise EcosystemValidationError(f"Quotation '{quotation_id}' is '{quote.status.value}' and cannot be revised.")

        shipment = self._find_shipment(state, quote.shipment_id)
        for field_name in (
            "freight_charges",
            "transport_charges",
            "handling_charges",
            "customs_charges",
            "other_charges",
            "total_cost",
            "transit_time_days",
            "service_details",
            "included_charges",
            "excluded_charges",
            "validity_until",
            "terms",
            "carrier_or_shipping_line",
            "vessel_or_flight_info",
            "airline_name",
            "flight_routing",
            "revision_note",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                setattr(quote, field_name, val)

        now = datetime.now(timezone.utc)
        quote.revision_number += 1
        quote.status = QuotationStatus.REVISED
        quote.updated_at = now

        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        recipient_id = (
            assigned_ff.provider_user_id
            if quote.quotation_type == "transporter" and assigned_ff
            else shipment.exporter_id
        )
        recipient_role = "freight_forwarder" if quote.quotation_type == "transporter" and assigned_ff else "exporter"
        self._emit_notification(
            state,
            recipient_user_id=recipient_id,
            recipient_role=recipient_role,
            shipment_id=shipment.shipment_id,
            category="quotation_revised",
            title=f"Revised Quotation v{quote.revision_number} from {quote.provider_name}",
            message=f"{quote.provider_name} revised {quote.quotation_id} to {quote.currency} {quote.total_cost:,.0f}.",
        )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=quote.provider_name,
            actor_role=_canonical_role(actor_role),
            action="QUOTATION_REVISED",
            description=f"Revised quotation {quote.quotation_id} to revision #{quote.revision_number} ({quote.currency} {quote.total_cost:,.0f}).",
        )
        self._save_state(state)
        return quote

    def reject_quotation(
        self,
        quotation_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
        reason: str = "",
    ) -> QuotationRecord:
        state = self._load_state()
        quote = next((q for q in state.quotations if q.quotation_id == quotation_id), None)
        if quote is None:
            raise EcosystemNotFoundError(f"Quotation '{quotation_id}' not found.")
        shipment = self._find_shipment(state, quote.shipment_id)
        canonical = _canonical_role(actor_role)
        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if quote.quotation_type == "freight_forwarder":
            if canonical != "exporter" or shipment.exporter_id != actor_user_id:
                raise EcosystemAccessError("Only the owning Exporter can reject a Freight Forwarder quotation.")
        else:
            is_ff = canonical == "freight_forwarder" and assigned_ff and assigned_ff.provider_user_id == actor_user_id
            is_exp = canonical == "exporter" and shipment.exporter_id == actor_user_id
            if not (is_ff or is_exp):
                raise EcosystemAccessError("Only the assigned Freight Forwarder or Exporter can reject a Transporter quotation.")

        if quote.status not in {QuotationStatus.SUBMITTED, QuotationStatus.REVISED}:
            raise EcosystemValidationError(f"Quotation '{quotation_id}' is '{quote.status.value}' and cannot be rejected.")

        now = datetime.now(timezone.utc)
        quote.status = QuotationStatus.REJECTED
        quote.decided_at = now
        quote.updated_at = now
        if reason.strip():
            quote.revision_note = reason.strip()

        self._emit_notification(
            state,
            recipient_user_id=quote.provider_user_id,
            recipient_role="transporter" if quote.quotation_type == "transporter" else "freight_forwarder",
            shipment_id=shipment.shipment_id,
            category="quotation_rejected",
            title=f"Quotation {quote.quotation_id} Declined",
            message=reason.strip() or f"Your quotation {quote.quotation_id} for {shipment.shipment_id} was declined.",
        )
        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment.shipment_id,
            category="quotation_rejected",
            title=f"Quotation {quote.quotation_id} Declined Confirmation",
            message=f"You declined quotation {quote.quotation_id} from {quote.provider_name} for {shipment.shipment_id}.",
        )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, shipment.exporter_name),
            actor_role=canonical,
            action="QUOTATION_REJECTED",
            description=f"Declined quotation {quote.quotation_id} from {quote.provider_name}.",
        )
        self._save_state(state)
        return quote

    def get_shipment_quotations(
        self,
        shipment_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> QuotationComparisonResponse:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        canonical = _canonical_role(actor_role)
        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        is_assigned_ff = bool(
            canonical == "freight_forwarder" and assigned_ff and assigned_ff.provider_user_id == actor_user_id
        )
        if shipment.exporter_id == actor_user_id:
            quotes = [q for q in state.quotations if q.shipment_id == shipment_id]
        elif is_assigned_ff:
            quotes = [
                q
                for q in state.quotations
                if q.shipment_id == shipment_id
                and (q.provider_user_id == actor_user_id or q.quotation_type == "transporter")
            ]
        else:
            # Competing providers only see their own quotation for privacy across competitors
            quotes = [
                q
                for q in state.quotations
                if q.shipment_id == shipment_id and q.provider_user_id == actor_user_id
            ]
            if not quotes and self._is_assigned_provider(shipment, actor_user_id) is None:
                raise EcosystemAccessError(
                    f"User '{actor_user_id}' ({canonical}) cannot view quotations for '{shipment_id}'."
                )

        selected = next((q.quotation_id for q in quotes if q.status == QuotationStatus.ACCEPTED and q.quotation_type == "freight_forwarder"), None)
        return QuotationComparisonResponse(
            shipment_id=shipment_id,
            selected_quotation_id=selected,
            quotations=quotes,
        )

    def accept_quotation(
        self,
        quotation_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemShipmentRecord:
        canonical = _canonical_role(actor_role)
        state = self._load_state()
        chosen = next((q for q in state.quotations if q.quotation_id == quotation_id), None)
        if chosen is None:
            raise EcosystemNotFoundError(f"Quotation '{quotation_id}' not found.")
        shipment = self._find_shipment(state, chosen.shipment_id)
        if chosen.status not in {QuotationStatus.SUBMITTED, QuotationStatus.REVISED}:
            raise EcosystemValidationError(f"Quotation '{quotation_id}' is '{chosen.status.value}' and cannot be accepted.")

        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if chosen.quotation_type == "transporter":
            is_ff = canonical == "freight_forwarder" and assigned_ff and assigned_ff.provider_user_id == actor_user_id
            is_exp = canonical == "exporter" and shipment.exporter_id == actor_user_id
            if not (is_ff or is_exp):
                raise EcosystemAccessError("Only the assigned Freight Forwarder or owning Exporter can accept a Transporter quotation.")
        else:
            if canonical != "exporter" or shipment.exporter_id != actor_user_id:
                raise EcosystemAccessError("Only the owning Exporter can accept a quotation and select the primary Freight Forwarder.")

        now = datetime.now(timezone.utc)
        chosen.status = QuotationStatus.ACCEPTED
        chosen.decided_at = now
        chosen.updated_at = now

        target_category = (
            ServiceCategory.CARGO_TRANSPORTATION
            if chosen.quotation_type == "transporter"
            else ServiceCategory.FREIGHT_QUOTATION
        )
        for req in state.service_requests:
            if req.request_id == chosen.service_request_id:
                req.status = ServiceRequestStatus.SELECTED
                req.updated_at = now
            elif req.shipment_id == shipment.shipment_id and req.service_category == target_category:
                if req.status not in {ServiceRequestStatus.REJECTED, ServiceRequestStatus.CLOSED}:
                    req.status = ServiceRequestStatus.CLOSED
                    req.updated_at = now

        unselected_providers: List[QuotationRecord] = []
        for quote in state.quotations:
            if (
                quote.shipment_id == shipment.shipment_id
                and quote.quotation_type == chosen.quotation_type
                and quote.quotation_id != chosen.quotation_id
            ):
                if quote.status in {QuotationStatus.SUBMITTED, QuotationStatus.REVISED}:
                    quote.status = QuotationStatus.UNSELECTED
                    quote.decided_at = now
                    quote.updated_at = now
                    unselected_providers.append(quote)

        if chosen.quotation_type == "transporter":
            shipment.assigned_providers[ProviderCategory.TRANSPORTER.value] = AssignedProviderSlot(
                category=ProviderCategory.TRANSPORTER,
                provider_id=chosen.provider_id,
                provider_user_id=chosen.provider_user_id,
                company_name=chosen.provider_name,
                assigned_by=actor_user_id,
                assigned_at=now,
                quotation_id=chosen.quotation_id,
            )
            shipment.transport_assignment_status = "accepted"
            shipment.updated_at = now

            self._emit_notification(
                state,
                recipient_user_id=chosen.provider_user_id,
                recipient_role="transporter",
                shipment_id=shipment.shipment_id,
                category="transporter_assigned",
                title=f"Transport Assignment Confirmed — {shipment.shipment_id}",
                message=f"{chosen.provider_name} selected for {shipment.shipment_id}. Please submit vehicle and driver details.",
            )
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment.shipment_id,
                category="transporter_assigned",
                title=f"Transporter Assigned — {shipment.shipment_id}",
                message=f"{chosen.provider_name} confirmed as Transporter for {shipment.shipment_id}.",
            )
            for other in unselected_providers:
                self._emit_notification(
                    state,
                    recipient_user_id=other.provider_user_id,
                    recipient_role="transporter",
                    shipment_id=shipment.shipment_id,
                    category="quotation_unselected",
                    title=f"Transport Quote Closed for {shipment.shipment_id}",
                    message=f"Another transporter was selected for {shipment.shipment_id}. Your quotation {other.quotation_id} remains archived.",
                )
            self._record_activity(
                state,
                shipment_id=shipment.shipment_id,
                actor_user_id=actor_user_id,
                actor_name=self._resolve_actor_name(state, actor_user_id, shipment.exporter_name),
                actor_role=canonical,
                action="TRANSPORTER_QUOTATION_ACCEPTED",
                description=f"Selected Transporter {chosen.provider_name} ({chosen.quotation_id}) for {shipment.shipment_id}.",
            )
            self._save_state(state)
            return shipment

        shipment.assigned_providers[ProviderCategory.FREIGHT_FORWARDER.value] = AssignedProviderSlot(
            category=ProviderCategory.FREIGHT_FORWARDER,
            provider_id=chosen.provider_id,
            provider_user_id=chosen.provider_user_id,
            company_name=chosen.provider_name,
            assigned_by=actor_user_id,
            assigned_at=now,
            quotation_id=chosen.quotation_id,
        )
        shipment.quotation_status = "accepted"
        target_accept_stage = (
            ShipmentMilestoneStage.AIR_QUOTATION_ACCEPTED
            if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
            else ShipmentMilestoneStage.QUOTATION_ACCEPTED
        )
        if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
            shipment.transport_mode, target_accept_stage
        ):
            shipment.current_milestone = target_accept_stage
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=target_accept_stage,
                    responsible_provider_id=chosen.provider_id,
                    responsible_provider_name=chosen.provider_name,
                    responsible_role="exporter",
                    updated_by_user_id=actor_user_id,
                    notes=f"Accepted quotation {chosen.quotation_id} ({chosen.currency} {chosen.total_cost:,.0f}); assigned {chosen.provider_name} as primary Freight Forwarder.",
                    updated_at=now,
                )
            )
        shipment.updated_at = now

        # Notify selected winner
        self._emit_notification(
            state,
            recipient_user_id=chosen.provider_user_id,
            recipient_role="freight_forwarder",
            shipment_id=shipment.shipment_id,
            category="quotation_accepted",
            title=f"Quotation Accepted — Primary Forwarder for {shipment.shipment_id}",
            message=f"{shipment.exporter_name} accepted your quotation {chosen.quotation_id} ({chosen.currency} {chosen.total_cost:,.0f}).",
        )
        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment.shipment_id,
            category="quotation_accepted",
            title=f"Quotation Accepted Confirmation — {shipment.shipment_id}",
            message=f"Selected {chosen.provider_name} ({chosen.quotation_id}) as Primary Freight Forwarder for {shipment.shipment_id}.",
        )
        # Notify unselected forwarders while preserving quotation history
        for other in unselected_providers:
            self._emit_notification(
                state,
                recipient_user_id=other.provider_user_id,
                recipient_role="freight_forwarder",
                shipment_id=shipment.shipment_id,
                category="quotation_unselected",
                title=f"Quotation Closed for {shipment.shipment_id}",
                message=f"Exporter selected another Freight Forwarder for {shipment.shipment_id}. Your quotation {other.quotation_id} remains archived.",
            )

        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=shipment.exporter_name,
            actor_role="exporter",
            action="QUOTATION_ACCEPTED",
            description=f"Selected {chosen.provider_name} ({chosen.quotation_id}) as primary Freight Forwarder; notified {len(unselected_providers)} competing provider(s).",
        )
        self._save_state(state)
        return shipment

    # ------------------------------------------------------------------
    # 19-Stage Shipment Milestones
    # ------------------------------------------------------------------
    def update_milestone(
        self,
        shipment_id: str,
        payload: MilestoneUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemShipmentRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if _mode_milestone_index(shipment.transport_mode, payload.stage) < 0:
            raise EcosystemValidationError(
                f"Milestone '{payload.stage.value}' does not apply to {shipment.transport_mode.value} shipments."
            )
        allowed_roles = MILESTONE_AUTHORIZED_ROLES[payload.stage]
        if effective_role not in allowed_roles:
            allowed_str = ", ".join(sorted(allowed_roles))
            raise EcosystemAccessError(
                f"Role '{effective_role}' is not authorized to set milestone '{payload.stage.value}'. Authorized: {allowed_str}."
            )

        now = datetime.now(timezone.utc)
        provider = self._find_provider_by_user(state, actor_user_id)
        actor_name = self._resolve_actor_name(state, actor_user_id, shipment.exporter_name)
        shipment.current_milestone = payload.stage
        shipment.milestone_history.append(
            MilestoneHistoryEntry(
                stage=payload.stage,
                responsible_provider_id=provider.provider_id if provider else None,
                responsible_provider_name=actor_name,
                responsible_role=effective_role,
                updated_by_user_id=actor_user_id,
                notes=payload.notes,
                updated_at=now,
            )
        )
        shipment.updated_at = now

        # Broadcast milestone update to exporter + assigned providers
        notified_users: Set[str] = {shipment.exporter_id}
        for slot in shipment.assigned_providers.values():
            if slot.provider_user_id not in notified_users and slot.provider_user_id != actor_user_id:
                notified_users.add(slot.provider_user_id)
                self._emit_notification(
                    state,
                    recipient_user_id=slot.provider_user_id,
                    recipient_role=CATEGORY_TO_CANONICAL_ROLE[slot.category],
                    shipment_id=shipment_id,
                    category="milestone_updated",
                    title=f"Milestone Updated: {payload.stage.value}",
                    message=f"{actor_name} updated {shipment_id} to {payload.stage.value}.",
                )
        if shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="milestone_updated",
                title=f"Milestone Updated: {payload.stage.value}",
                message=f"{actor_name} updated {shipment_id} to {payload.stage.value}.",
            )

        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="MILESTONE_UPDATED",
            description=f"Milestone updated to {payload.stage.value}. {payload.notes}".strip(),
        )
        self._save_state(state)
        return shipment

    # ------------------------------------------------------------------
    # Document Connectivity & Milestone-Based Eligibility + Private Isolation
    # ------------------------------------------------------------------
    @staticmethod
    def _can_view_document(
        shipment: EcosystemShipmentRecord,
        doc: EcosystemDocumentRecord,
        actor_user_id: str,
    ) -> bool:
        if shipment.exporter_id == actor_user_id or doc.uploaded_by_user_id == actor_user_id:
            return True
        for slot in shipment.assigned_providers.values():
            if slot.provider_user_id == actor_user_id and slot.category in doc.allowed_categories:
                return True
        return False

    def list_document_eligibility(
        self,
        shipment_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> List[MilestoneDocumentEligibility]:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        current_idx = _mode_milestone_index(shipment.transport_mode, shipment.current_milestone)
        items: List[MilestoneDocumentEligibility] = []
        for doc_type, rule in DOCUMENT_RULES.items():
            if shipment.transport_mode not in rule["modes"]:
                continue
            req_stage: ShipmentMilestoneStage = (
                rule.get("air_required_stage", rule["required_stage"])
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else rule["required_stage"]
            )
            req_idx = _mode_milestone_index(shipment.transport_mode, req_stage)
            eligible = current_idx >= req_idx
            items.append(
                MilestoneDocumentEligibility(
                    document_type=doc_type,
                    label=rule["label"],
                    eligible=eligible,
                    required_stage=req_stage,
                    reason=(
                        f"Unlocked at milestone {req_stage.value}"
                        if eligible
                        else f"Unlocks once shipment reaches {req_stage.value}"
                    ),
                    external_issuer_note=rule["external_issuer_note"],
                )
            )
        return items

    def list_shipment_documents(
        self,
        shipment_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> List[EcosystemDocumentRecord]:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        return [
            doc
            for doc in state.documents
            if doc.shipment_id == shipment_id and self._can_view_document(shipment, doc, actor_user_id)
        ]

    def upload_document(
        self,
        shipment_id: str,
        payload: EcosystemDocumentUploadRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemDocumentRecord:
        return self._create_document_record(
            shipment_id=shipment_id,
            document_type=payload.document_type,
            file_name=payload.file_name,
            mime_type=payload.mime_type,
            file_size_bytes=payload.file_size_bytes,
            summary=payload.summary,
            shared_categories=payload.shared_categories,
            file_format=None,
            storage_key=None,
            checksum_sha256=None,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )

    def upload_document_binary(
        self,
        shipment_id: str,
        *,
        document_type: EcosystemDocumentType,
        file_name: str,
        content_type: Optional[str],
        data: bytes,
        summary: str = "",
        shared_categories: Optional[List[ProviderCategory]] = None,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemDocumentRecord:
        """Validate, store raw file bytes in DocumentStorageBackend, and create document metadata."""
        # Validate shipment permissions & eligibility BEFORE saving bytes to disk
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        rule = DOCUMENT_RULES[document_type]
        if shipment.transport_mode not in rule["modes"]:
            raise EcosystemValidationError(
                f"Document '{rule['label']}' is not used for {shipment.transport_mode.value} shipments."
            )
        allowed_uploaders = rule.get("allowed_uploader_roles")
        if allowed_uploaders and effective_role not in allowed_uploaders:
            raise EcosystemAccessError(
                f"Role '{effective_role}' is not authorized to upload or issue '{rule['label']}'."
            )
        req_stage: ShipmentMilestoneStage = (
            rule.get("air_required_stage", rule["required_stage"])
            if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
            else rule["required_stage"]
        )
        if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
            shipment.transport_mode, req_stage
        ):
            raise EcosystemValidationError(
                f"Document '{rule['label']}' is not eligible yet; shipment must reach milestone {req_stage.value}."
            )

        try:
            validated = validate_uploaded_file(
                filename=file_name,
                content_type=content_type,
                data=data,
                shipment_id=shipment_id,
                config=self.storage_config,
            )
            self.storage.save_bytes(validated.storage_key, data)
        except (DocumentValidationError, OversizedDocumentError, StorageAccessError) as exc:
            raise EcosystemValidationError(str(exc)) from exc

        return self._create_document_record(
            shipment_id=shipment_id,
            document_type=document_type,
            file_name=validated.safe_original_filename,
            mime_type=validated.canonical_mime_type,
            file_size_bytes=validated.file_size,
            summary=summary,
            shared_categories=shared_categories,
            file_format=validated.file_format,
            storage_key=validated.storage_key,
            checksum_sha256=validated.checksum_sha256,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )

    def _create_document_record(
        self,
        *,
        shipment_id: str,
        document_type: EcosystemDocumentType,
        file_name: str,
        mime_type: str,
        file_size_bytes: int,
        summary: str,
        shared_categories: Optional[List[ProviderCategory]],
        file_format: Optional[str],
        storage_key: Optional[str],
        checksum_sha256: Optional[str],
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemDocumentRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        rule = DOCUMENT_RULES[document_type]
        if shipment.transport_mode not in rule["modes"]:
            raise EcosystemValidationError(
                f"Document '{rule['label']}' is not used for {shipment.transport_mode.value} shipments."
            )
        allowed_uploaders = rule.get("allowed_uploader_roles")
        if allowed_uploaders and effective_role not in allowed_uploaders:
            raise EcosystemAccessError(
                f"Role '{effective_role}' is not authorized to upload or issue '{rule['label']}'."
            )
        req_stage: ShipmentMilestoneStage = (
            rule.get("air_required_stage", rule["required_stage"])
            if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
            else rule["required_stage"]
        )
        if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
            shipment.transport_mode, req_stage
        ):
            raise EcosystemValidationError(
                f"Document '{rule['label']}' is not eligible yet; shipment must reach milestone {req_stage.value}."
            )

        now = datetime.now(timezone.utc)
        existing_same = [
            d
            for d in state.documents
            if d.shipment_id == shipment_id and d.document_type == document_type
        ]
        prev_doc_id: Optional[str] = None
        next_version = 1
        if existing_same:
            latest = max(existing_same, key=lambda d: d.version)
            prev_doc_id = latest.document_id
            next_version = latest.version + 1
            for old in existing_same:
                if old.status != EcosystemDocumentStatus.SUPERSEDED:
                    old.status = EcosystemDocumentStatus.SUPERSEDED

        actor_name = self._resolve_actor_name(state, actor_user_id, shipment.exporter_name)
        allowed_cats = shared_categories if shared_categories is not None else list(rule["default_categories"])
        uploader_provider = self._find_provider_by_user(state, actor_user_id)
        if uploader_provider and uploader_provider.category not in allowed_cats:
            allowed_cats.append(uploader_provider.category)

        doc = EcosystemDocumentRecord(
            document_id=f"EDOC-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            document_type=document_type,
            file_name=file_name,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            file_format=file_format,
            storage_key=storage_key,
            checksum_sha256=checksum_sha256,
            version=next_version,
            previous_document_id=prev_doc_id,
            status=EcosystemDocumentStatus.UPLOADED,
            uploaded_by_user_id=actor_user_id,
            uploaded_by_name=actor_name,
            uploaded_by_role=effective_role,
            uploaded_at=now,
            summary=summary or f"{rule['label']} v{next_version} uploaded by {actor_name}.",
            allowed_categories=allowed_cats,
            requires_authorized_external_issuance=rule["external_issuer_note"] is not None,
            issuance_notice=rule["external_issuer_note"],
        )
        state.documents.insert(0, doc)

        if shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="document_uploaded",
                title=f"Document Uploaded: {rule['label']}",
                message=f"{actor_name} uploaded {doc.file_name} (v{next_version}) for {shipment_id}.",
            )
        for slot in shipment.assigned_providers.values():
            if slot.category in allowed_cats and slot.provider_user_id != actor_user_id:
                self._emit_notification(
                    state,
                    recipient_user_id=slot.provider_user_id,
                    recipient_role=CATEGORY_TO_CANONICAL_ROLE[slot.category],
                    shipment_id=shipment_id,
                    category="document_uploaded",
                    title=f"Shared Document: {rule['label']}",
                    message=f"{actor_name} shared {doc.file_name} (v{next_version}) for {shipment_id}.",
                )

        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="DOCUMENT_UPLOADED",
            description=f"Uploaded {rule['label']} ({doc.file_name} v{next_version}).",
        )
        self._save_state(state)
        return doc

    def get_document_download(
        self,
        document_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> Tuple[EcosystemDocumentRecord, bytes]:
        state = self._load_state()
        doc = next((d for d in state.documents if d.document_id == document_id), None)
        if doc is None:
            raise EcosystemNotFoundError(f"Document '{document_id}' not found.")
        shipment = self._find_shipment(state, doc.shipment_id)
        self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if not self._can_view_document(shipment, doc, actor_user_id):
            raise EcosystemAccessError("You do not have permission to download this private shipment document.")
        if not doc.storage_key or not self.storage.exists(doc.storage_key):
            raise EcosystemNotFoundError(
                "Binary file content is not stored for this document; please upload a new version."
            )
        try:
            content = self.storage.read_bytes(doc.storage_key)
        except StorageAccessError as exc:
            raise EcosystemNotFoundError(str(exc)) from exc
        return doc, content

    def review_document(
        self,
        document_id: str,
        payload: DocumentReviewDecisionRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemDocumentRecord:
        state = self._load_state()
        doc = next((d for d in state.documents if d.document_id == document_id), None)
        if doc is None:
            raise EcosystemNotFoundError(f"Document '{document_id}' not found.")
        shipment = self._find_shipment(state, doc.shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"customs_broker", "freight_forwarder", "exporter", "shipping_line", "airline", "ground_handler", "destination_agent"}:
            raise EcosystemAccessError(f"Role '{effective_role}' is not permitted to review document status.")
        if not self._can_view_document(shipment, doc, actor_user_id):
            raise EcosystemAccessError("You do not have permission to access this private shipment document.")

        now = datetime.now(timezone.utc)
        doc.status = EcosystemDocumentStatus(payload.status)
        clean_note = payload.review_note.strip()
        if doc.status == EcosystemDocumentStatus.REJECTED:
            doc.rejection_reason = clean_note or "Correction requested by reviewer."
            doc.review_note = doc.rejection_reason
        else:
            if clean_note:
                doc.review_note = clean_note
            if doc.status == EcosystemDocumentStatus.APPROVED:
                doc.rejection_reason = ""

        actor_name = self._resolve_actor_name(state, actor_user_id, shipment.exporter_name)
        doc.reviewed_by_user_id = actor_user_id
        doc.reviewed_by_name = actor_name
        doc.reviewed_at = now
        doc.review_history.insert(
            0,
            DocumentReviewHistoryEntry(
                status=doc.status.value,
                reviewer_user_id=actor_user_id,
                reviewer_name=actor_name,
                reviewer_role=effective_role,
                note=doc.review_note,
                reviewed_at=now,
            ),
        )

        # Notify document owner & exporter on review decisions (Phase 4)
        notif_cat = "document_rejected" if doc.status == EcosystemDocumentStatus.REJECTED else "document_reviewed"
        notif_title = (
            f"Document Rejected ({doc.shipment_id}): {doc.file_name}"
            if doc.status == EcosystemDocumentStatus.REJECTED
            else f"Document {doc.status.value} ({doc.shipment_id}): {doc.file_name}"
        )
        notif_msg = (
            f"{actor_name} rejected {doc.file_name} on shipment {doc.shipment_id}. Reason: {doc.rejection_reason}"
            if doc.status == EcosystemDocumentStatus.REJECTED
            else f"{actor_name} marked {doc.file_name} as {doc.status.value} on shipment {doc.shipment_id}."
            + (f" Note: {clean_note}" if clean_note else "")
        )
        notified_users: Set[str] = set()
        if doc.uploaded_by_user_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=doc.uploaded_by_user_id,
                recipient_role=doc.uploaded_by_role,
                shipment_id=doc.shipment_id,
                category=notif_cat,
                title=notif_title,
                message=notif_msg,
            )
            notified_users.add(doc.uploaded_by_user_id)
        if shipment.exporter_id != actor_user_id and shipment.exporter_id not in notified_users:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=doc.shipment_id,
                category=notif_cat,
                title=notif_title,
                message=notif_msg,
            )

        self._record_activity(
            state,
            shipment_id=doc.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="DOCUMENT_REVIEWED",
            description=(
                f"Marked {doc.file_name} as {doc.status.value}"
                + (f" ({doc.rejection_reason})" if doc.status == EcosystemDocumentStatus.REJECTED else "")
                + "."
            ),
        )
        self._save_state(state)
        return doc

    # ------------------------------------------------------------------
    # Warehouse Operations
    # ------------------------------------------------------------------
    def record_warehouse_operation(
        self,
        payload: WarehouseOperationRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> WarehouseOperationRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, payload.shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role != "warehouse":
            raise EcosystemAccessError("Only an assigned Warehouse Provider can record cargo receiving/storage/release.")

        wh_slot = shipment.assigned_providers.get(ProviderCategory.WAREHOUSE.value)
        if wh_slot is None or wh_slot.provider_user_id != actor_user_id:
            raise EcosystemAccessError("Only the assigned Warehouse Provider for this shipment may update storage records.")

        now = datetime.now(timezone.utc)
        op = WarehouseOperationRecord(
            operation_id=f"WOP-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=payload.shipment_id,
            provider_id=wh_slot.provider_id,
            provider_name=wh_slot.company_name,
            operation_type=payload.operation_type,
            bay_location=payload.bay_location,
            packages_received=payload.packages_received,
            temperature_c=payload.temperature_c,
            humidity_pct=payload.humidity_pct,
            storage_status=payload.storage_status,
            remarks=payload.remarks,
            recorded_by_user_id=actor_user_id,
            recorded_at=now,
        )
        state.warehouse_operations.insert(0, op)
        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment.shipment_id,
            category="warehouse_operation",
            title=f"Warehouse Update: {payload.operation_type.replace('_', ' ').title()}",
            message=f"{wh_slot.company_name} logged {payload.storage_status} at {payload.bay_location} ({payload.packages_received} packages).",
        )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=wh_slot.company_name,
            actor_role="warehouse",
            action="WAREHOUSE_OPERATION",
            description=f"{payload.operation_type} recorded at {payload.bay_location} ({payload.storage_status}).",
        )
        self._save_state(state)
        return op

    # ------------------------------------------------------------------
    # Airline Booking, Flight Schedule & Airport Ground Handling
    # ------------------------------------------------------------------
    def create_air_booking(
        self,
        payload: AirBookingRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> AirBookingRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, payload.shipment_id)
        if shipment.transport_mode != ShipmentTransportMode.AIR_FREIGHT:
            raise EcosystemValidationError("Airline bookings can only be created for AIR_FREIGHT shipments.")
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"freight_forwarder", "airline", "exporter"}:
            raise EcosystemAccessError("Only the Freight Forwarder, Airline, or Exporter may request an airline booking.")

        airline = self._find_provider(state, payload.airline_provider_id)
        if airline.category != ProviderCategory.AIRLINE:
            raise EcosystemValidationError(f"Provider '{airline.company_name}' is not an Airline.")

        now = datetime.now(timezone.utc)
        # Ensure airline is assigned on the shipment for workspace access
        shipment.assigned_providers[ProviderCategory.AIRLINE.value] = AssignedProviderSlot(
            category=ProviderCategory.AIRLINE,
            provider_id=airline.provider_id,
            provider_user_id=airline.user_id,
            company_name=airline.company_name,
            assigned_by=actor_user_id,
            assigned_at=now,
        )

        booking_status = "confirmed" if payload.space_status == "confirmed" else "requested"
        booking = AirBookingRecord(
            air_booking_id=f"ABK-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment.shipment_id,
            airline_provider_id=airline.provider_id,
            airline_user_id=airline.user_id,
            airline_name=airline.company_name,
            flight_number=payload.flight_number.strip(),
            booking_reference=payload.booking_reference or f"EK-BKG-{uuid.uuid4().hex[:6].upper()}",
            departure_airport=payload.departure_airport.strip(),
            arrival_airport=payload.arrival_airport.strip(),
            scheduled_departure=payload.scheduled_departure.strip(),
            scheduled_arrival=payload.scheduled_arrival.strip(),
            space_status=payload.space_status,
            booking_status=booking_status,
            awb_number=payload.awb_number,
            mawb_number=payload.mawb_number,
            hawb_number=payload.hawb_number,
            tracking_provenance="manual_milestone",
            remarks=payload.remarks,
            updated_by_user_id=actor_user_id,
            created_at=now,
            updated_at=now,
        )
        state.air_bookings.insert(0, booking)

        next_stage = (
            ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED
            if payload.space_status == "confirmed"
            else ShipmentMilestoneStage.AIR_BOOKING_REQUESTED
        )
        shipment.current_milestone = next_stage
        shipment.milestone_history.append(
            MilestoneHistoryEntry(
                stage=next_stage,
                responsible_provider_id=airline.provider_id,
                responsible_provider_name=airline.company_name,
                responsible_role=effective_role,
                updated_by_user_id=actor_user_id,
                notes=f"Flight {booking.flight_number} ({booking.departure_airport} -> {booking.arrival_airport}) space {booking.space_status}.",
                updated_at=now,
            )
        )
        shipment.updated_at = now

        self._emit_notification(
            state,
            recipient_user_id=airline.user_id,
            recipient_role="airline",
            shipment_id=shipment.shipment_id,
            category="air_booking",
            title=f"Airline Booking {booking.space_status.title()}: {booking.flight_number}",
            message=f"{shipment.shipment_id} ({booking.departure_airport} -> {booking.arrival_airport}) · Ref {booking.booking_reference}.",
        )
        if shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment.shipment_id,
                category="air_booking",
                title=f"Airline Booking {booking.space_status.title()}: {booking.flight_number}",
                message=f"Flight {booking.flight_number} scheduled {booking.scheduled_departure} -> {booking.scheduled_arrival}.",
            )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, airline.company_name),
            actor_role=effective_role,
            action="AIR_BOOKING_CREATED",
            description=f"Flight {booking.flight_number} booked via {airline.company_name} ({booking.booking_reference}).",
        )
        self._save_state(state)
        return booking

    def update_air_booking(
        self,
        air_booking_id: str,
        payload: AirBookingUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> AirBookingRecord:
        state = self._load_state()
        booking = next((b for b in state.air_bookings if b.air_booking_id == air_booking_id), None)
        if booking is None:
            raise EcosystemNotFoundError(f"Air booking '{air_booking_id}' not found.")
        shipment = self._find_shipment(state, booking.shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"airline", "freight_forwarder"}:
            raise EcosystemAccessError("Only the operating Airline or assigned Freight Forwarder may update flight schedules.")

        now = datetime.now(timezone.utc)
        for field_name in (
            "space_status",
            "booking_status",
            "flight_number",
            "scheduled_departure",
            "scheduled_arrival",
            "actual_departure",
            "actual_arrival",
            "awb_number",
            "mawb_number",
            "hawb_number",
            "delay_reason",
            "remarks",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                setattr(booking, field_name, val)
        if payload.space_status == "confirmed" and payload.booking_status is None:
            booking.booking_status = "confirmed"
        booking.updated_by_user_id = actor_user_id
        booking.updated_at = now

        status_to_stage = {
            "confirmed": ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED,
            "departed": ShipmentMilestoneStage.FLIGHT_DEPARTED,
            "in_transit": ShipmentMilestoneStage.IN_TRANSIT,
            "arrived": ShipmentMilestoneStage.FLIGHT_ARRIVED,
        }
        if booking.booking_status in status_to_stage and effective_role in MILESTONE_AUTHORIZED_ROLES[status_to_stage[booking.booking_status]]:
            stage = status_to_stage[booking.booking_status]
            shipment.current_milestone = stage
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=stage,
                    responsible_provider_id=booking.airline_provider_id,
                    responsible_provider_name=booking.airline_name,
                    responsible_role=effective_role,
                    updated_by_user_id=actor_user_id,
                    notes=payload.remarks or f"Flight {booking.flight_number} status: {booking.booking_status} (manual update).",
                    updated_at=now,
                )
            )
            shipment.updated_at = now

        if booking.booking_status == "delayed":
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment.shipment_id,
                category="flight_delay",
                title=f"Flight Delay Alert: {booking.flight_number}",
                message=booking.delay_reason or f"Flight {booking.flight_number} schedule revised ({booking.scheduled_departure}).",
            )
        else:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment.shipment_id,
                category="air_booking_updated",
                title=f"Flight {booking.flight_number}: {booking.booking_status.replace('_', ' ').title()}",
                message=f"{booking.airline_name} updated {shipment.shipment_id} ({booking.mawb_number or booking.awb_number or booking.booking_reference}).",
            )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, booking.airline_name),
            actor_role=effective_role,
            action="AIR_BOOKING_UPDATED",
            description=f"Flight {booking.flight_number} updated to {booking.booking_status} (manual airline/agent update).",
        )
        self._save_state(state)
        return booking

    def record_ground_handling(
        self,
        payload: GroundHandlingOperationRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> GroundHandlingOperationRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, payload.shipment_id)
        if shipment.transport_mode != ShipmentTransportMode.AIR_FREIGHT:
            raise EcosystemValidationError("Air cargo terminal ground handling only applies to AIR_FREIGHT shipments.")
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"ground_handler", "airline", "destination_agent"}:
            raise EcosystemAccessError("Only an assigned Ground Handler, Airline, or Destination Agent can record air terminal handling.")

        provider = self._find_provider_by_user(state, actor_user_id)
        actor_name = provider.company_name if provider else effective_role.replace("_", " ").title()
        now = datetime.now(timezone.utc)
        rec = GroundHandlingOperationRecord(
            handling_id=f"GHO-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment.shipment_id,
            provider_id=provider.provider_id if provider else "TRM-EXT",
            provider_name=actor_name,
            operation_type=payload.operation_type,
            terminal_location=payload.terminal_location,
            packages_accepted=payload.packages_accepted,
            security_screening_status=payload.security_screening_status,
            screening_method=payload.screening_method,
            uld_number=payload.uld_number,
            remarks=payload.remarks,
            recorded_by_user_id=actor_user_id,
            recorded_at=now,
        )
        state.ground_handling_operations.insert(0, rec)

        op_to_stage = {
            "cargo_acceptance": ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED,
            "security_screening": ShipmentMilestoneStage.SECURITY_SCREENING_COMPLETED,
            "carriage_acceptance": ShipmentMilestoneStage.CARGO_ACCEPTED_FOR_CARRIAGE,
            "cargo_loading": ShipmentMilestoneStage.CARGO_LOADED,
            "destination_receiving": ShipmentMilestoneStage.DESTINATION_CARGO_RECEIVED,
            "cargo_release": ShipmentMilestoneStage.CARGO_RELEASED,
        }
        target_stage = op_to_stage[payload.operation_type]
        if payload.operation_type == "security_screening" and payload.security_screening_status == "hold":
            # Keep at received stage if held by airport security
            pass
        elif effective_role in MILESTONE_AUTHORIZED_ROLES[target_stage]:
            shipment.current_milestone = target_stage
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=target_stage,
                    responsible_provider_id=rec.provider_id,
                    responsible_provider_name=actor_name,
                    responsible_role=effective_role,
                    updated_by_user_id=actor_user_id,
                    notes=payload.remarks or f"{payload.operation_type.replace('_', ' ').title()} at {payload.terminal_location}.",
                    updated_at=now,
                )
            )
            shipment.updated_at = now

        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment.shipment_id,
            category="ground_handling",
            title=f"Air Terminal: {payload.operation_type.replace('_', ' ').title()}",
            message=f"{actor_name} recorded {payload.operation_type.replace('_', ' ')} at {payload.terminal_location} ({payload.security_screening_status}).",
        )
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="GROUND_HANDLING_RECORDED",
            description=f"{payload.operation_type} at {payload.terminal_location} ({payload.packages_accepted} pcs, screening: {payload.security_screening_status}).",
        )
        self._save_state(state)
        return rec

    # ------------------------------------------------------------------
    # Shipment Communication, Document Queries & Task Acknowledgements
    # ------------------------------------------------------------------
    def post_communication(
        self,
        shipment_id: str,
        payload: ShipmentCommunicationRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ShipmentCommunicationMessage:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        actor_name = self._resolve_actor_name(state, actor_user_id, shipment.exporter_name)
        now = datetime.now(timezone.utc)
        msg = ShipmentCommunicationMessage(
            message_id=f"MSG-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            sender_user_id=actor_user_id,
            sender_name=actor_name,
            sender_role=effective_role,
            message_type=payload.message_type,
            body=payload.body,
            document_id=payload.document_id,
            target_provider_category=payload.target_provider_category,
            task_title=payload.task_title,
            created_at=now,
        )
        state.messages.insert(0, msg)

        if payload.target_provider_category and payload.target_provider_category.value in shipment.assigned_providers:
            target = shipment.assigned_providers[payload.target_provider_category.value]
            if target.provider_user_id != actor_user_id:
                self._emit_notification(
                    state,
                    recipient_user_id=target.provider_user_id,
                    recipient_role=CATEGORY_TO_CANONICAL_ROLE[target.category],
                    shipment_id=shipment_id,
                    category="communication",
                    title=f"New {payload.message_type.replace('_', ' ').title()} from {actor_name}",
                    message=payload.body[:240],
                )
        elif shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="communication",
                title=f"Message from {actor_name}",
                message=payload.body[:240],
            )

        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="COMMUNICATION_POSTED",
            description=f"{payload.message_type}: {payload.body[:120]}",
        )
        self._save_state(state)
        return msg

    def acknowledge_communication(
        self,
        message_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> ShipmentCommunicationMessage:
        state = self._load_state()
        msg = next((m for m in state.messages if m.message_id == message_id), None)
        if msg is None:
            raise EcosystemNotFoundError(f"Message '{message_id}' not found.")
        shipment = self._find_shipment(state, msg.shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        msg.acknowledged = True
        msg.acknowledged_by = actor_user_id
        msg.acknowledged_at = datetime.now(timezone.utc)
        self._record_activity(
            state,
            shipment_id=msg.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=self._resolve_actor_name(state, actor_user_id, shipment.exporter_name),
            actor_role=effective_role,
            action="TASK_ACKNOWLEDGED",
            description=f"Acknowledged message/task {msg.message_id}.",
        )
        self._save_state(state)
        return msg

    def mark_notification_read(self, notification_id: str, *, actor_user_id: str) -> EcosystemNotificationRecord:
        state = self._load_state()
        notif = next((n for n in state.notifications if n.notification_id == notification_id), None)
        if notif is None:
            raise EcosystemNotFoundError(f"Notification '{notification_id}' not found.")
        if notif.recipient_user_id != actor_user_id:
            raise EcosystemAccessError("Cannot modify another stakeholder's notification.")
        notif.is_read = True
        self._save_state(state)
        return notif

    # ------------------------------------------------------------------
    # Carrier Schedule Checks, Bookings & Vehicle Tracking
    # ------------------------------------------------------------------
    def list_carrier_schedules_for_shipment(
        self,
        shipment_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> CarrierScheduleQueryResponse:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        checks = [c for c in state.availability_checks if c.shipment_id == shipment_id]
        mode_label = "shipping line / vessel schedule" if shipment.transport_mode == ShipmentTransportMode.SEA_FREIGHT else "airline / flight schedule"
        return CarrierScheduleQueryResponse(
            shipment_id=shipment_id,
            mode=shipment.transport_mode,
            origin_port=shipment.origin_port,
            destination_port=shipment.destination_port,
            live_integration_available=False,
            integration_message=(
                f"Live external {mode_label} API integration is not configured in this workspace. "
                "Authorized Freight Forwarders may record verified schedule checks manually with explicit source labeling."
            ),
            recorded_checks=checks,
        )

    def record_availability_check(
        self,
        shipment_id: str,
        payload: CarrierAvailabilityCheckRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> CarrierAvailabilityCheckRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"freight_forwarder", "shipping_line", "airline"}:
            raise EcosystemAccessError(
                "Only an authorized Freight Forwarder, Shipping Line, or Airline can record carrier availability checks."
            )
        if payload.mode != shipment.transport_mode:
            raise EcosystemValidationError(
                f"Availability mode '{payload.mode.value}' does not match shipment mode '{shipment.transport_mode.value}'."
            )

        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        source_label = (
            payload.source_label.strip()
            if payload.source_label.strip()
            else ("External Schedule Feed" if payload.source == "external_api" else "Manually entered (Unverified)")
        )
        check = CarrierAvailabilityCheckRecord(
            check_id=f"CHK-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            mode=payload.mode,
            carrier_name=payload.carrier_name.strip(),
            carrier_code=payload.carrier_code.strip().upper(),
            vessel_or_flight_name=payload.vessel_or_flight_name.strip(),
            voyage_or_flight_number=payload.voyage_or_flight_number.strip(),
            origin_port=payload.origin_port.strip(),
            destination_port=payload.destination_port.strip(),
            estimated_departure=payload.estimated_departure.strip(),
            estimated_arrival=payload.estimated_arrival.strip(),
            space_or_container_availability=payload.space_or_container_availability.strip(),
            booking_availability=payload.booking_availability.strip(),
            estimated_freight_charges=payload.estimated_freight_charges,
            currency=payload.currency.strip().upper(),
            source=payload.source,
            source_label=source_label,
            checked_at=now,
            checked_by_user_id=actor_user_id,
            checked_by_name=actor_name,
            notes=payload.notes.strip(),
        )
        state.availability_checks.insert(0, check)
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="CARRIER_AVAILABILITY_CHECKED",
            description=(
                f"Recorded {payload.mode.value} availability check for {check.carrier_name} "
                f"({check.voyage_or_flight_number or check.vessel_or_flight_name or 'schedule TBD'}) [{check.source_label}]."
            ),
        )
        self._save_state(state)
        return check

    def list_availability_checks(
        self,
        shipment_id: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> List[CarrierAvailabilityCheckRecord]:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        return [c for c in state.availability_checks if c.shipment_id == shipment_id]

    def save_carrier_booking(
        self,
        shipment_id: str,
        payload: CarrierBookingCreateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> CarrierBookingRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"freight_forwarder", "shipping_line", "airline"}:
            raise EcosystemAccessError(
                "Only an authorized Freight Forwarder, Shipping Line, or Airline can confirm carrier bookings."
            )
        if effective_role == "freight_forwarder":
            assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
            if not assigned_ff or assigned_ff.provider_user_id != actor_user_id:
                raise EcosystemAccessError(
                    "Only the selected primary Freight Forwarder can confirm carrier bookings."
                )
        if payload.mode != shipment.transport_mode:
            raise EcosystemValidationError(
                f"Carrier booking mode '{payload.mode.value}' does not match shipment mode '{shipment.transport_mode.value}'."
            )

        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        source_label = "Verified Carrier Feed" if payload.source == "external_api" else "Manually entered (Unverified)"
        booking = CarrierBookingRecord(
            booking_id=f"CBK-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            mode=payload.mode,
            carrier_name=payload.carrier_name.strip(),
            carrier_code=payload.carrier_code.strip().upper(),
            booking_reference=payload.booking_reference.strip(),
            vessel_or_flight_name=payload.vessel_or_flight_name.strip(),
            voyage_or_flight_number=payload.voyage_or_flight_number.strip(),
            origin_port=payload.origin_port.strip(),
            destination_port=payload.destination_port.strip(),
            scheduled_departure=payload.scheduled_departure.strip(),
            scheduled_arrival=payload.scheduled_arrival.strip(),
            container_or_space_details=payload.container_or_space_details.strip(),
            booking_status=payload.booking_status,
            source=payload.source,
            source_label=source_label,
            confirmed_by_user_id=actor_user_id,
            confirmed_by_name=actor_name,
            confirmed_by_role=effective_role,
            confirmed_at=now,
            updated_at=now,
            notes=payload.notes.strip(),
        )
        state.carrier_bookings.insert(0, booking)
        shipment.carrier_booking_status = payload.booking_status
        shipment.updated_at = now

        if payload.booking_status == "confirmed":
            target_stage = (
                ShipmentMilestoneStage.AIR_BOOKING_CONFIRMED
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else ShipmentMilestoneStage.BOOKING_CONFIRMED
            )
            if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
                shipment.transport_mode, target_stage
            ):
                shipment.current_milestone = target_stage
                shipment.milestone_history.append(
                    MilestoneHistoryEntry(
                        stage=target_stage,
                        responsible_provider_id=None,
                        responsible_provider_name=actor_name,
                        responsible_role=effective_role,
                        updated_by_user_id=actor_user_id,
                        notes=f"Carrier booking {booking.booking_reference} confirmed with {booking.carrier_name}.",
                        updated_at=now,
                    )
                )

        if shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="booking_confirmed",
                title=f"Carrier Booking {payload.booking_status.title()}: {booking.booking_reference}",
                message=f"{actor_name} recorded {booking.carrier_name} ({booking.voyage_or_flight_number or booking.vessel_or_flight_name or booking.booking_reference}) for {shipment_id}.",
            )
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="CARRIER_BOOKING_SAVED",
            description=f"Carrier booking {booking.booking_reference} ({booking.carrier_name}) marked {payload.booking_status}.",
        )
        self._save_state(state)
        return booking

    def submit_vehicle_details(
        self,
        shipment_id: str,
        payload: VehicleDetailsSubmitRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> VehicleDetailsRecord:
        canonical = _canonical_role(actor_role)
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        assigned_tr = shipment.assigned_providers.get(ProviderCategory.TRANSPORTER.value)
        is_assigned_tr = bool(assigned_tr and assigned_tr.provider_user_id == actor_user_id)
        if canonical != "transporter" or not is_assigned_tr:
            raise EcosystemAccessError("Only the assigned Transporter can submit vehicle and driver details.")

        normalized_plate = re.sub(r"\s+", " ", payload.vehicle_number.strip().upper())
        if not re.match(r"^[A-Z0-9][A-Z0-9\-\s]{3,24}$", normalized_plate):
            raise EcosystemValidationError(
                "Invalid vehicle registration number format. Use standard alphanumeric registration (e.g. TN-09-AB-1234)."
            )

        closed_stages = {
            ShipmentMilestoneStage.DELIVERED,
            ShipmentMilestoneStage.SHIPMENT_CLOSED,
            ShipmentMilestoneStage.AIR_SHIPMENT_CLOSED,
        }
        for existing_v in state.vehicles:
            if (
                existing_v.vehicle_number == normalized_plate
                and existing_v.shipment_id != shipment_id
                and existing_v.confirmation_status != "rejected"
            ):
                other_ship = next((s for s in state.shipments if s.shipment_id == existing_v.shipment_id), None)
                if other_ship and other_ship.current_milestone not in closed_stages:
                    raise EcosystemValidationError(
                        f"Vehicle registration '{normalized_plate}' is already actively assigned to shipment '{existing_v.shipment_id}'."
                    )

        provider = self._find_provider_by_user(state, actor_user_id)
        now = datetime.now(timezone.utc)
        vehicle_rec = VehicleDetailsRecord(
            vehicle_id=f"VEH-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            transporter_provider_id=provider.provider_id if provider else assigned_tr.provider_id,
            transporter_user_id=actor_user_id,
            transport_company_name=(
                payload.transport_company_name.strip()
                or (provider.company_name if provider else assigned_tr.company_name)
            ),
            vehicle_number=normalized_plate,
            vehicle_type=payload.vehicle_type.strip(),
            vehicle_capacity=payload.vehicle_capacity.strip(),
            driver_name=payload.driver_name.strip(),
            driver_contact=payload.driver_contact.strip(),
            pickup_location=payload.pickup_location.strip(),
            delivery_destination=payload.delivery_destination.strip(),
            expected_departure_time=payload.expected_departure_time.strip(),
            expected_arrival_time=payload.expected_arrival_time.strip(),
            tracking_reference_id=payload.tracking_reference_id.strip() if payload.tracking_reference_id else None,
            gps_available=payload.gps_available,
            gps_provider=payload.gps_provider.strip() if payload.gps_provider else None,
            confirmation_status="pending_confirmation",
            shared_with_exporter=False,
            current_status="assigned",
            last_known_location=payload.pickup_location.strip(),
            last_updated_at=now,
            created_at=now,
            notes=payload.notes.strip(),
        )
        # Supersede any prior pending/rejected submission for the same shipment
        state.vehicles = [v for v in state.vehicles if v.shipment_id != shipment_id]
        state.vehicles.insert(0, vehicle_rec)

        shipment.assigned_vehicle_id = vehicle_rec.vehicle_id
        shipment.assigned_vehicle_number = vehicle_rec.vehicle_number
        shipment.transport_assignment_status = "vehicle_submitted"
        shipment.updated_at = now

        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if assigned_ff:
            self._emit_notification(
                state,
                recipient_user_id=assigned_ff.provider_user_id,
                recipient_role="freight_forwarder",
                shipment_id=shipment_id,
                category="vehicle_submitted",
                title=f"Vehicle Details Submitted: {vehicle_rec.vehicle_number}",
                message=f"{vehicle_rec.transport_company_name} assigned {vehicle_rec.vehicle_number} ({vehicle_rec.vehicle_type}). Review & confirm before sharing with Exporter.",
            )
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=vehicle_rec.transport_company_name,
            actor_role=effective_role,
            action="VEHICLE_SUBMITTED",
            description=f"Transporter submitted vehicle {vehicle_rec.vehicle_number} ({vehicle_rec.vehicle_type}) awaiting Forwarder confirmation.",
        )
        self._save_state(state)
        return vehicle_rec

    def confirm_vehicle_details(
        self,
        shipment_id: str,
        payload: VehicleDetailsConfirmRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> VehicleDetailsRecord:
        canonical = _canonical_role(actor_role)
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if canonical != "freight_forwarder" or not assigned_ff or assigned_ff.provider_user_id != actor_user_id:
            raise EcosystemAccessError("Only the assigned primary Freight Forwarder can confirm and share vehicle details.")

        vehicle = next((v for v in state.vehicles if v.shipment_id == shipment_id), None)
        if vehicle is None:
            raise EcosystemNotFoundError(f"No vehicle submission found for shipment '{shipment_id}'.")

        now = datetime.now(timezone.utc)
        actor_name = assigned_ff.company_name
        if payload.confirmed:
            vehicle.confirmation_status = "confirmed"
            vehicle.shared_with_exporter = payload.share_with_exporter
            vehicle.confirmed_by_user_id = actor_user_id
            vehicle.confirmed_by_name = actor_name
            vehicle.confirmed_at = now
            shipment.transport_assignment_status = "vehicle_confirmed"
            if payload.share_with_exporter:
                self._emit_notification(
                    state,
                    recipient_user_id=shipment.exporter_id,
                    recipient_role="exporter",
                    shipment_id=shipment_id,
                    category="vehicle_confirmed",
                    title=f"Vehicle Confirmed for Tracking: {vehicle.vehicle_number}",
                    message=f"{actor_name} confirmed vehicle {vehicle.vehicle_number} ({vehicle.transport_company_name}) for {shipment_id}. Click vehicle number to track.",
                )
            self._emit_notification(
                state,
                recipient_user_id=vehicle.transporter_user_id,
                recipient_role="transporter",
                shipment_id=shipment_id,
                category="vehicle_confirmed",
                title=f"Vehicle {vehicle.vehicle_number} Confirmed",
                message=f"{actor_name} confirmed your vehicle assignment for {shipment_id}.",
            )
            action_desc = f"Confirmed vehicle {vehicle.vehicle_number} (shared_with_exporter={vehicle.shared_with_exporter})."
        else:
            vehicle.confirmation_status = "rejected"
            vehicle.shared_with_exporter = False
            shipment.transport_assignment_status = "vehicle_rejected"
            self._emit_notification(
                state,
                recipient_user_id=vehicle.transporter_user_id,
                recipient_role="transporter",
                shipment_id=shipment_id,
                category="vehicle_rejected",
                title=f"Vehicle Details Returned: {vehicle.vehicle_number}",
                message=payload.notes.strip() or f"{actor_name} requested updated vehicle/driver details for {shipment_id}.",
            )
            action_desc = f"Returned vehicle submission {vehicle.vehicle_number} for revision."

        if payload.notes.strip():
            vehicle.notes = payload.notes.strip()
        vehicle.last_updated_at = now
        shipment.updated_at = now
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role="freight_forwarder",
            action="VEHICLE_CONFIRMATION_UPDATED",
            description=action_desc,
        )
        self._save_state(state)
        return vehicle

    def record_vehicle_tracking_event(
        self,
        shipment_id: str,
        payload: VehicleTrackingUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> VehicleTrackingEventRecord:
        canonical = _canonical_role(actor_role)
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"transporter", "freight_forwarder"}:
            raise EcosystemAccessError("Only the assigned Transporter or Freight Forwarder can update vehicle tracking.")
        vehicle = next((v for v in state.vehicles if v.shipment_id == shipment_id), None)
        if vehicle is None:
            raise EcosystemNotFoundError(f"No assigned vehicle found for shipment '{shipment_id}'.")

        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, vehicle.transport_company_name)
        source_label = "Verified GPS Feed" if payload.source == "gps_api" else "Authorized Manual Update"
        ev = VehicleTrackingEventRecord(
            event_id=f"VTK-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            vehicle_id=vehicle.vehicle_id,
            vehicle_number=vehicle.vehicle_number,
            status=payload.status,
            location=payload.location.strip(),
            note=payload.note.strip(),
            estimated_arrival=payload.estimated_arrival.strip() if payload.estimated_arrival else None,
            latitude=payload.latitude,
            longitude=payload.longitude,
            source=payload.source,
            source_label=source_label,
            recorded_by_user_id=actor_user_id,
            recorded_by_name=actor_name,
            recorded_by_role=effective_role,
            recorded_at=now,
        )
        state.vehicle_tracking_events.insert(0, ev)
        previous_status = vehicle.current_status
        vehicle.current_status = payload.status
        vehicle.last_known_location = payload.location.strip()
        if payload.estimated_arrival:
            vehicle.expected_arrival_time = payload.estimated_arrival.strip()
        vehicle.last_updated_at = now
        shipment.updated_at = now

        # Sync delivery/pickup status & completed jobs count
        if payload.status == "cargo_picked_up":
            shipment.transport_assignment_status = "picked_up"
            if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
                shipment.transport_mode, ShipmentMilestoneStage.CARGO_PICKED_UP
            ):
                shipment.current_milestone = ShipmentMilestoneStage.CARGO_PICKED_UP
                shipment.milestone_history.append(
                    MilestoneHistoryEntry(
                        stage=ShipmentMilestoneStage.CARGO_PICKED_UP,
                        responsible_provider_id=vehicle.transporter_provider_id,
                        responsible_provider_name=actor_name,
                        responsible_role=effective_role,
                        updated_by_user_id=actor_user_id,
                        notes=f"Cargo picked up by vehicle {vehicle.vehicle_number} at {ev.location}.",
                        updated_at=now,
                    )
                )
        elif payload.status == "reached_port_or_airport":
            shipment.transport_assignment_status = "reached_port_or_airport"
            port_stage = (
                ShipmentMilestoneStage.AIRPORT_CARGO_RECEIVED
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else ShipmentMilestoneStage.PORT_RECEIVED
            )
            if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
                shipment.transport_mode, port_stage
            ) and effective_role in MILESTONE_AUTHORIZED_ROLES[port_stage]:
                shipment.current_milestone = port_stage
                shipment.milestone_history.append(
                    MilestoneHistoryEntry(
                        stage=port_stage,
                        responsible_provider_id=vehicle.transporter_provider_id,
                        responsible_provider_name=actor_name,
                        responsible_role=effective_role,
                        updated_by_user_id=actor_user_id,
                        notes=f"Vehicle {vehicle.vehicle_number} arrived at {ev.location}.",
                        updated_at=now,
                    )
                )
        elif payload.status == "delivered":
            shipment.transport_assignment_status = "delivered"
            if previous_status != "delivered":
                tr_provider = next((p for p in state.providers if p.provider_id == vehicle.transporter_provider_id), None)
                if tr_provider:
                    tr_provider.completed_jobs_count += 1
        else:
            shipment.transport_assignment_status = payload.status

        if vehicle.shared_with_exporter and shipment.exporter_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=shipment.exporter_id,
                recipient_role="exporter",
                shipment_id=shipment_id,
                category="vehicle_tracking",
                title=f"Vehicle {vehicle.vehicle_number}: {payload.status.replace('_', ' ').title()}",
                message=f"{ev.location} ({source_label}). {ev.note}".strip(),
            )
        assigned_ff = shipment.assigned_providers.get(ProviderCategory.FREIGHT_FORWARDER.value)
        if assigned_ff and assigned_ff.provider_user_id != actor_user_id:
            self._emit_notification(
                state,
                recipient_user_id=assigned_ff.provider_user_id,
                recipient_role="freight_forwarder",
                shipment_id=shipment_id,
                category="vehicle_tracking",
                title=f"Vehicle {vehicle.vehicle_number}: {payload.status.replace('_', ' ').title()}",
                message=f"{ev.location} ({source_label}). {ev.note}".strip(),
            )

        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=canonical,
            action="VEHICLE_TRACKING_UPDATED",
            description=f"Vehicle {vehicle.vehicle_number} -> {payload.status} at {ev.location} [{source_label}].",
        )
        self._save_state(state)
        return ev

    def get_vehicle_tracking(
        self,
        vehicle_number: str,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> VehicleTrackingViewResponse:
        normalized_plate = re.sub(r"\s+", " ", vehicle_number.strip().upper())
        state = self._load_state()
        matches = [v for v in state.vehicles if v.vehicle_number.upper() == normalized_plate]
        if not matches:
            raise EcosystemNotFoundError(f"No tracking record found for vehicle '{normalized_plate}'.")

        canonical = _canonical_role(actor_role)
        # Find the first matching vehicle record belonging to a shipment this actor can access
        selected_vehicle: Optional[VehicleDetailsRecord] = None
        selected_shipment: Optional[EcosystemShipmentRecord] = None
        for v in matches:
            try:
                ship = self._find_shipment(state, v.shipment_id)
                self._require_shipment_participant(state, ship, actor_user_id, actor_role)
                selected_vehicle = v
                selected_shipment = ship
                break
            except (EcosystemNotFoundError, EcosystemAccessError):
                continue

        if selected_vehicle is None or selected_shipment is None:
            raise EcosystemAccessError(
                f"You are not authorized to view tracking details for vehicle '{normalized_plate}'."
            )

        if canonical == "exporter" and not (
            selected_vehicle.shared_with_exporter and selected_vehicle.confirmation_status == "confirmed"
        ):
            raise EcosystemAccessError(
                "Vehicle details have not yet been confirmed and shared with the Exporter by the Freight Forwarder."
            )

        events = [
            ev
            for ev in state.vehicle_tracking_events
            if ev.vehicle_id == selected_vehicle.vehicle_id
        ]
        banner = (
            f"Live telematics integrated via {selected_vehicle.gps_provider or 'external GPS feed'}."
            if selected_vehicle.gps_available
            else "Live GPS feed unavailable — showing authorized milestone and manual status updates only."
        )
        return VehicleTrackingViewResponse(
            vehicle=selected_vehicle,
            shipment=selected_shipment,
            live_gps_available=selected_vehicle.gps_available,
            tracking_status_banner=banner,
            events=events,
        )

    # ------------------------------------------------------------------
    # Legacy Operations Persistence: Customs, Containers, Tasks (Phase 3)
    # ------------------------------------------------------------------
    def save_customs_clearance(
        self,
        shipment_id: str,
        payload: EcosystemCustomsClearanceRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemCustomsClearanceRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"customs_broker", "freight_forwarder"}:
            raise EcosystemAccessError("Only an assigned Customs Broker or Freight Forwarder may update customs clearance.")
        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        existing = next((c for c in state.customs_clearances if c.shipment_id == shipment_id), None)
        rec = EcosystemCustomsClearanceRecord(
            clearance_id=existing.clearance_id if existing else f"CLR-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            exporter_name=shipment.exporter_name,
            cargo=shipment.cargo_name,
            hs_code=payload.hs_code.strip() or shipment.hs_code,
            commercial_value=payload.commercial_value.strip() or (existing.commercial_value if existing else "Declared per invoice"),
            destination=shipment.destination_port,
            declaration_ref=payload.declaration_ref.strip() or (existing.declaration_ref if existing else f"SB-{shipment_id[-4:]}"),
            submission_date=existing.submission_date if existing else now.strftime("%Y-%m-%d"),
            status=payload.status,
            pending_requirement=payload.pending_requirement.strip(),
            clearance_date=payload.clearance_date.strip() or (now.strftime("%Y-%m-%d") if payload.status == "Clearance Approved" else ""),
            notes=payload.notes.strip(),
            updated_by_user_id=actor_user_id,
            updated_by_name=actor_name,
            updated_at=now,
        )
        state.customs_clearances = [c for c in state.customs_clearances if c.shipment_id != shipment_id]
        state.customs_clearances.insert(0, rec)

        if payload.status == "Clearance Approved":
            target_stage = (
                ShipmentMilestoneStage.EXPORT_CUSTOMS_CLEARED
                if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT
                else ShipmentMilestoneStage.CUSTOMS_CLEARED
            )
            if _mode_milestone_index(shipment.transport_mode, shipment.current_milestone) < _mode_milestone_index(
                shipment.transport_mode, target_stage
            ):
                shipment.current_milestone = target_stage
                shipment.milestone_history.append(
                    MilestoneHistoryEntry(
                        stage=target_stage,
                        responsible_provider_name=actor_name,
                        responsible_role=effective_role,
                        updated_by_user_id=actor_user_id,
                        notes=payload.notes.strip() or f"Customs clearance approved ({rec.declaration_ref}).",
                        updated_at=now,
                    )
                )

        shipment.updated_at = now
        self._emit_notification(
            state,
            recipient_user_id=shipment.exporter_id,
            recipient_role="exporter",
            shipment_id=shipment_id,
            category="customs_clearance_updated",
            title=f"Customs Status ({shipment_id}): {rec.status}",
            message=f"{actor_name} updated customs declaration {rec.declaration_ref} to '{rec.status}'.",
        )
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="CUSTOMS_CLEARANCE_UPDATED",
            description=f"Updated customs clearance ({rec.declaration_ref}) to {rec.status}.",
        )
        self._save_state(state)
        return rec

    def save_container_allocation(
        self,
        shipment_id: str,
        payload: EcosystemContainerAllocationRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemContainerAllocationRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if effective_role not in {"shipping_line", "freight_forwarder"}:
            raise EcosystemAccessError("Only an authorized Shipping Line or Freight Forwarder may allocate containers.")
        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        rec = EcosystemContainerAllocationRecord(
            container_id=f"CNT-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            booking_ref=payload.booking_ref.strip(),
            container_number=payload.container_number.strip().upper(),
            container_type=payload.container_type.strip(),
            capacity=payload.capacity.strip(),
            allocation_status=payload.allocation_status,
            gate_in_status=payload.gate_in_status,
            allocation_date=payload.allocation_date.strip() or now.strftime("%Y-%m-%d"),
            gate_in_deadline=payload.gate_in_deadline.strip(),
            remarks=payload.remarks.strip(),
            updated_by_user_id=actor_user_id,
            updated_at=now,
        )
        state.container_allocations = [
            c for c in state.container_allocations if not (c.shipment_id == shipment_id and c.container_number == rec.container_number)
        ]
        state.container_allocations.insert(0, rec)
        shipment.updated_at = now
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="CONTAINER_ALLOCATION_UPDATED",
            description=f"Container {rec.container_number} ({rec.container_type}) -> {rec.allocation_status} / {rec.gate_in_status}.",
        )
        self._save_state(state)
        return rec

    def create_shipment_task(
        self,
        shipment_id: str,
        payload: EcosystemShipmentTaskCreateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemShipmentTaskRecord:
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        now = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        assigned_role = _canonical_role(payload.assigned_role)
        task = EcosystemShipmentTaskRecord(
            task_id=f"TSK-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            title=payload.title.strip(),
            description=payload.description.strip(),
            assigned_role=assigned_role,
            assigned_to_name=payload.assigned_to_name.strip(),
            priority=payload.priority,
            due_date=payload.due_date.strip() or now.strftime("%Y-%m-%d"),
            status="Pending",
            created_by_user_id=actor_user_id,
            created_by_name=actor_name,
            created_at=now,
            updated_at=now,
        )
        state.shipment_tasks.insert(0, task)
        self._record_activity(
            state,
            shipment_id=shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="TASK_CREATED",
            description=f"Created task '{task.title}' assigned to {assigned_role}.",
        )
        self._save_state(state)
        return task

    def update_shipment_task(
        self,
        task_id: str,
        payload: EcosystemShipmentTaskUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemShipmentTaskRecord:
        state = self._load_state()
        task = next((t for t in state.shipment_tasks if t.task_id == task_id), None)
        if task is None:
            raise EcosystemNotFoundError(f"Task '{task_id}' not found.")
        shipment = self._find_shipment(state, task.shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        if payload.title is not None:
            task.title = payload.title.strip()
        if payload.description is not None:
            task.description = payload.description.strip()
        if payload.assigned_role is not None:
            task.assigned_role = _canonical_role(payload.assigned_role)
        if payload.assigned_to_name is not None:
            task.assigned_to_name = payload.assigned_to_name.strip()
        if payload.priority is not None:
            task.priority = payload.priority
        if payload.due_date is not None:
            task.due_date = payload.due_date.strip()
        if payload.status is not None:
            task.status = payload.status
        task.updated_at = datetime.now(timezone.utc)
        actor_name = self._resolve_actor_name(state, actor_user_id, effective_role.replace("_", " ").title())
        self._record_activity(
            state,
            shipment_id=task.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="TASK_UPDATED",
            description=f"Updated task '{task.title}' -> {task.status}.",
        )
        self._save_state(state)
        return task

    # ------------------------------------------------------------------
    # Official Document Template Auto-Population & PDF Generation
    # ------------------------------------------------------------------

    def list_document_templates(
        self,
        *,
        actor_role: Optional[str],
    ) -> List[DocumentTemplateSummary]:
        return list_permitted_templates(actor_role)

    def _authorize_template_access(
        self,
        state: EcosystemState,
        shipment_id: str,
        template_id: DocumentTemplateId,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> Tuple[EcosystemShipmentRecord, str]:
        if template_id not in TEMPLATE_CATALOG:
            raise EcosystemNotFoundError(f"Document template '{template_id}' not found.")
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        cfg = TEMPLATE_CATALOG[template_id]
        if effective_role != "admin" and effective_role not in cfg["allowed_roles"]:
            raise EcosystemAccessError(
                f"Role '{effective_role}' is not permitted to use template '{cfg['title']}'."
            )
        if shipment.transport_mode not in cfg["supported_modes"]:
            raise EcosystemValidationError(
                f"Template '{cfg['title']}' is not applicable for {shipment.transport_mode.value} shipments."
            )
        return shipment, effective_role

    def get_document_template_prefill(
        self,
        shipment_id: str,
        template_id: DocumentTemplateId,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> DocumentTemplatePrefillResponse:
        state = self._load_state()
        shipment, _ = self._authorize_template_access(
            state,
            shipment_id,
            template_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )
        exporter_user = next((u for u in state.users if u.user_id == shipment.exporter_id), None)
        actor_user = next((u for u in state.users if u.user_id == actor_user_id), None)
        return build_template_prefill(
            state,
            shipment,
            template_id,
            exporter_user=exporter_user,
            actor_user=actor_user,
        )

    def preview_document_from_template(
        self,
        shipment_id: str,
        template_id: DocumentTemplateId,
        payload: DocumentTemplateRenderRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> bytes:
        state = self._load_state()
        self._authorize_template_access(
            state,
            shipment_id,
            template_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )
        return render_template_pdf(template_id, payload.fields, payload.line_items)

    def generate_document_from_template(
        self,
        shipment_id: str,
        template_id: DocumentTemplateId,
        payload: DocumentTemplateRenderRequest,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
    ) -> EcosystemDocumentRecord:
        state = self._load_state()
        shipment, _ = self._authorize_template_access(
            state,
            shipment_id,
            template_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )
        missing = validate_required_fields(template_id, payload.fields, payload.line_items)
        if missing:
            raise EcosystemValidationError(
                f"Cannot generate document; missing mandatory fields: {', '.join(missing)}."
            )
        pdf_bytes = render_template_pdf(template_id, payload.fields, payload.line_items)
        cfg = TEMPLATE_CATALOG[template_id]
        doc_type: EcosystemDocumentType = cfg["document_type"]
        safe_base = (payload.file_name or f"{shipment.shipment_id}_{template_id}_draft").strip()
        if not safe_base.lower().endswith(".pdf"):
            safe_base = f"{safe_base}.pdf"
        summary_text = (payload.summary or "").strip() or (
            f"Generated from official template '{cfg['title']}'. {DRAFT_DISCLAIMER}"
        )
        shared = (
            payload.shared_categories
            if payload.shared_categories is not None
            else list(cfg["default_shared_categories"])
        )
        return self.upload_document_binary(
            shipment_id,
            document_type=doc_type,
            file_name=safe_base,
            content_type="application/pdf",
            data=pdf_bytes,
            summary=summary_text,
            shared_categories=shared,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
        )
