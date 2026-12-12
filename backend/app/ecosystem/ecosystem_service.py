"""Service layer for LogiConnect multi-provider logistics collaboration ecosystem."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field

from app.data_loader import LogisticsDataLoader
from app.ecosystem.ecosystem_schemas import (
    AssignedProviderSlot,
    DocumentReviewDecisionRequest,
    EcosystemDocumentRecord,
    EcosystemDocumentStatus,
    EcosystemDocumentType,
    EcosystemDocumentUploadRequest,
    EcosystemNotificationRecord,
    EcosystemOverviewResponse,
    EcosystemShipmentCreateRequest,
    EcosystemShipmentRecord,
    MilestoneDocumentEligibility,
    MilestoneHistoryEntry,
    MilestoneUpdateRequest,
    ProviderAccount,
    ProviderCategory,
    ProviderDirectoryResponse,
    ProviderMatchResult,
    ProviderRegisterRequest,
    ProviderReview,
    QuotationComparisonResponse,
    QuotationCreateRequest,
    QuotationRecord,
    QuotationStatus,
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
    VerificationStatusEnum,
    WarehouseOperationRecord,
    WarehouseOperationRequest,
)
from app.schemas import NotificationChannel, NotificationRecord, NotificationStatus, StakeholderRole, UpdateSeverity


class EcosystemAccessError(PermissionError):
    """Raised when an actor attempts an unauthorized operation or cross-provider access."""


class EcosystemNotFoundError(KeyError):
    """Raised when an ecosystem entity does not exist."""


class EcosystemValidationError(ValueError):
    """Raised when an invalid state transition or payload is supplied."""


MILESTONE_ORDER: List[ShipmentMilestoneStage] = list(ShipmentMilestoneStage)
MILESTONE_INDEX: Dict[ShipmentMilestoneStage, int] = {
    stage: idx for idx, stage in enumerate(MILESTONE_ORDER)
}

SERVICE_TO_PROVIDER_CATEGORY: Dict[ServiceCategory, ProviderCategory] = {
    ServiceCategory.FREIGHT_QUOTATION: ProviderCategory.FREIGHT_FORWARDER,
    ServiceCategory.CUSTOMS_CLEARANCE: ProviderCategory.CUSTOMS_BROKER,
    ServiceCategory.CARGO_TRANSPORTATION: ProviderCategory.TRANSPORTER,
    ServiceCategory.WAREHOUSING: ProviderCategory.WAREHOUSE,
    ServiceCategory.SHIPPING_LINE_BOOKING: ProviderCategory.SHIPPING_LINE,
}

CATEGORY_TO_CANONICAL_ROLE: Dict[ProviderCategory, str] = {
    ProviderCategory.FREIGHT_FORWARDER: "freight_forwarder",
    ProviderCategory.CUSTOMS_BROKER: "customs_broker",
    ProviderCategory.TRANSPORTER: "transporter",
    ProviderCategory.SHIPPING_LINE: "shipping_line",
    ProviderCategory.WAREHOUSE: "warehouse",
}

MILESTONE_AUTHORIZED_ROLES: Dict[ShipmentMilestoneStage, Set[str]] = {
    ShipmentMilestoneStage.SHIPMENT_CREATED: {"exporter"},
    ShipmentMilestoneStage.REQUEST_SUBMITTED: {"exporter"},
    ShipmentMilestoneStage.UNDER_REVIEW: {"freight_forwarder", "customs_broker", "exporter"},
    ShipmentMilestoneStage.QUOTATION_SUBMITTED: {"freight_forwarder"},
    ShipmentMilestoneStage.QUOTATION_ACCEPTED: {"exporter"},
    ShipmentMilestoneStage.BOOKING_CONFIRMED: {"freight_forwarder", "shipping_line"},
    ShipmentMilestoneStage.CARGO_READY: {"exporter", "warehouse"},
    ShipmentMilestoneStage.PICKUP_SCHEDULED: {"transporter", "freight_forwarder"},
    ShipmentMilestoneStage.CARGO_PICKED_UP: {"transporter"},
    ShipmentMilestoneStage.PORT_RECEIVED: {"warehouse", "transporter", "freight_forwarder"},
    ShipmentMilestoneStage.CUSTOMS_CLEARED: {"customs_broker"},
    ShipmentMilestoneStage.VESSEL_LOADED: {"shipping_line"},
    ShipmentMilestoneStage.BILL_OF_LADING_ISSUED: {"shipping_line", "freight_forwarder"},
    ShipmentMilestoneStage.VESSEL_DEPARTED: {"shipping_line"},
    ShipmentMilestoneStage.DESTINATION_ARRIVED: {"shipping_line", "freight_forwarder"},
    ShipmentMilestoneStage.IMPORT_CLEARED: {"customs_broker"},
    ShipmentMilestoneStage.OUT_FOR_DELIVERY: {"transporter", "warehouse"},
    ShipmentMilestoneStage.DELIVERED: {"transporter", "warehouse"},
    ShipmentMilestoneStage.SHIPMENT_CLOSED: {"exporter", "freight_forwarder"},
}

DOCUMENT_RULES: Dict[EcosystemDocumentType, Dict[str, Any]] = {
    EcosystemDocumentType.PROFORMA_INVOICE: {
        "label": "Proforma Invoice",
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.COMMERCIAL_INVOICE: {
        "label": "Commercial Invoice",
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.PACKING_LIST: {
        "label": "Packing List",
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.WAREHOUSE,
        ],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.PURCHASE_ORDER: {
        "label": "Purchase Order",
        "required_stage": ShipmentMilestoneStage.SHIPMENT_CREATED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.CERTIFICATE_OF_ORIGIN: {
        "label": "Certificate of Origin",
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "external_issuer_note": "Issued by authorized Chamber of Commerce; LogiConnect stores and shares the verified copy.",
    },
    EcosystemDocumentType.VGM_DECLARATION: {
        "label": "VGM Declaration",
        "required_stage": ShipmentMilestoneStage.CARGO_READY,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.SHIPPING_INSTRUCTIONS: {
        "label": "Shipping Instructions",
        "required_stage": ShipmentMilestoneStage.BOOKING_CONFIRMED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE],
        "external_issuer_note": None,
    },
    EcosystemDocumentType.GATE_IN_RECEIPT: {
        "label": "Gate-in Receipt",
        "required_stage": ShipmentMilestoneStage.PORT_RECEIVED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
            ProviderCategory.SHIPPING_LINE,
        ],
        "external_issuer_note": "Issued by terminal/CFS gate operator; stored and shared in workspace.",
    },
    EcosystemDocumentType.SHIPPING_BILL: {
        "label": "Shipping Bill",
        "required_stage": ShipmentMilestoneStage.PORT_RECEIVED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.CUSTOMS_BROKER],
        "external_issuer_note": "Filed via ICEGATE customs authority by licensed Customs Broker; LogiConnect does not issue official government filings.",
    },
    EcosystemDocumentType.LET_EXPORT_ORDER: {
        "label": "Let Export Order (LEO)",
        "required_stage": ShipmentMilestoneStage.CUSTOMS_CLEARED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.SHIPPING_LINE,
        ],
        "external_issuer_note": "Granted by Customs Authority (ICEGATE); recorded and shared by authorized Customs Broker.",
    },
    EcosystemDocumentType.BILL_OF_LADING: {
        "label": "Bill of Lading",
        "required_stage": ShipmentMilestoneStage.VESSEL_LOADED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE],
        "external_issuer_note": "Issued by authorized Carrier / Shipping Line; LogiConnect securely stores and distributes copies.",
    },
    EcosystemDocumentType.ARRIVAL_NOTICE: {
        "label": "Arrival Notice",
        "required_stage": ShipmentMilestoneStage.DESTINATION_ARRIVED,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.SHIPPING_LINE, ProviderCategory.CUSTOMS_BROKER],
        "external_issuer_note": "Issued by destination carrier agent; uploaded for clearance coordination.",
    },
    EcosystemDocumentType.DELIVERY_ORDER: {
        "label": "Delivery Order",
        "required_stage": ShipmentMilestoneStage.IMPORT_CLEARED,
        "default_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.SHIPPING_LINE,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
        ],
        "external_issuer_note": "Issued by authorized carrier/warehouse release desk.",
    },
    EcosystemDocumentType.PROOF_OF_DELIVERY: {
        "label": "Proof of Delivery",
        "required_stage": ShipmentMilestoneStage.OUT_FOR_DELIVERY,
        "default_categories": [ProviderCategory.FREIGHT_FORWARDER, ProviderCategory.TRANSPORTER, ProviderCategory.WAREHOUSE],
        "external_issuer_note": None,
    },
}


class EcosystemPersistedState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: List[ProviderAccount] = Field(default_factory=list)
    shipments: List[EcosystemShipmentRecord] = Field(default_factory=list)
    service_requests: List[ServiceRequestRecord] = Field(default_factory=list)
    quotations: List[QuotationRecord] = Field(default_factory=list)
    documents: List[EcosystemDocumentRecord] = Field(default_factory=list)
    warehouse_operations: List[WarehouseOperationRecord] = Field(default_factory=list)
    messages: List[ShipmentCommunicationMessage] = Field(default_factory=list)
    notifications: List[EcosystemNotificationRecord] = Field(default_factory=list)
    activity: List[ShipmentActivityEntry] = Field(default_factory=list)


def _canonical_role(raw_role: Optional[str]) -> str:
    clean = str(raw_role or "").strip().lower()
    if clean in {"customs", "customs_broker", "origin_customs_broker", "destination_customs_broker"}:
        return "customs_broker"
    if clean in {"shipping_line", "shipping_liner"}:
        return "shipping_line"
    if clean in {"freight_forwarder", "forwarder"}:
        return "freight_forwarder"
    if clean == "transporter":
        return "transporter"
    if clean == "warehouse":
        return "warehouse"
    if clean == "exporter":
        return "exporter"
    return clean or "exporter"


def _seed_initial_state() -> EcosystemPersistedState:
    """Create initial database/file-backed seed accounts and baseline shipments."""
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

    def __init__(self, *, data_loader: Optional[LogisticsDataLoader] = None) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self._lock = threading.RLock()
        self._state_path: Path = self.data_loader.state_dir / "ecosystem_state.json"

    def _load_state(self) -> EcosystemPersistedState:
        with self._lock:
            if not self._state_path.exists():
                state = _seed_initial_state()
                self._save_state(state)
                return state
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
            return EcosystemPersistedState(**raw)

    def _save_state(self, state: EcosystemPersistedState) -> None:
        with self._lock:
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

    def _resolve_actor_name(self, state: EcosystemPersistedState, user_id: str, fallback: str) -> str:
        provider = self._find_provider_by_user(state, user_id)
        if provider:
            return provider.company_name
        if user_id == "USR-EXPORTER-01":
            return "Southern Spice & Herb Exports Pvt. Ltd."
        return fallback

    # ------------------------------------------------------------------
    # Provider Directory & Rule-Based Smart Partner Matching
    # ------------------------------------------------------------------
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
    ) -> ProviderDirectoryResponse:
        state = self._load_state()
        results: List[ProviderMatchResult] = []
        q = (search or "").strip().lower()
        loc_q = (location or "").strip().lower()
        srv_q = (service_type or "").strip().lower()
        lane_q = (trade_lane or "").strip().lower()
        cargo_q = (cargo_type or "").strip().lower()
        orig_q = (origin or "").strip().lower()
        dest_q = (destination or "").strip().lower()

        for provider in state.providers:
            if category and provider.category != category:
                continue
            if q and q not in provider.company_name.lower() and q not in provider.location.lower():
                continue
            if loc_q and loc_q not in provider.location.lower() and loc_q not in provider.country.lower():
                continue
            if srv_q and not any(srv_q in s.lower() for s in provider.services_offered):
                continue
            if lane_q and not any(lane_q in l.lower() for l in provider.trade_lanes):
                continue
            if cargo_q and not any(cargo_q in c.lower() for c in provider.supported_cargo_types):
                continue

            # Rule-based Smart Partner Matching score (separate from verification_status)
            score = 0
            reasons: List[str] = []
            if cargo_q and any(cargo_q in c.lower() or c.lower() in cargo_q for c in provider.supported_cargo_types):
                score += 35
                reasons.append(f"Supports {cargo_type} cargo handling")
            if orig_q and (
                any(orig_q in reg.lower() or reg.lower() in orig_q for reg in provider.operating_regions)
                or orig_q in provider.location.lower()
                or any(orig_q in lane.lower() for lane in provider.trade_lanes)
            ):
                score += 25
                reasons.append(f"Covers origin region ({origin})")
            if dest_q and any(
                dest_q in lane.lower() or dest_q in reg.lower()
                for lane in provider.trade_lanes
                for reg in (provider.operating_regions or [""])
            ):
                score += 25
                reasons.append(f"Active destination coverage ({destination})")
            if lane_q and any(lane_q in lane.lower() for lane in provider.trade_lanes):
                score += 15
                reasons.append("Exact trade lane coverage")

            if not (cargo_q or orig_q or dest_q or lane_q):
                # General lane affinity when viewing without specific shipment constraints
                if len(provider.trade_lanes) >= 2:
                    score += 55
                    reasons.append("Multi-corridor international service coverage")

            is_recommended = score >= 50
            results.append(
                ProviderMatchResult(
                    provider=provider,
                    is_recommended=is_recommended,
                    match_score=score,
                    match_reasons=reasons,
                )
            )

        results.sort(key=lambda item: (item.match_score, item.provider.rating or 0.0), reverse=True)
        return ProviderDirectoryResponse(total=len(results), providers=results)

    def register_provider(self, payload: ProviderRegisterRequest, *, actor_user_id: Optional[str] = None) -> ProviderAccount:
        state = self._load_state()
        initials = "".join(part[0].upper() for part in payload.company_name.split()[:2]) or "LC"
        user_id = actor_user_id or payload.user_id or f"USR-{payload.category.value[:3].upper()}-{uuid.uuid4().hex[:6].upper()}"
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
            operating_regions=payload.operating_regions or [payload.location.strip()],
            trade_lanes=payload.trade_lanes,
            supported_cargo_types=payload.supported_cargo_types or ["General Cargo"],
            contact_name=payload.contact_name.strip(),
            contact_email=payload.contact_email.strip().lower(),
            contact_phone=payload.contact_phone.strip(),
            # Never fabricate verification or ratings for newly registered accounts
            verification_status=VerificationStatusEnum.PENDING_VERIFICATION,
            rating=None,
            review_count=0,
            reviews=[],
        )
        state.providers.append(new_provider)
        self._save_state(state)
        return new_provider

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
        state = self._load_state()
        shipment_id = payload.shipment_id or f"EXP-2026-{uuid.uuid4().hex[:4].upper()}"
        if any(s.shipment_id == shipment_id for s in state.shipments):
            raise EcosystemValidationError(f"Shipment '{shipment_id}' already exists.")
        exporter_name = payload.exporter_name or self._resolve_actor_name(state, exporter_user_id, exporter_user_id)
        now = datetime.now(timezone.utc)
        record = EcosystemShipmentRecord(
            shipment_id=shipment_id,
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
            gross_weight_kg=payload.gross_weight_kg,
            container_type=payload.container_type,
            required_service_date=payload.required_service_date,
            current_milestone=ShipmentMilestoneStage.SHIPMENT_CREATED,
            milestone_history=[
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.SHIPMENT_CREATED,
                    responsible_provider_id=None,
                    responsible_provider_name=exporter_name,
                    responsible_role="exporter",
                    updated_by_user_id=exporter_user_id,
                    notes="Shipment created in LogiConnect multi-provider ecosystem.",
                    updated_at=now,
                )
            ],
            assigned_providers={},
            created_at=now,
            updated_at=now,
        )
        state.shipments.insert(0, record)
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

        requests = [
            req
            for req in state.service_requests
            if req.exporter_id == actor_user_id or req.provider_user_id == actor_user_id
        ]
        quotations = [
            q
            for q in state.quotations
            if (q.shipment_id in shipment_ids and canonical == "exporter")
            or q.provider_user_id == actor_user_id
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
        messages = [msg for msg in state.messages if msg.shipment_id in shipment_ids]
        notifications = [n for n in state.notifications if n.recipient_user_id == actor_user_id]
        activity = [act for act in state.activity if act.shipment_id in shipment_ids]

        return EcosystemOverviewResponse(
            shipments=shipments,
            service_requests=requests,
            quotations=quotations,
            documents=documents,
            warehouse_operations=warehouse_ops,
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
        if shipment.current_milestone == ShipmentMilestoneStage.SHIPMENT_CREATED:
            shipment.current_milestone = ShipmentMilestoneStage.REQUEST_SUBMITTED
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.REQUEST_SUBMITTED,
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
        if payload.note:
            req.provider_response_note = payload.note
        req.updated_at = now

        # If a non-forwarder provider (customs, transporter, shipping line, warehouse) accepts a direct service request,
        # automatically bind their assigned provider slot for that service category on the shipment.
        shipment = self._find_shipment(state, req.shipment_id)
        if payload.action == "accept":
            provider = self._find_provider(state, req.provider_id)
            if provider.category != ProviderCategory.FREIGHT_FORWARDER:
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

        now = datetime.now(timezone.utc)
        quote = QuotationRecord(
            quotation_id=f"QT-{uuid.uuid4().hex[:8].upper()}",
            service_request_id=req.request_id,
            shipment_id=req.shipment_id,
            provider_id=req.provider_id,
            provider_user_id=req.provider_user_id,
            provider_name=req.provider_name,
            currency=payload.currency.upper(),
            total_cost=payload.total_cost,
            transit_time_days=payload.transit_time_days,
            service_details=payload.service_details,
            included_charges=payload.included_charges,
            excluded_charges=payload.excluded_charges,
            validity_until=payload.validity_until,
            terms=payload.terms,
            status=QuotationStatus.SUBMITTED,
            created_at=now,
        )
        state.quotations.insert(0, quote)
        req.status = ServiceRequestStatus.QUOTATION_SUBMITTED
        req.updated_at = now

        shipment = self._find_shipment(state, req.shipment_id)
        if MILESTONE_INDEX[shipment.current_milestone] < MILESTONE_INDEX[ShipmentMilestoneStage.QUOTATION_SUBMITTED]:
            shipment.current_milestone = ShipmentMilestoneStage.QUOTATION_SUBMITTED
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.QUOTATION_SUBMITTED,
                    responsible_provider_id=req.provider_id,
                    responsible_provider_name=req.provider_name,
                    responsible_role=_canonical_role(actor_role),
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
        self._record_activity(
            state,
            shipment_id=shipment.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=req.provider_name,
            actor_role=_canonical_role(actor_role),
            action="QUOTATION_SUBMITTED",
            description=f"{req.provider_name} submitted quotation {quote.quotation_id} for {quote.currency} {quote.total_cost:,.0f}.",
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
        if shipment.exporter_id != actor_user_id:
            # Providers only see their own quotation for privacy across competitors
            quotes = [
                q
                for q in state.quotations
                if q.shipment_id == shipment_id and q.provider_user_id == actor_user_id
            ]
            if not quotes and self._is_assigned_provider(shipment, actor_user_id) is None:
                raise EcosystemAccessError(
                    f"User '{actor_user_id}' ({canonical}) cannot view quotations for '{shipment_id}'."
                )
        else:
            quotes = [q for q in state.quotations if q.shipment_id == shipment_id]

        selected = next((q.quotation_id for q in quotes if q.status == QuotationStatus.ACCEPTED), None)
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
        if _canonical_role(actor_role) != "exporter":
            raise EcosystemAccessError("Only the Exporter can accept a quotation and select the primary Freight Forwarder.")
        state = self._load_state()
        chosen = next((q for q in state.quotations if q.quotation_id == quotation_id), None)
        if chosen is None:
            raise EcosystemNotFoundError(f"Quotation '{quotation_id}' not found.")
        shipment = self._find_shipment(state, chosen.shipment_id)
        if shipment.exporter_id != actor_user_id:
            raise EcosystemAccessError("Only the owning Exporter can select a primary Freight Forwarder.")
        if chosen.status != QuotationStatus.SUBMITTED:
            raise EcosystemValidationError(f"Quotation '{quotation_id}' is '{chosen.status.value}' and cannot be accepted.")

        now = datetime.now(timezone.utc)
        chosen.status = QuotationStatus.ACCEPTED
        chosen.decided_at = now

        # Update service request and mark competing quotes as UNSELECTED while preserving history
        for req in state.service_requests:
            if req.request_id == chosen.service_request_id:
                req.status = ServiceRequestStatus.SELECTED
                req.updated_at = now
            elif req.shipment_id == shipment.shipment_id and req.service_category == ServiceCategory.FREIGHT_QUOTATION:
                if req.status not in {ServiceRequestStatus.REJECTED, ServiceRequestStatus.CLOSED}:
                    req.status = ServiceRequestStatus.CLOSED
                    req.updated_at = now

        unselected_providers: List[QuotationRecord] = []
        for quote in state.quotations:
            if quote.shipment_id == shipment.shipment_id and quote.quotation_id != chosen.quotation_id:
                if quote.status == QuotationStatus.SUBMITTED:
                    quote.status = QuotationStatus.UNSELECTED
                    quote.decided_at = now
                    unselected_providers.append(quote)

        shipment.assigned_providers[ProviderCategory.FREIGHT_FORWARDER.value] = AssignedProviderSlot(
            category=ProviderCategory.FREIGHT_FORWARDER,
            provider_id=chosen.provider_id,
            provider_user_id=chosen.provider_user_id,
            company_name=chosen.provider_name,
            assigned_by=actor_user_id,
            assigned_at=now,
            quotation_id=chosen.quotation_id,
        )
        if MILESTONE_INDEX[shipment.current_milestone] < MILESTONE_INDEX[ShipmentMilestoneStage.QUOTATION_ACCEPTED]:
            shipment.current_milestone = ShipmentMilestoneStage.QUOTATION_ACCEPTED
            shipment.milestone_history.append(
                MilestoneHistoryEntry(
                    stage=ShipmentMilestoneStage.QUOTATION_ACCEPTED,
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
        current_idx = MILESTONE_INDEX[shipment.current_milestone]
        items: List[MilestoneDocumentEligibility] = []
        for doc_type, rule in DOCUMENT_RULES.items():
            req_stage: ShipmentMilestoneStage = rule["required_stage"]
            req_idx = MILESTONE_INDEX[req_stage]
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
        state = self._load_state()
        shipment = self._find_shipment(state, shipment_id)
        effective_role = self._require_shipment_participant(state, shipment, actor_user_id, actor_role)
        rule = DOCUMENT_RULES[payload.document_type]
        req_stage: ShipmentMilestoneStage = rule["required_stage"]
        if MILESTONE_INDEX[shipment.current_milestone] < MILESTONE_INDEX[req_stage]:
            raise EcosystemValidationError(
                f"Document '{rule['label']}' is not eligible yet; shipment must reach milestone {req_stage.value}."
            )

        now = datetime.now(timezone.utc)
        existing_same = [
            d
            for d in state.documents
            if d.shipment_id == shipment_id and d.document_type == payload.document_type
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
        allowed_cats = payload.shared_categories if payload.shared_categories is not None else list(rule["default_categories"])
        # Ensure uploader's own category can view what they uploaded
        uploader_provider = self._find_provider_by_user(state, actor_user_id)
        if uploader_provider and uploader_provider.category not in allowed_cats:
            allowed_cats.append(uploader_provider.category)

        doc = EcosystemDocumentRecord(
            document_id=f"EDOC-{uuid.uuid4().hex[:8].upper()}",
            shipment_id=shipment_id,
            document_type=payload.document_type,
            file_name=payload.file_name,
            mime_type=payload.mime_type,
            file_size_bytes=payload.file_size_bytes,
            version=next_version,
            previous_document_id=prev_doc_id,
            status=EcosystemDocumentStatus.UPLOADED,
            uploaded_by_user_id=actor_user_id,
            uploaded_by_name=actor_name,
            uploaded_by_role=effective_role,
            uploaded_at=now,
            summary=payload.summary or f"{rule['label']} v{next_version} uploaded by {actor_name}.",
            allowed_categories=allowed_cats,
            requires_authorized_external_issuance=rule["external_issuer_note"] is not None,
            issuance_notice=rule["external_issuer_note"],
        )
        state.documents.insert(0, doc)

        # Notify exporter and shared providers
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
        if effective_role not in {"customs_broker", "freight_forwarder", "exporter", "shipping_line"}:
            raise EcosystemAccessError(f"Role '{effective_role}' is not permitted to review document status.")
        if not self._can_view_document(shipment, doc, actor_user_id):
            raise EcosystemAccessError("You do not have permission to access this private shipment document.")

        doc.status = EcosystemDocumentStatus(payload.status)
        if payload.review_note:
            doc.review_note = payload.review_note
        actor_name = self._resolve_actor_name(state, actor_user_id, shipment.exporter_name)
        self._record_activity(
            state,
            shipment_id=doc.shipment_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            actor_role=effective_role,
            action="DOCUMENT_REVIEWED",
            description=f"Marked {doc.file_name} as {doc.status.value}.",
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
