"""Strict Pydantic schemas for LogiConnect multi-provider logistics ecosystem."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProviderCategory(str, Enum):
    FREIGHT_FORWARDER = "freight_forwarder"
    CUSTOMS_BROKER = "customs_broker"
    TRANSPORTER = "transporter"
    SHIPPING_LINE = "shipping_line"
    WAREHOUSE = "warehouse"


class ServiceCategory(str, Enum):
    FREIGHT_QUOTATION = "freight_quotation"
    CUSTOMS_CLEARANCE = "customs_clearance"
    CARGO_TRANSPORTATION = "cargo_transportation"
    WAREHOUSING = "warehousing"
    SHIPPING_LINE_BOOKING = "shipping_line_booking"


class VerificationStatusEnum(str, Enum):
    VERIFIED = "verified"
    PENDING_VERIFICATION = "pending_verification"
    UNVERIFIED = "unverified"


class ServiceRequestStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    INFO_REQUESTED = "info_requested"
    QUOTATION_SUBMITTED = "quotation_submitted"
    SELECTED = "selected"
    CLOSED = "closed"


class QuotationStatus(str, Enum):
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    UNSELECTED = "unselected"
    WITHDRAWN = "withdrawn"


class ShipmentMilestoneStage(str, Enum):
    SHIPMENT_CREATED = "SHIPMENT_CREATED"
    REQUEST_SUBMITTED = "REQUEST_SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    QUOTATION_SUBMITTED = "QUOTATION_SUBMITTED"
    QUOTATION_ACCEPTED = "QUOTATION_ACCEPTED"
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED"
    CARGO_READY = "CARGO_READY"
    PICKUP_SCHEDULED = "PICKUP_SCHEDULED"
    CARGO_PICKED_UP = "CARGO_PICKED_UP"
    PORT_RECEIVED = "PORT_RECEIVED"
    CUSTOMS_CLEARED = "CUSTOMS_CLEARED"
    VESSEL_LOADED = "VESSEL_LOADED"
    BILL_OF_LADING_ISSUED = "BILL_OF_LADING_ISSUED"
    VESSEL_DEPARTED = "VESSEL_DEPARTED"
    DESTINATION_ARRIVED = "DESTINATION_ARRIVED"
    IMPORT_CLEARED = "IMPORT_CLEARED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    SHIPMENT_CLOSED = "SHIPMENT_CLOSED"


class EcosystemDocumentType(str, Enum):
    PROFORMA_INVOICE = "proforma_invoice"
    COMMERCIAL_INVOICE = "commercial_invoice"
    PACKING_LIST = "packing_list"
    PURCHASE_ORDER = "purchase_order"
    CERTIFICATE_OF_ORIGIN = "certificate_of_origin"
    SHIPPING_BILL = "shipping_bill"
    LET_EXPORT_ORDER = "let_export_order"
    VGM_DECLARATION = "vgm_declaration"
    SHIPPING_INSTRUCTIONS = "shipping_instructions"
    GATE_IN_RECEIPT = "gate_in_receipt"
    BILL_OF_LADING = "bill_of_lading"
    ARRIVAL_NOTICE = "arrival_notice"
    DELIVERY_ORDER = "delivery_order"
    PROOF_OF_DELIVERY = "proof_of_delivery"


class EcosystemDocumentStatus(str, Enum):
    PENDING = "PENDING"
    UPLOADED = "UPLOADED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"


class ProviderReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str
    author_name: str
    rating: float = Field(..., ge=1.0, le=5.0)
    comment: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProviderAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    user_id: str
    role: str
    company_name: str
    logo_initials: str
    category: ProviderCategory
    location: str
    country: str
    latitude: float
    longitude: float
    services_offered: List[str] = Field(default_factory=list)
    operating_regions: List[str] = Field(default_factory=list)
    trade_lanes: List[str] = Field(default_factory=list)
    supported_cargo_types: List[str] = Field(default_factory=list)
    contact_name: str
    contact_email: str
    contact_phone: str
    verification_status: VerificationStatusEnum = VerificationStatusEnum.PENDING_VERIFICATION
    rating: Optional[float] = None
    review_count: int = 0
    reviews: List[ProviderReview] = Field(default_factory=list)
    estimated_base_rate_inr: Optional[int] = None
    avg_transit_days: Optional[int] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProviderMatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: ProviderAccount
    is_recommended: bool = False
    match_score: int = 0
    match_reasons: List[str] = Field(default_factory=list)


class ProviderDirectoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    providers: List[ProviderMatchResult] = Field(default_factory=list)


class ProviderRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Optional[str] = None
    company_name: str = Field(..., min_length=2, max_length=140)
    category: ProviderCategory
    location: str = Field(..., min_length=2, max_length=120)
    country: str = Field(default="India", min_length=2, max_length=80)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    services_offered: List[str] = Field(default_factory=list)
    operating_regions: List[str] = Field(default_factory=list)
    trade_lanes: List[str] = Field(default_factory=list)
    supported_cargo_types: List[str] = Field(default_factory=list)
    contact_name: str = Field(..., min_length=2, max_length=100)
    contact_email: str = Field(..., min_length=5, max_length=140)
    contact_phone: str = Field(default="+91 98000 00000", min_length=4, max_length=40)


class AssignedProviderSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ProviderCategory
    provider_id: str
    provider_user_id: str
    company_name: str
    assigned_by: str
    assigned_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    quotation_id: Optional[str] = None
    status: Literal["assigned", "completed"] = "assigned"


class MilestoneHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: ShipmentMilestoneStage
    responsible_provider_id: Optional[str] = None
    responsible_provider_name: str
    responsible_role: str
    updated_by_user_id: str
    notes: str = ""
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EcosystemShipmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: Optional[str] = None
    shipment_name: str = Field(..., min_length=3, max_length=160)
    exporter_name: Optional[str] = None
    origin: str = Field(..., min_length=2, max_length=120)
    origin_port: str = Field(..., min_length=2, max_length=120)
    destination: str = Field(..., min_length=2, max_length=120)
    destination_port: str = Field(..., min_length=2, max_length=120)
    cargo_name: str = Field(..., min_length=2, max_length=160)
    cargo_type: str = Field(default="General Cargo", min_length=2, max_length=80)
    hs_code: str = Field(default="0904.11", max_length=32)
    gross_weight_kg: float = Field(default=1000.0, gt=0)
    container_type: str = Field(default="20ft Standard", max_length=60)
    required_service_date: str = Field(default="2026-06-15", max_length=40)


class EcosystemShipmentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: str
    shipment_name: str
    exporter_id: str
    exporter_name: str
    origin: str
    origin_port: str
    destination: str
    destination_port: str
    cargo_name: str
    cargo_type: str
    hs_code: str
    gross_weight_kg: float
    container_type: str
    required_service_date: str
    current_milestone: ShipmentMilestoneStage = ShipmentMilestoneStage.SHIPMENT_CREATED
    milestone_history: List[MilestoneHistoryEntry] = Field(default_factory=list)
    assigned_providers: Dict[str, AssignedProviderSlot] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ServiceRequestCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: str
    service_category: ServiceCategory
    provider_id: str
    required_service_date: str = Field(..., min_length=4, max_length=40)
    additional_instructions: str = Field(default="", max_length=1000)


class ServiceRequestResponseAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["accept", "reject", "request_info", "close"]
    note: str = Field(default="", max_length=1000)


class ServiceRequestRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    shipment_id: str
    shipment_name: str
    exporter_id: str
    exporter_name: str
    service_category: ServiceCategory
    provider_id: str
    provider_user_id: str
    provider_name: str
    origin: str
    destination: str
    cargo_summary: str
    required_service_date: str
    additional_instructions: str = ""
    status: ServiceRequestStatus = ServiceRequestStatus.PENDING
    provider_response_note: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class QuotationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_request_id: str
    currency: str = Field(default="INR", min_length=3, max_length=8)
    total_cost: float = Field(..., gt=0)
    transit_time_days: int = Field(..., ge=1, le=180)
    service_details: str = Field(..., min_length=3, max_length=800)
    included_charges: List[str] = Field(default_factory=list)
    excluded_charges: List[str] = Field(default_factory=list)
    validity_until: str = Field(..., min_length=4, max_length=40)
    terms: str = Field(default="Standard DCSA / FIATA terms apply.", max_length=600)


class QuotationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quotation_id: str
    service_request_id: str
    shipment_id: str
    provider_id: str
    provider_user_id: str
    provider_name: str
    currency: str
    total_cost: float
    transit_time_days: int
    service_details: str
    included_charges: List[str] = Field(default_factory=list)
    excluded_charges: List[str] = Field(default_factory=list)
    validity_until: str
    terms: str
    status: QuotationStatus = QuotationStatus.SUBMITTED
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decided_at: Optional[datetime] = None


class QuotationComparisonResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: str
    selected_quotation_id: Optional[str] = None
    quotations: List[QuotationRecord] = Field(default_factory=list)


class ServiceAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ProviderCategory
    provider_id: str


class MilestoneUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: ShipmentMilestoneStage
    notes: str = Field(default="", max_length=600)


class EcosystemDocumentUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: EcosystemDocumentType
    file_name: str = Field(..., min_length=3, max_length=200)
    mime_type: str = Field(default="application/pdf", max_length=100)
    file_size_bytes: int = Field(..., ge=1, le=25 * 1024 * 1024)
    summary: str = Field(default="", max_length=800)
    shared_categories: Optional[List[ProviderCategory]] = None


class DocumentReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["UNDER_REVIEW", "APPROVED", "REJECTED"]
    review_note: str = Field(default="", max_length=600)


class EcosystemDocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    shipment_id: str
    document_type: EcosystemDocumentType
    file_name: str
    mime_type: str
    file_size_bytes: int
    version: int = 1
    previous_document_id: Optional[str] = None
    status: EcosystemDocumentStatus = EcosystemDocumentStatus.UPLOADED
    uploaded_by_user_id: str
    uploaded_by_name: str
    uploaded_by_role: str
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    summary: str = ""
    review_note: str = ""
    allowed_categories: List[ProviderCategory] = Field(default_factory=list)
    requires_authorized_external_issuance: bool = False
    issuance_notice: Optional[str] = None


class MilestoneDocumentEligibility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: EcosystemDocumentType
    label: str
    eligible: bool
    required_stage: ShipmentMilestoneStage
    reason: str
    external_issuer_note: Optional[str] = None


class WarehouseOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: str
    operation_type: Literal["cargo_receiving", "storage_update", "cargo_release"]
    bay_location: str = Field(default="CFS-Bay-A4", max_length=80)
    packages_received: int = Field(default=0, ge=0)
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    storage_status: Literal["awaiting_cargo", "received", "in_storage", "released"] = "received"
    remarks: str = Field(default="", max_length=500)


class WarehouseOperationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: str
    shipment_id: str
    provider_id: str
    provider_name: str
    operation_type: Literal["cargo_receiving", "storage_update", "cargo_release"]
    bay_location: str
    packages_received: int
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    storage_status: Literal["awaiting_cargo", "received", "in_storage", "released"]
    remarks: str
    recorded_by_user_id: str
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ShipmentCommunicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_type: Literal["chat", "document_query", "task_assignment", "task_acknowledgement"] = "chat"
    body: str = Field(..., min_length=1, max_length=1500)
    document_id: Optional[str] = None
    target_provider_category: Optional[ProviderCategory] = None
    task_title: Optional[str] = None


class ShipmentCommunicationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str
    shipment_id: str
    sender_user_id: str
    sender_name: str
    sender_role: str
    message_type: Literal["chat", "document_query", "task_assignment", "task_acknowledgement"]
    body: str
    document_id: Optional[str] = None
    target_provider_category: Optional[ProviderCategory] = None
    task_title: Optional[str] = None
    acknowledged: bool = False
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EcosystemNotificationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notification_id: str
    recipient_user_id: str
    recipient_role: str
    shipment_id: str
    category: str
    title: str
    message: str
    is_read: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ShipmentActivityEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str
    shipment_id: str
    actor_user_id: str
    actor_name: str
    actor_role: str
    action: str
    description: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EcosystemOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipments: List[EcosystemShipmentRecord] = Field(default_factory=list)
    service_requests: List[ServiceRequestRecord] = Field(default_factory=list)
    quotations: List[QuotationRecord] = Field(default_factory=list)
    documents: List[EcosystemDocumentRecord] = Field(default_factory=list)
    warehouse_operations: List[WarehouseOperationRecord] = Field(default_factory=list)
    messages: List[ShipmentCommunicationMessage] = Field(default_factory=list)
    notifications: List[EcosystemNotificationRecord] = Field(default_factory=list)
    activity: List[ShipmentActivityEntry] = Field(default_factory=list)
