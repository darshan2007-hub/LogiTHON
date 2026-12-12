"""Template-faithful PDF generation and field-mapping engine for LogiConnect.

Preserves the exact layout, typography, colors, sections, tables, and sign-off blocks
of the three official LogiConnect document templates:
  1. bill_of_lading (Bill of Lading)
  2. international_freight_quotation (International Freight Quotation - USD)
  3. domestic_freight_quotation (Domestic Freight Quotation - INR + 18% GST)

Never fabricates missing shipment details: missing mandatory fields are flagged
explicitly in the prefill payload and rejected before final PDF persistence.
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import pymupdf as fitz

from app.ecosystem.ecosystem_schemas import (
    CarrierBookingRecord,
    DocumentTemplateId,
    DocumentTemplatePrefillResponse,
    DocumentTemplateSummary,
    EcosystemDocumentType,
    EcosystemShipmentRecord,
    ProviderCategory,
    QuotationRecord,
    ShipmentTransportMode,
    TemplateFieldSpec,
    TemplateLineItem,
    VehicleDetailsRecord,
)

if TYPE_CHECKING:
    from app.ecosystem.ecosystem_service import EcosystemState

# Visual tokens matching the uploaded PDF templates
TERRACOTTA = (0.784, 0.294, 0.157)  # #C84B28
INK = (0.110, 0.110, 0.110)
MUTED = (0.435, 0.415, 0.388)
CARD_BG = (0.988, 0.976, 0.961)
TINT_BG = (0.976, 0.918, 0.890)
BORDER = (0.875, 0.855, 0.824)
WHITE = (1.0, 1.0, 1.0)
ROW_ALT = (0.988, 0.980, 0.970)

DRAFT_DISCLAIMER = (
    "DRAFT — Generated via LogiConnect template engine for review only. "
    "Not an officially issued carrier, airline, or customs authority document."
)


def _select_unicode_font() -> Tuple[Optional[str], Optional[str]]:
    """Return regular and bold font paths supporting ₹ and Unicode when available."""
    candidates = [
        (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
        (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for reg, bold in candidates:
        if os.path.exists(reg) and os.path.exists(bold):
            return reg, bold
    return None, None


TEMPLATE_CATALOG: Dict[DocumentTemplateId, Dict[str, Any]] = {
    "bill_of_lading": {
        "title": "Bill of Lading",
        "subtitle": "Original – Not Negotiable (Sea Freight Draft)",
        "document_type": EcosystemDocumentType.BILL_OF_LADING,
        "allowed_roles": ["shipping_line", "freight_forwarder"],
        "supported_modes": [ShipmentTransportMode.SEA_FREIGHT],
        "currency": "USD",
        "default_shared_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.SHIPPING_LINE,
            ProviderCategory.CUSTOMS_BROKER,
        ],
    },
    "international_freight_quotation": {
        "title": "International Freight Quotation",
        "subtitle": "Itemized Export Freight Estimate (USD)",
        "document_type": EcosystemDocumentType.FREIGHT_QUOTATION_DOC,
        "allowed_roles": ["freight_forwarder", "exporter"],
        "supported_modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "currency": "USD",
        "default_shared_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
        ],
    },
    "domestic_freight_quotation": {
        "title": "Domestic Freight Quotation",
        "subtitle": "Inland Pickup & Port Haulage Estimate (INR + 18% GST)",
        "document_type": EcosystemDocumentType.TRANSPORT_ASSIGNMENT_DOC,
        "allowed_roles": ["transporter", "freight_forwarder"],
        "supported_modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "currency": "INR",
        "default_shared_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.TRANSPORTER,
            ProviderCategory.WAREHOUSE,
        ],
    },
    "commercial_invoice": {
        "title": "Commercial Invoice",
        "subtitle": "Export Commercial Invoice (Multi-Item + Freight & Insurance)",
        "document_type": EcosystemDocumentType.COMMERCIAL_INVOICE,
        "allowed_roles": ["exporter", "freight_forwarder"],
        "supported_modes": [ShipmentTransportMode.SEA_FREIGHT, ShipmentTransportMode.AIR_FREIGHT],
        "currency": "USD / INR",
        "default_shared_categories": [
            ProviderCategory.FREIGHT_FORWARDER,
            ProviderCategory.CUSTOMS_BROKER,
            ProviderCategory.DESTINATION_AGENT,
        ],
    },
}


def list_permitted_templates(actor_role: Optional[str]) -> List[DocumentTemplateSummary]:
    """Return only document templates permitted for the authenticated user's role."""
    normalized = (actor_role or "").strip().lower()
    results: List[DocumentTemplateSummary] = []
    for tpl_id, cfg in TEMPLATE_CATALOG.items():
        if normalized == "admin" or normalized in cfg["allowed_roles"]:
            results.append(
                DocumentTemplateSummary(
                    template_id=tpl_id,
                    title=cfg["title"],
                    subtitle=cfg["subtitle"],
                    document_type=cfg["document_type"],
                    allowed_roles=list(cfg["allowed_roles"]),
                    supported_modes=list(cfg["supported_modes"]),
                    currency=cfg["currency"],
                    draft_disclaimer=DRAFT_DISCLAIMER,
                )
            )
    return results


def _format_today() -> str:
    return datetime.now(timezone.utc).strftime("%d %b %Y")


def _parse_amount(raw: str) -> float:
    cleaned = (raw or "").replace(",", "").replace("$", "").replace("₹", "").replace("INR", "").replace("USD", "").strip()
    if not cleaned or cleaned in {"-", "–"}:
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _find_latest_booking(state: EcosystemState, shipment_id: str) -> Optional[CarrierBookingRecord]:
    bookings = [b for b in state.carrier_bookings if b.shipment_id == shipment_id and b.booking_status != "cancelled"]
    return bookings[-1] if bookings else None


def _find_quotation(
    state: EcosystemState, shipment_id: str, quotation_type: str
) -> Optional[QuotationRecord]:
    matches = [
        q
        for q in state.quotations
        if q.shipment_id == shipment_id and q.quotation_type == quotation_type
    ]
    accepted = [q for q in matches if q.status.value == "accepted"]
    if accepted:
        return accepted[-1]
    return matches[-1] if matches else None


def _find_vehicle(state: EcosystemState, shipment_id: str) -> Optional[VehicleDetailsRecord]:
    vehicles = [v for v in state.vehicles if v.shipment_id == shipment_id]
    return vehicles[-1] if vehicles else None


def build_template_prefill(
    state: EcosystemState,
    shipment: EcosystemShipmentRecord,
    template_id: DocumentTemplateId,
    *,
    exporter_user: Optional[Any] = None,
    actor_user: Optional[Any] = None,
) -> DocumentTemplatePrefillResponse:
    """Auto-populate template fields strictly from real shipment/partner data without fabrication."""
    cfg = TEMPLATE_CATALOG[template_id]
    booking = _find_latest_booking(state, shipment.shipment_id)
    ff_quote = _find_quotation(state, shipment.shipment_id, "freight_forwarder")
    tr_quote = _find_quotation(state, shipment.shipment_id, "transporter")
    vehicle = _find_vehicle(state, shipment.shipment_id)

    assigned_ff = shipment.assigned_providers.get("freight_forwarder")
    assigned_sl = shipment.assigned_providers.get("shipping_line")
    assigned_tr = shipment.assigned_providers.get("transporter")
    assigned_cb = shipment.assigned_providers.get("customs_broker")

    exp_company = shipment.exporter_name or (getattr(exporter_user, "company", "") if exporter_user else "")
    exp_contact = getattr(exporter_user, "name", "") if exporter_user else ""
    exp_email = getattr(exporter_user, "email", "") if exporter_user else ""
    exp_phone = getattr(exporter_user, "phone", "") if exporter_user else ""
    exp_location = getattr(exporter_user, "location", "") if exporter_user else ""
    exp_country = getattr(exporter_user, "country", "India") if exporter_user else "India"

    fields: List[TemplateFieldSpec] = []
    line_items: List[TemplateLineItem] = []

    if template_id == "bill_of_lading":
        seq = len([d for d in state.documents if d.shipment_id == shipment.shipment_id and d.document_type == EcosystemDocumentType.BILL_OF_LADING]) + 1
        bl_no = f"LC-BL-{datetime.now(timezone.utc).year}-{seq:03d}-DRAFT"
        booking_ref = booking.booking_reference if booking else ""
        vessel_voy = (
            f"{booking.vessel_or_flight_name} / {booking.voyage_or_flight_number}".strip(" /")
            if booking and (booking.vessel_or_flight_name or booking.voyage_or_flight_number)
            else ""
        )
        shipping_line_name = (
            (booking.carrier_name if booking else "")
            or (assigned_sl.company_name if assigned_sl else "")
        )
        forwarder_name = assigned_ff.company_name if assigned_ff else ""
        booking_date = booking.confirmed_at.strftime("%d %b %Y") if booking else ""
        total_freight = f"{ff_quote.currency} {ff_quote.total_cost:,.2f}" if ff_quote else ""

        raw_specs = [
            ("bl_number", "B/L Draft Reference", "Header", True, bl_no, "Auto-generated draft B/L sequence"),
            ("shipment_id", "Shipment ID", "Header", True, shipment.shipment_id, "shipment.shipment_id"),
            ("booking_ref", "Booking Reference", "Header", True, booking_ref, "carrier_booking.booking_reference"),
            ("date_of_issue", "Draft Date", "Header", True, _format_today(), "Current UTC date"),
            ("shipper_company", "Shipper / Exporter Company", "1. Shipper / Exporter", True, exp_company, "shipment.exporter_name"),
            ("shipper_address", "Shipper Street / Details", "1. Shipper / Exporter", False, shipment.shipper_details or exp_location, "shipment.shipper_details"),
            ("shipper_city_country", "Shipper City, State, Country", "1. Shipper / Exporter", True, f"{shipment.origin}, {exp_country}".strip(", "), "shipment.origin"),
            ("shipper_iec_phone", "Shipper IEC & Phone", "1. Shipper / Exporter", False, exp_phone, "exporter.phone / IEC"),
            ("consignee_name", "Consignee Name & Details", "2. Consignee", True, shipment.consignee_details or "", "shipment.consignee_details"),
            ("consignee_city_country", "Consignee City / Country", "2. Consignee", True, shipment.destination, "shipment.destination"),
            ("consignee_contact", "Consignee Email / Phone", "2. Consignee", False, "", "Enter consignee email / phone if available"),
            ("notify_party_name", "Notify Party Name", "3. Notify Party", False, "", "Optional notify party"),
            ("notify_party_address", "Notify Party Address / Contact", "3. Notify Party", False, "", "Optional notify party contact"),
            ("shipping_line_name", "Carrier / Shipping Line", "4. Carrier / Shipping Line", True, shipping_line_name, "carrier_booking.carrier_name"),
            ("forwarder_name", "Freight Forwarder", "4. Carrier / Shipping Line", False, forwarder_name, "assigned_providers.freight_forwarder"),
            ("carrier_ref", "Carrier Reference / Code", "4. Carrier / Shipping Line", False, booking.carrier_code if booking else "", "carrier_booking.carrier_code"),
            ("booking_confirmed_date", "Booking Confirmed Date", "4. Carrier / Shipping Line", False, booking_date, "carrier_booking.confirmed_at"),
            ("vessel_voyage", "Vessel / Voyage No.", "5. Routing (Sea Freight)", True, vessel_voy, "carrier_booking.vessel_or_flight_name"),
            ("place_of_receipt", "Place of Receipt (ICD / Factory)", "5. Routing (Sea Freight)", True, shipment.origin, "shipment.origin"),
            ("port_of_loading", "Port of Loading", "5. Routing (Sea Freight)", True, booking.origin_port if booking else shipment.origin_port, "shipment.origin_port"),
            ("port_of_discharge", "Port of Discharge", "5. Routing (Sea Freight)", True, booking.destination_port if booking else shipment.destination_port, "shipment.destination_port"),
            ("place_of_delivery", "Place of Delivery", "5. Routing (Sea Freight)", True, shipment.destination, "shipment.destination"),
            ("freight_terms", "Freight Terms (Prepaid / Collect)", "6. Freight & Charges", True, "Prepaid", "Standard freight terms"),
            ("incoterm", "Incoterm", "6. Freight & Charges", True, "", "Specify FOB / CIF / EXW"),
            ("declared_value", "Declared Cargo Value", "6. Freight & Charges", False, "", "Optional declared value"),
            ("total_freight", "Total Freight", "6. Freight & Charges", False, total_freight, "accepted_quotation.total_cost"),
            ("originals_issued", "Originals Issued", "6. Freight & Charges", False, "DRAFT (0 / 3)", "Draft preview"),
        ]
        container_text = booking.container_or_space_details if booking and booking.container_or_space_details else shipment.container_type
        line_items.append(
            TemplateLineItem(
                container_marks=f"{container_text} · Marks: {shipment.shipment_id}",
                packages=str(shipment.packages_count) if shipment.packages_count else "",
                description=f"{shipment.cargo_name} ({shipment.cargo_type})",
                hs_code=shipment.hs_code or "",
                gross_weight=f"{shipment.gross_weight_kg:g} kg",
                cbm=shipment.dimensions_cm or "",
            )
        )

    elif template_id == "international_freight_quotation":
        seq = len([q for q in state.quotations if q.shipment_id == shipment.shipment_id]) + 1
        quote_id = ff_quote.quotation_id if ff_quote else f"LC-QT-{datetime.now(timezone.utc).year}-{seq:03d}"
        prepared_by = (
            (ff_quote.provider_name if ff_quote else "")
            or (assigned_ff.company_name if assigned_ff else "")
            or (getattr(actor_user, "company", "") if actor_user else "")
        )
        mode_label = "Air freight" if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT else "Sea freight"
        scope = (
            ff_quote.service_details
            if ff_quote
            else f"International {mode_label.lower()} for {shipment.cargo_name} ({shipment.cargo_type}) from {shipment.origin_port} to {shipment.destination_port}."
        )
        raw_specs = [
            ("quote_id", "Quote ID", "1. Quotation Details", True, quote_id, "quotation.quotation_id"),
            ("shipment_id", "Shipment ID", "1. Quotation Details", True, shipment.shipment_id, "shipment.shipment_id"),
            ("quote_date", "Quotation Date", "1. Quotation Details", True, _format_today(), "Current UTC date"),
            ("valid_until", "Valid Until", "1. Quotation Details", True, ff_quote.validity_until if ff_quote else "", "quotation.validity_until"),
            ("prepared_by", "Prepared By (Forwarder)", "1. Quotation Details", True, prepared_by, "forwarder.company"),
            ("exporter_company", "Exporter Company", "2. Exporter Details", True, exp_company, "shipment.exporter_name"),
            ("exporter_contact", "Exporter Contact Name", "2. Exporter Details", False, exp_contact, "exporter.name"),
            ("exporter_email", "Exporter Email", "2. Exporter Details", False, exp_email, "exporter.email"),
            ("exporter_phone", "Exporter Phone", "2. Exporter Details", False, exp_phone, "exporter.phone"),
            ("exporter_iec_gstin", "IEC / GSTIN", "2. Exporter Details", False, "", "Enter exporter IEC / GSTIN if available"),
            ("origin", "Origin Port / Airport", "3. Shipment Details", True, shipment.origin_port, "shipment.origin_port"),
            ("destination", "Destination Port / Airport", "3. Shipment Details", True, shipment.destination_port, "shipment.destination_port"),
            ("mode", "Transport Mode", "3. Shipment Details", True, mode_label, "shipment.transport_mode"),
            ("incoterm", "Incoterm", "3. Shipment Details", True, "", "Specify FOB / CIF / DDP"),
            ("gross_weight", "Gross Weight", "3. Shipment Details", True, f"{shipment.gross_weight_kg:g} kg", "shipment.gross_weight_kg"),
            ("scope_of_work", "Scope of Work", "5. Scope of Work", True, scope, "quotation.service_details"),
            ("notes_terms", "Notes & Terms", "4. Notes & Terms", False, ff_quote.terms if ff_quote and ff_quote.terms else "Non-binding estimate. Final charges subject to actual weight and carrier confirmation.", "quotation.terms"),
        ]
        if ff_quote:
            for label, val in [
                ("Main Freight Charges", ff_quote.freight_charges),
                ("Origin Transport & Drayage", ff_quote.transport_charges),
                ("Handling & Terminal Charges", ff_quote.handling_charges),
                ("Customs Clearance Charges", ff_quote.customs_charges),
                ("Fuel Surcharge", ff_quote.fuel_surcharge),
                ("Security Surcharge", ff_quote.security_surcharge),
                ("Other Charges", ff_quote.other_charges),
            ]:
                if val and val > 0:
                    line_items.append(
                        TemplateLineItem(
                            description=label,
                            dims_cm=shipment.dimensions_cm or "-",
                            weight=f"{shipment.gross_weight_kg:g} kg" if label == "Main Freight Charges" else "-",
                            rate_per_kg=f"${ff_quote.rate_per_kg:,.2f}" if label == "Main Freight Charges" and ff_quote.rate_per_kg else "-",
                            amount=f"${val:,.2f}",
                        )
                    )
        if not line_items:
            line_items.append(
                TemplateLineItem(
                    description=f"{mode_label} — {shipment.cargo_name}",
                    dims_cm=shipment.dimensions_cm or "-",
                    weight=f"{shipment.gross_weight_kg:g} kg",
                    rate_per_kg="",
                    amount="",
                )
            )

    else:  # domestic_freight_quotation
        seq = len([q for q in state.quotations if q.shipment_id == shipment.shipment_id]) + 1
        quote_id = tr_quote.quotation_id if tr_quote else f"LC-DOM-{datetime.now(timezone.utc).year}-{seq:03d}"
        prepared_by = (
            (tr_quote.provider_name if tr_quote else "")
            or (assigned_tr.company_name if assigned_tr else "")
            or (assigned_ff.company_name if assigned_ff else "")
            or (getattr(actor_user, "company", "") if actor_user else "")
        )
        pickup_loc = vehicle.pickup_location if vehicle else shipment.origin
        delivery_loc = vehicle.delivery_destination if vehicle else shipment.origin_port
        scope = (
            tr_quote.service_details
            if tr_quote
            else f"Domestic pickup and inland road haulage of {shipment.cargo_name} from {pickup_loc} to {delivery_loc}."
        )
        raw_specs = [
            ("quote_id", "Quote ID", "1. Quotation Details", True, quote_id, "quotation.quotation_id"),
            ("shipment_id", "Shipment ID", "1. Quotation Details", True, shipment.shipment_id, "shipment.shipment_id"),
            ("quote_date", "Quotation Date", "1. Quotation Details", True, _format_today(), "Current UTC date"),
            ("valid_until", "Valid Until", "1. Quotation Details", True, tr_quote.validity_until if tr_quote else "", "quotation.validity_until"),
            ("prepared_by", "Prepared By (Transporter / Forwarder)", "1. Quotation Details", True, prepared_by, "transporter.company"),
            ("exporter_company", "Exporter Company", "2. Exporter Details", True, exp_company, "shipment.exporter_name"),
            ("exporter_contact", "Exporter Contact Name", "2. Exporter Details", False, exp_contact, "exporter.name"),
            ("exporter_email", "Exporter Email", "2. Exporter Details", False, exp_email, "exporter.email"),
            ("exporter_phone", "Exporter Phone", "2. Exporter Details", False, exp_phone, "exporter.phone"),
            ("exporter_iec_gstin", "IEC / GSTIN", "2. Exporter Details", False, "", "Enter exporter IEC / GSTIN if available"),
            ("pickup", "Pickup Location", "3. Shipment Details", True, pickup_loc, "vehicle.pickup_location / shipment.origin"),
            ("delivery", "Delivery Port / ICD", "3. Shipment Details", True, delivery_loc, "vehicle.delivery_destination / shipment.origin_port"),
            ("mode", "Transport Mode", "3. Shipment Details", True, "Road freight", "Inland transport"),
            ("cargo", "Cargo Description", "3. Shipment Details", True, f"{shipment.cargo_name} ({shipment.cargo_type})", "shipment.cargo_name"),
            ("gross_weight", "Gross Weight", "3. Shipment Details", True, f"{shipment.gross_weight_kg:g} kg", "shipment.gross_weight_kg"),
            ("scope_of_work", "Scope of Work", "5. Scope of Work", True, scope, "quotation.service_details"),
            ("notes_terms", "Notes & Terms", "4. Notes & Terms", False, tr_quote.terms if tr_quote and tr_quote.terms else "Non-binding estimate valid for 30 days. GST at 18% is included in the total.", "quotation.terms"),
        ]
        if tr_quote:
            for label, val in [
                ("Inland Road Haulage", tr_quote.transport_charges or tr_quote.freight_charges),
                ("Loading & Handling", tr_quote.handling_charges),
                ("Other / Escort Charges", tr_quote.other_charges),
            ]:
                if val and val > 0:
                    line_items.append(
                        TemplateLineItem(
                            description=label,
                            dims_cm=shipment.dimensions_cm or "-",
                            weight=f"{shipment.gross_weight_kg:g} kg" if label == "Inland Road Haulage" else "-",
                            rate_per_kg="-",
                            amount=f"{val:,.2f}",
                        )
                    )
        if not line_items:
            line_items.append(
                TemplateLineItem(
                    description=f"Road Haulage — {shipment.cargo_name}",
                    dims_cm=shipment.dimensions_cm or "-",
                    weight=f"{shipment.gross_weight_kg:g} kg",
                    rate_per_kg="",
                    amount="",
                )
            )

    if template_id == "commercial_invoice":
        seq = len([d for d in state.documents if d.shipment_id == shipment.shipment_id and d.document_type == EcosystemDocumentType.COMMERCIAL_INVOICE]) + 1
        inv_no = f"LC-INV-{datetime.now(timezone.utc).year}-{seq:03d}"
        customs_rec = next((c for c in state.customs_clearances if c.shipment_id == shipment.shipment_id), None)
        sb_info = ""
        if customs_rec and customs_rec.shipping_bill_number:
            sb_info = customs_rec.shipping_bill_number
        air_bk = next((a for a in state.air_bookings if a.shipment_id == shipment.shipment_id and a.booking_status != "cancelled"), None)
        vessel_flight_veh = (
            (f"{booking.vessel_or_flight_name} / {booking.voyage_or_flight_number}".strip(" /") if booking else "")
            or (f"{air_bk.airline_name} {air_bk.flight_number}".strip() if air_bk else "")
            or (f"{vehicle.vehicle_type} ({vehicle.vehicle_number})" if vehicle else "")
        )
        awb_bl_cntr = (
            (booking.container_or_space_details if booking and booking.container_or_space_details else "")
            or (air_bk.awb_number or air_bk.mawb_number or air_bk.booking_reference if air_bk else "")
            or (booking.booking_reference if booking else "")
        )
        ship_date = (
            (booking.scheduled_departure if booking else "")
            or (air_bk.scheduled_departure if air_bk else "")
            or shipment.preferred_vessel_date
            or shipment.preferred_flight_date
            or shipment.cargo_ready_date
            or ""
        )
        mode_disp = "Air Freight" if shipment.transport_mode == ShipmentTransportMode.AIR_FREIGHT else "Sea Freight"
        dest_country = shipment.destination.split(",")[-1].strip() if "," in shipment.destination else shipment.destination
        exporter_block = "\n".join(
            part for part in [exp_company, shipment.shipper_details or exp_location, shipment.origin, exp_phone] if part
        )
        freight_prefill = (
            f"{ff_quote.freight_charges:.2f}"
            if ff_quote and ff_quote.freight_charges
            else (f"{ff_quote.total_cost:.2f}" if ff_quote else "")
        )
        raw_specs = [
            ("exporter_shipper", "Exporter / Shipper", "1. Parties & Reference", True, exporter_block, "shipment.exporter_name / shipper_details"),
            ("exporter_iec_gstin", "IEC / GSTIN / PAN / AD Code", "1. Parties & Reference", False, "", "Enter exporter IEC / GSTIN / PAN / AD Code"),
            ("invoice_no", "Invoice No.", "1. Parties & Reference", True, inv_no, "Auto-generated draft invoice number"),
            ("invoice_date", "Invoice Date", "1. Parties & Reference", True, _format_today(), "Current UTC date"),
            ("buyer_po_no", "Buyer's Order / PO No.", "1. Parties & Reference", False, "", "Enter buyer purchase order reference"),
            ("lc_no", "Letter of Credit No.", "1. Parties & Reference", False, "", "Enter L/C reference if applicable"),
            ("shipment_id", "LogiConnect Shipment ID", "1. Parties & Reference", True, shipment.shipment_id, "shipment.shipment_id"),
            ("shipping_bill_no_date", "Shipping Bill No. & Date", "1. Parties & Reference", False, sb_info, "Populated only when CHA records Shipping Bill"),
            ("incoterms", "Incoterms / Terms of Sale", "2. Commercial Terms", True, "", "e.g. FOB Chennai / CIF Hamburg"),
            ("payment_terms", "Payment Terms", "2. Commercial Terms", False, "", "e.g. 100% LC at sight / 30 Days T/T"),
            ("currency", "Currency (INR / USD)", "2. Commercial Terms", True, ff_quote.currency if ff_quote else "USD", "USD or INR"),
            ("consignee", "Consignee (Ship To)", "3. Consignee & Routing", True, shipment.consignee_details or "", "shipment.consignee_details"),
            ("buyer_importer", "Buyer / Importer (If Different)", "3. Consignee & Routing", False, "", "Optional buyer if different from consignee"),
            ("notify_party", "Notify Party", "3. Consignee & Routing", False, "", "Optional notify party"),
            ("country_of_origin", "Country of Origin", "3. Consignee & Routing", True, exp_country or "India", "exporter.country"),
            ("country_of_destination", "Country of Final Destination", "3. Consignee & Routing", True, dest_country, "shipment.destination"),
            ("port_of_loading", "Port of Loading", "3. Consignee & Routing", True, shipment.origin_port, "shipment.origin_port"),
            ("port_of_discharge", "Port of Discharge", "3. Consignee & Routing", True, shipment.destination_port, "shipment.destination_port"),
            ("mode_of_transport", "Mode of Transport", "4. Transport & Partners", True, mode_disp, "shipment.transport_mode"),
            ("vessel_flight_vehicle", "Vessel / Flight / Vehicle", "4. Transport & Partners", False, vessel_flight_veh, "carrier_booking / air_booking / vehicle"),
            ("awb_bl_container", "AWB / BL / Container No.", "4. Transport & Partners", False, awb_bl_cntr, "carrier_booking / container_type"),
            ("date_of_shipment", "Date of Shipment", "4. Transport & Partners", False, ship_date, "preferred departure / cargo ready date"),
            ("freight_forwarder", "Freight Forwarder", "4. Transport & Partners", False, assigned_ff.company_name if assigned_ff else "", "assigned_providers.freight_forwarder"),
            ("customs_broker", "Customs Broker (CHA)", "4. Transport & Partners", False, assigned_cb.company_name if assigned_cb else "", "assigned_providers.customs_broker"),
            ("total_packages", "Total No. of Packages", "4. Transport & Partners", False, str(shipment.packages_count) if shipment.packages_count else "", "shipment.packages_count"),
            ("total_net_weight", "Total Net Weight (kg)", "4. Transport & Partners", False, f"{shipment.gross_weight_kg:g}", "shipment.gross_weight_kg"),
            ("total_gross_weight", "Total Gross Weight (kg)", "4. Transport & Partners", False, f"{shipment.gross_weight_kg:g}", "shipment.gross_weight_kg"),
            ("freight_amount", "Freight Charges", "5. Totals & Declaration", False, freight_prefill, "Optional freight charge added to total"),
            ("insurance_amount", "Insurance Charges", "5. Totals & Declaration", False, "", "Optional insurance charge added to total"),
            ("amount_in_words", "Amount in Words", "5. Totals & Declaration", False, "", "Auto-computed from total if left blank"),
            ("gst_export_status", "GST / Export Status", "5. Totals & Declaration", False, "", "e.g. Under LUT, without payment of IGST"),
            ("signatory_name_designation", "Name & Designation", "6. Sign-Off", False, exp_contact, "Authorized exporter signatory"),
            ("signatory_date_place", "Date & Place", "6. Sign-Off", False, f"{_format_today()} · {shipment.origin}".strip(" ·"), "Date & origin place"),
        ]
        line_items.append(
            TemplateLineItem(
                description=shipment.cargo_name,
                hs_code=shipment.hs_code or "",
                qty=str(shipment.packages_count) if shipment.packages_count else "",
                unit="PKGS" if shipment.packages_count else "PCS",
                net_weight=f"{shipment.gross_weight_kg:g}",
                unit_price="",
                total_value="",
            )
        )

    missing_mandatory: List[str] = []
    for key, label, section, required, value, hint in raw_specs:
        is_missing = required and not str(value or "").strip()
        if is_missing:
            missing_mandatory.append(label)
        fields.append(
            TemplateFieldSpec(
                key=key,
                label=label,
                section=section,
                required=required,
                value=str(value or ""),
                missing=is_missing,
                source_hint=hint,
            )
        )

    return DocumentTemplatePrefillResponse(
        template_id=template_id,
        title=cfg["title"],
        shipment_id=shipment.shipment_id,
        document_type=cfg["document_type"],
        draft_disclaimer=DRAFT_DISCLAIMER,
        fields=fields,
        line_items=line_items,
        missing_mandatory_fields=missing_mandatory,
        default_shared_categories=list(cfg["default_shared_categories"]),
    )


def validate_required_fields(
    template_id: DocumentTemplateId,
    submitted_fields: Dict[str, str],
    line_items: List[TemplateLineItem],
) -> List[str]:
    """Return list of missing mandatory field labels so we never fabricate blank values."""
    missing: List[str] = []
    required_labels: Dict[DocumentTemplateId, List[Tuple[str, str]]] = {
        "bill_of_lading": [
            ("bl_number", "B/L Draft Reference"),
            ("shipment_id", "Shipment ID"),
            ("booking_ref", "Booking Reference"),
            ("shipper_company", "Shipper / Exporter Company"),
            ("consignee_name", "Consignee Name & Details"),
            ("shipping_line_name", "Carrier / Shipping Line"),
            ("vessel_voyage", "Vessel / Voyage No."),
            ("port_of_loading", "Port of Loading"),
            ("port_of_discharge", "Port of Discharge"),
            ("incoterm", "Incoterm"),
        ],
        "international_freight_quotation": [
            ("quote_id", "Quote ID"),
            ("shipment_id", "Shipment ID"),
            ("valid_until", "Valid Until"),
            ("prepared_by", "Prepared By (Forwarder)"),
            ("exporter_company", "Exporter Company"),
            ("origin", "Origin Port / Airport"),
            ("destination", "Destination Port / Airport"),
            ("incoterm", "Incoterm"),
            ("scope_of_work", "Scope of Work"),
        ],
        "domestic_freight_quotation": [
            ("quote_id", "Quote ID"),
            ("shipment_id", "Shipment ID"),
            ("valid_until", "Valid Until"),
            ("prepared_by", "Prepared By (Transporter / Forwarder)"),
            ("exporter_company", "Exporter Company"),
            ("pickup", "Pickup Location"),
            ("delivery", "Delivery Port / ICD"),
            ("scope_of_work", "Scope of Work"),
        ],
        "commercial_invoice": [
            ("exporter_shipper", "Exporter / Shipper"),
            ("invoice_no", "Invoice No."),
            ("invoice_date", "Invoice Date"),
            ("shipment_id", "LogiConnect Shipment ID"),
            ("incoterms", "Incoterms / Terms of Sale"),
            ("currency", "Currency (INR / USD)"),
            ("consignee", "Consignee (Ship To)"),
            ("country_of_origin", "Country of Origin"),
            ("country_of_destination", "Country of Final Destination"),
            ("port_of_loading", "Port of Loading"),
            ("port_of_discharge", "Port of Discharge"),
        ],
    }
    for key, label in required_labels[template_id]:
        if not (submitted_fields.get(key) or "").strip():
            missing.append(label)

    if template_id in {"international_freight_quotation", "domestic_freight_quotation"}:
        if not line_items or not any(_parse_amount(item.amount) > 0 for item in line_items):
            missing.append("At least one priced line item amount")
    elif template_id == "bill_of_lading":
        if not line_items or not any((item.description or "").strip() for item in line_items):
            missing.append("Order Information cargo line")
    elif template_id == "commercial_invoice":
        if not line_items or not any(
            (item.description or "").strip() and _compute_invoice_row_total(item) > 0
            for item in line_items
        ):
            missing.append("At least one product line with description and unit price / total value")

    return missing


def _draw_qr_matrix(page: fitz.Page, x: float, y: float, size: float, payload: str) -> None:
    """Draw a deterministic crisp verification matrix matching the top-right QR box."""
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    n = 15
    cell = size / n
    page.draw_rect(fitz.Rect(x, y, x + size, y + size), color=None, fill=WHITE)
    for r in range(n):
        for c in range(n):
            in_tl = r < 4 and c < 4
            in_tr = r < 4 and c >= n - 4
            in_bl = r >= n - 4 and c < 4
            if in_tl or in_tr or in_bl:
                border = (r in {0, 3} or c in {0, 3} or c in {n - 4, n - 1} or r in {n - 4, n - 1})
                center = (r in {1, 2} and c in {1, 2}) or (r in {1, 2} and c in {n - 3, n - 2}) or (r in {n - 3, n - 2} and c in {1, 2})
                fill = border or center
            else:
                byte_val = digest[(r * n + c) % len(digest)]
                fill = (byte_val >> ((r + c) % 8)) & 1 == 1
            if fill:
                page.draw_rect(
                    fitz.Rect(x + c * cell, y + r * cell, x + (c + 1) * cell, y + (r + 1) * cell),
                    color=None,
                    fill=INK,
                )


def _draw_section_box(
    page: fitz.Page,
    rect: fitz.Rect,
    title: str,
    lines: List[str],
    *,
    font_name: str,
    bold_font: str,
) -> None:
    page.draw_rect(rect, color=BORDER, fill=WHITE, width=0.75)
    hdr = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + 18)
    page.draw_rect(hdr, color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(
        fitz.Point(rect.x0 + 8, rect.y0 + 12.5),
        title,
        fontsize=8,
        fontname=bold_font,
        color=WHITE,
    )
    body_rect = fitz.Rect(rect.x0 + 8, rect.y0 + 23, rect.x1 - 8, rect.y1 - 6)
    body_text = "\n".join(line for line in lines if line is not None)
    page.insert_textbox(
        body_rect,
        body_text,
        fontsize=8.2,
        fontname=font_name,
        color=INK,
        lineheight=1.35,
    )


def _render_bill_of_lading_pdf(
    fields: Dict[str, str],
    line_items: List[TemplateLineItem],
    *,
    font_name: str,
    bold_font: str,
) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    margin = 28.0
    right = 595.0 - margin

    # Top-left LC badge & brand
    page.draw_rect(fitz.Rect(margin, 24, margin + 26, 50), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(margin + 5.5, 41), "LC", fontsize=11, fontname=bold_font, color=WHITE)
    page.insert_text(fitz.Point(margin + 34, 35), "LogiConnect", fontsize=11, fontname=bold_font, color=INK)
    page.insert_text(fitz.Point(margin + 34, 46), "[YOUR LOGO]", fontsize=7.5, fontname=font_name, color=MUTED)

    page.insert_text(fitz.Point(margin, 76), "BILL OF LADING", fontsize=22, fontname=bold_font, color=INK)

    # Status pills (strictly marked DRAFT — never falsely ISSUED · VERIFIED)
    page.draw_rect(fitz.Rect(margin, 86, margin + 128, 102), color=None, fill=TINT_BG)
    page.insert_text(fitz.Point(margin + 6, 97), "ORIGINAL – NOT NEGOTIABLE", fontsize=7, fontname=bold_font, color=TERRACOTTA)
    page.draw_rect(fitz.Rect(margin + 134, 86, margin + 292, 102), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(margin + 140, 97), "STATUS: DRAFT · GENERATED FOR REVIEW", fontsize=7, fontname=bold_font, color=WHITE)

    # Top-right SCAN TO VERIFY QR Box
    qr_box = fitz.Rect(right - 96, 22, right, 134)
    page.draw_rect(qr_box, color=BORDER, fill=WHITE, width=0.8)
    page.draw_rect(fitz.Rect(qr_box.x0, qr_box.y0, qr_box.x1, qr_box.y0 + 18), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(qr_box.x0 + 16, qr_box.y0 + 12), "SCAN TO VERIFY", fontsize=7.5, fontname=bold_font, color=WHITE)
    _draw_qr_matrix(page, qr_box.x0 + 14, qr_box.y0 + 24, 68, f"LC|{fields.get('shipment_id', '')}|{fields.get('bl_number', '')}")
    page.insert_textbox(
        fitz.Rect(qr_box.x0 + 4, qr_box.y1 - 16, qr_box.x1 - 4, qr_box.y1 - 2),
        fields.get("shipment_id", ""),
        fontsize=7,
        fontname=bold_font,
        color=INK,
        align=fitz.TEXT_ALIGN_CENTER,
    )

    # Divider & 4-col metadata strip
    page.draw_line(fitz.Point(margin, 146), fitz.Point(right, 146), color=TERRACOTTA, width=1.4)
    meta_cols = [
        ("B/L NO.", fields.get("bl_number", "")),
        ("SHIPMENT ID", fields.get("shipment_id", "")),
        ("BOOKING REF", fields.get("booking_ref", "")),
        ("DATE OF ISSUE", fields.get("date_of_issue", "")),
    ]
    col_w = (right - margin) / 4
    page.draw_rect(fitz.Rect(margin, 152, right, 184), color=BORDER, fill=CARD_BG, width=0.7)
    for idx, (lbl, val) in enumerate(meta_cols):
        cx = margin + idx * col_w
        if idx > 0:
            page.draw_line(fitz.Point(cx, 152), fitz.Point(cx, 184), color=BORDER, width=0.7)
        page.insert_text(fitz.Point(cx + 8, 163), lbl, fontsize=6.8, fontname=bold_font, color=TERRACOTTA)
        page.insert_text(fitz.Point(cx + 8, 176), val or "—", fontsize=8.5, fontname=bold_font, color=INK)

    # 2x3 numbered boxes
    half_w = (right - margin - 10) / 2
    left_x = margin
    right_x = margin + half_w + 10

    _draw_section_box(
        page,
        fitz.Rect(left_x, 194, left_x + half_w, 270),
        "1. SHIPPER / EXPORTER",
        [
            fields.get("shipper_company", ""),
            fields.get("shipper_address", ""),
            fields.get("shipper_city_country", ""),
            fields.get("shipper_iec_phone", ""),
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(right_x, 194, right_x + half_w, 270),
        "2. CONSIGNEE",
        [
            fields.get("consignee_name", ""),
            fields.get("consignee_city_country", ""),
            fields.get("consignee_contact", ""),
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(left_x, 280, left_x + half_w, 356),
        "3. NOTIFY PARTY",
        [
            fields.get("notify_party_name", "") or "Same as Consignee",
            fields.get("notify_party_address", ""),
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(right_x, 280, right_x + half_w, 356),
        "4. CARRIER / SHIPPING LINE",
        [
            fields.get("shipping_line_name", ""),
            f"Freight forwarder: {fields.get('forwarder_name', '—')}",
            f"Carrier ref: {fields.get('carrier_ref', '—')}",
            f"Booking confirmed: {fields.get('booking_confirmed_date', '—')}",
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(left_x, 366, left_x + half_w, 456),
        "5. ROUTING (SEA FREIGHT)",
        [
            f"Vessel / Voyage: {fields.get('vessel_voyage', '—')}",
            f"Place of receipt: {fields.get('place_of_receipt', '—')}",
            f"Port of loading: {fields.get('port_of_loading', '—')}",
            f"Port of discharge: {fields.get('port_of_discharge', '—')}",
            f"Place of delivery: {fields.get('place_of_delivery', '—')}",
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    terms_val = fields.get("freight_terms", "Prepaid").strip().lower()
    prepaid_mark = "[X] Prepaid" if "prepaid" in terms_val else "[ ] Prepaid"
    collect_mark = "[X] Collect" if "collect" in terms_val else "[ ] Collect"
    _draw_section_box(
        page,
        fitz.Rect(right_x, 366, right_x + half_w, 456),
        "6. FREIGHT & CHARGES",
        [
            f"Freight terms: {prepaid_mark}   {collect_mark}",
            f"Incoterm: {fields.get('incoterm', '—')}",
            f"Declared value: {fields.get('declared_value', '—')}",
            f"Total freight: {fields.get('total_freight', '—')}",
            f"Originals issued: {fields.get('originals_issued', 'DRAFT (0 / 3)')}",
        ],
        font_name=font_name,
        bold_font=bold_font,
    )

    # 7. ORDER INFORMATION table
    tbl_top = 466.0
    tbl_rect = fitz.Rect(margin, tbl_top, right, 606)
    page.draw_rect(tbl_rect, color=BORDER, fill=WHITE, width=0.75)
    page.draw_rect(fitz.Rect(margin, tbl_top, right, tbl_top + 18), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(margin + 8, tbl_top + 12.5), "7. ORDER INFORMATION", fontsize=8, fontname=bold_font, color=WHITE)

    cols = [
        ("Container / Marks", 140),
        ("Pkgs", 38),
        ("Description of Goods", 190),
        ("HS Code", 58),
        ("Gross Wt", 58),
        ("CBM", 55),
    ]
    hy = tbl_top + 18
    page.draw_rect(fitz.Rect(margin, hy, right, hy + 18), color=BORDER, fill=CARD_BG, width=0.6)
    cx = margin
    for title, width in cols:
        page.insert_text(fitz.Point(cx + 5, hy + 12), title, fontsize=7.5, fontname=bold_font, color=TERRACOTTA)
        cx += width

    ry = hy + 18
    for idx in range(3):
        row = line_items[idx] if idx < len(line_items) else TemplateLineItem()
        row_h = 28.0 if idx == 0 else 22.0
        if idx % 2 == 1:
            page.draw_rect(fitz.Rect(margin, ry, right, ry + row_h), color=BORDER, fill=ROW_ALT, width=0.4)
        else:
            page.draw_line(fitz.Point(margin, ry + row_h), fitz.Point(right, ry + row_h), color=BORDER, width=0.4)
        vals = [
            row.container_marks or "—",
            row.packages or "—",
            row.description or "—",
            row.hs_code or "—",
            row.gross_weight or "—",
            row.cbm or "—",
        ]
        cx = margin
        for val, (_, width) in zip(vals, cols):
            page.insert_textbox(
                fitz.Rect(cx + 5, ry + 4, cx + width - 4, ry + row_h - 2),
                val,
                fontsize=7.6,
                fontname=font_name,
                color=INK,
            )
            cx += width
        ry += row_h

    # 8. NOTES
    _draw_section_box(
        page,
        fitz.Rect(margin, 616, right, 706),
        "8. NOTES",
        [
            "1) Where the rate depends on value, shippers must state the declared value of the cargo. "
            "2) Liability for loss or damage is limited as per the carrier's terms and applicable law. "
            "3) Goods requiring special care in handling or stowage must be marked and packed safely. "
            "4) " + DRAFT_DISCLAIMER,
        ],
        font_name=font_name,
        bold_font=bold_font,
    )

    # Bottom Certification blocks
    for x_pos, heading, body in [
        (
            left_x,
            "SHIPPER'S CERTIFICATION",
            "The shipper attests that the contents are correctly classified, packaged, marked and labeled, and are in proper condition for transport under applicable regulations.",
        ),
        (
            right_x,
            "CARRIER'S CERTIFICATION",
            "The carrier confirms receipt of the packages described above in apparent good order, except as noted, upon authorized issuance.",
        ),
    ]:
        box = fitz.Rect(x_pos, 720, x_pos + half_w, 814)
        page.draw_rect(box, color=BORDER, fill=WHITE, width=0.75)
        page.draw_rect(fitz.Rect(box.x0, box.y0, box.x1, box.y0 + 18), color=TERRACOTTA, fill=TERRACOTTA)
        page.insert_text(fitz.Point(box.x0 + 8, box.y0 + 12.5), heading, fontsize=8, fontname=bold_font, color=WHITE)
        page.insert_textbox(fitz.Rect(box.x0 + 8, box.y0 + 23, box.x1 - 8, box.y0 + 62), body, fontsize=7.4, fontname=font_name, color=INK)
        page.draw_line(fitz.Point(box.x0 + 8, box.y1 - 18), fitz.Point(box.x0 + 145, box.y1 - 18), color=INK, width=0.7)
        page.draw_line(fitz.Point(box.x0 + 160, box.y1 - 18), fitz.Point(box.x1 - 10, box.y1 - 18), color=INK, width=0.7)
        page.insert_text(fitz.Point(box.x0 + 8, box.y1 - 8), "Signature", fontsize=7, fontname=bold_font, color=INK)
        page.insert_text(fitz.Point(box.x0 + 160, box.y1 - 8), "Date", fontsize=7, fontname=bold_font, color=INK)

    return doc.tobytes()


def _render_quotation_pdf(
    template_id: DocumentTemplateId,
    fields: Dict[str, str],
    line_items: List[TemplateLineItem],
    *,
    font_name: str,
    bold_font: str,
    use_rupee_symbol: bool,
) -> bytes:
    is_domestic = template_id == "domestic_freight_quotation"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    margin = 28.0
    right = 595.0 - margin

    # Top-left full terracotta brand block matching uploaded quotation templates
    page.draw_rect(fitz.Rect(0, 0, 195, 86), color=TERRACOTTA, fill=TERRACOTTA)
    page.draw_rect(fitz.Rect(24, 24, 54, 54), color=WHITE, fill=TERRACOTTA, width=1.1)
    page.insert_text(fitz.Point(31, 44), "LC", fontsize=12, fontname=bold_font, color=WHITE)
    page.insert_text(fitz.Point(62, 39), "LogiConnect", fontsize=12, fontname=bold_font, color=WHITE)
    page.insert_text(fitz.Point(62, 51), "[YOUR LOGO]", fontsize=7.5, fontname=font_name, color=WHITE)

    # Top-right quotation title + currency pill
    title_top = "DOMESTIC FREIGHT" if is_domestic else "INTERNATIONAL FREIGHT"
    curr_sym = "₹" if use_rupee_symbol else "INR "
    curr_badge = f"CURRENCY: INR ({curr_sym.strip()})" if is_domestic else "CURRENCY: USD ($)"
    page.insert_textbox(
        fitz.Rect(210, 14, right, 62),
        f"{title_top}\nQUOTATION",
        fontsize=15,
        fontname=bold_font,
        color=INK,
        align=fitz.TEXT_ALIGN_RIGHT,
    )
    badge_rect = fitz.Rect(right - 120, 62, right, 78)
    page.draw_rect(badge_rect, color=TERRACOTTA, fill=TINT_BG, width=0.6)
    page.insert_textbox(badge_rect, curr_badge, fontsize=7.5, fontname=bold_font, color=TERRACOTTA, align=fitz.TEXT_ALIGN_CENTER)
    page.draw_line(fitz.Point(0, 86), fitz.Point(595, 86), color=TERRACOTTA, width=2.0)

    # Left sidebar cards (1..4)
    lx0, lx1 = margin, 195.0
    _draw_section_box(
        page,
        fitz.Rect(lx0, 102, lx1, 224),
        "1. QUOTATION DETAILS",
        [
            f"Quote ID: {fields.get('quote_id', '—')}",
            f"Shipment ID: {fields.get('shipment_id', '—')}",
            f"Date: {fields.get('quote_date', '—')}",
            f"Valid until: {fields.get('valid_until', '—')}",
            f"Prepared by: {fields.get('prepared_by', '—')}",
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(lx0, 236, lx1, 366),
        "2. EXPORTER DETAILS",
        [
            fields.get("exporter_company", "—"),
            f"Attn: {fields.get('exporter_contact', '—')}",
            fields.get("exporter_email", ""),
            fields.get("exporter_phone", ""),
            f"IEC / GSTIN: {fields.get('exporter_iec_gstin', '—')}",
        ],
        font_name=font_name,
        bold_font=bold_font,
    )
    sec3_lines = (
        [
            f"Pickup: {fields.get('pickup', '—')}",
            f"Delivery: {fields.get('delivery', '—')}",
            f"Mode: {fields.get('mode', 'Road freight')}",
            f"Cargo: {fields.get('cargo', '—')}",
            f"Gross weight: {fields.get('gross_weight', '—')}",
        ]
        if is_domestic
        else [
            f"Origin: {fields.get('origin', '—')}",
            f"Destination: {fields.get('destination', '—')}",
            f"Mode: {fields.get('mode', '—')}",
            f"Incoterm: {fields.get('incoterm', '—')}",
            f"Gross weight: {fields.get('gross_weight', '—')}",
        ]
    )
    _draw_section_box(
        page,
        fitz.Rect(lx0, 378, lx1, 506),
        "3. SHIPMENT DETAILS",
        sec3_lines,
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_section_box(
        page,
        fitz.Rect(lx0, 518, lx1, 668),
        "4. NOTES & TERMS",
        [fields.get("notes_terms", "")],
        font_name=font_name,
        bold_font=bold_font,
    )

    # Right main column (5. Scope, 6. Itemized Estimate, 7. Total Estimate)
    rx0, rx1 = 210.0, right
    _draw_section_box(
        page,
        fitz.Rect(rx0, 102, rx1, 186),
        "5. SCOPE OF WORK",
        [fields.get("scope_of_work", "")],
        font_name=font_name,
        bold_font=bold_font,
    )

    tbl_top = 198.0
    tbl_h = 266.0
    page.draw_rect(fitz.Rect(rx0, tbl_top, rx1, tbl_top + tbl_h), color=BORDER, fill=WHITE, width=0.75)
    page.draw_rect(fitz.Rect(rx0, tbl_top, rx1, tbl_top + 18), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(rx0 + 8, tbl_top + 12.5), "6. ITEMIZED ESTIMATE", fontsize=8, fontname=bold_font, color=WHITE)

    qcols = [
        ("Description", 128),
        ("Dims (cm)", 58),
        ("Weight", 48),
        ("Rate/Kg", 54),
        ("Amount", 69),
    ]
    hy = tbl_top + 18
    page.draw_rect(fitz.Rect(rx0, hy, rx1, hy + 18), color=BORDER, fill=CARD_BG, width=0.6)
    cx = rx0
    for title, width in qcols:
        page.insert_text(fitz.Point(cx + 5, hy + 12), title, fontsize=7.5, fontname=bold_font, color=TERRACOTTA)
        cx += width

    ry = hy + 18
    subtotal = 0.0
    for idx, item in enumerate(line_items[:7]):
        amt = _parse_amount(item.amount)
        subtotal += amt
        if idx % 2 == 1:
            page.draw_rect(fitz.Rect(rx0, ry, rx1, ry + 22), color=BORDER, fill=ROW_ALT, width=0.4)
        else:
            page.draw_line(fitz.Point(rx0, ry + 22), fitz.Point(rx1, ry + 22), color=BORDER, width=0.4)
        row_vals = [
            item.description or "—",
            item.dims_cm or "—",
            item.weight or "—",
            item.rate_per_kg or "—",
            item.amount or "—",
        ]
        cx = rx0
        for val, (_, width) in zip(row_vals, qcols):
            page.insert_textbox(
                fitz.Rect(cx + 5, ry + 5, cx + width - 4, ry + 20),
                val,
                fontsize=7.6,
                fontname=font_name,
                color=INK,
            )
            cx += width
        ry += 22

    total_val = subtotal
    if is_domestic:
        gst_val = round(subtotal * 0.18, 2)
        total_val = round(subtotal + gst_val, 2)
        page.insert_text(fitz.Point(rx0 + 8, tbl_top + tbl_h - 26), "Subtotal", fontsize=8, fontname=font_name, color=MUTED)
        page.insert_text(fitz.Point(rx1 - 74, tbl_top + tbl_h - 26), f"{curr_sym}{subtotal:,.2f}", fontsize=8, fontname=font_name, color=INK)
        page.insert_text(fitz.Point(rx0 + 8, tbl_top + tbl_h - 11), "GST (18%)", fontsize=8, fontname=font_name, color=MUTED)
        page.insert_text(fitz.Point(rx1 - 74, tbl_top + tbl_h - 11), f"{curr_sym}{gst_val:,.2f}", fontsize=8, fontname=font_name, color=INK)

    # 7. TOTAL ESTIMATE terracotta banner
    banner_top = tbl_top + tbl_h + 12
    page.draw_rect(fitz.Rect(rx0, banner_top, rx1, banner_top + 42), color=TERRACOTTA, fill=TERRACOTTA)
    tot_label = f"7. TOTAL ESTIMATE ({curr_sym.strip()} INR)" if is_domestic else "7. TOTAL ESTIMATE ($ USD)"
    tot_disp = f"{curr_sym}{total_val:,.2f}" if is_domestic else f"${total_val:,.2f}"
    page.insert_text(fitz.Point(rx0 + 12, banner_top + 25), tot_label, fontsize=9.5, fontname=bold_font, color=WHITE)
    page.insert_textbox(
        fitz.Rect(rx0 + 150, banner_top + 8, rx1 - 12, banner_top + 40),
        tot_disp,
        fontsize=14,
        fontname=bold_font,
        color=WHITE,
        align=fitz.TEXT_ALIGN_RIGHT,
    )

    page.insert_textbox(
        fitz.Rect(rx0, banner_top + 52, rx1, banner_top + 92),
        f"Thank you for choosing LogiConnect. {fields.get('prepared_by', 'Your assigned partner')} will manage this shipment with full milestone and document tracking on the platform.\n{DRAFT_DISCLAIMER}",
        fontsize=7.6,
        fontname=font_name,
        color=MUTED,
    )

    # 8. FORMAL SIGN-OFF bar
    sign_top = 736.0
    page.draw_rect(fitz.Rect(margin, sign_top, right, sign_top + 18), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(margin + 8, sign_top + 12.5), "8. FORMAL SIGN-OFF", fontsize=8, fontname=bold_font, color=WHITE)
    sig_cols = [("CLIENT ACCEPTANCE", margin, 170), ("AUTHORIZED SIGNATURE", margin + 190, 170), ("DATE", margin + 380, 140)]
    for lbl, sx, sw in sig_cols:
        page.draw_line(fitz.Point(sx, 792), fitz.Point(sx + sw, 792), color=INK, width=0.7)
        page.insert_text(fitz.Point(sx, 804), lbl, fontsize=7, fontname=bold_font, color=INK)

    return doc.tobytes()


def _compute_invoice_row_total(item: TemplateLineItem) -> float:
    """Calculate Qty * Unit Price when both are provided, else fall back to explicit total_value."""
    qty_val = _parse_amount(item.qty)
    price_val = _parse_amount(item.unit_price)
    if qty_val > 0 and price_val > 0:
        return round(qty_val * price_val, 2)
    return round(_parse_amount(item.total_value), 2)


def _amount_in_words(amount: float, currency_code: str) -> str:
    """Convert non-negative monetary amount into deterministic English words (no fabrication)."""
    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def _chunk(n: int) -> str:
        parts: List[str] = []
        if n >= 100:
            parts.append(f"{ones[n // 100]} Hundred")
            n %= 100
        if n >= 20:
            parts.append(tens[n // 10] + (f" {ones[n % 10]}" if n % 10 else ""))
        elif n > 0:
            parts.append(ones[n])
        return " ".join(parts)

    whole = int(amount)
    cents = int(round((amount - whole) * 100))
    if whole == 0:
        words = "Zero"
    else:
        scales = [(1_000_000_000, "Billion"), (1_000_000, "Million"), (1_000, "Thousand"), (1, "")]
        segs: List[str] = []
        rem = whole
        for div, label in scales:
            if rem >= div:
                q = rem // div
                rem %= div
                segs.append(f"{_chunk(q)} {label}".strip())
        words = " ".join(segs)
    curr_name = "Indian Rupees" if currency_code.upper().startswith("INR") else "US Dollars"
    sub_unit = "Paise" if currency_code.upper().startswith("INR") else "Cents"
    if cents > 0:
        return f"{curr_name} {words} and {_chunk(cents)} {sub_unit} Only"
    return f"{curr_name} {words} Only"


def _draw_cell(
    page: fitz.Page,
    rect: fitz.Rect,
    label: str,
    value: str,
    *,
    font_name: str,
    bold_font: str,
    val_size: float = 8.0,
) -> None:
    page.draw_rect(rect, color=BORDER, fill=WHITE, width=0.65)
    page.insert_text(
        fitz.Point(rect.x0 + 6, rect.y0 + 10.5),
        label,
        fontsize=6.4,
        fontname=bold_font,
        color=TERRACOTTA,
    )
    if value:
        page.insert_textbox(
            fitz.Rect(rect.x0 + 6, rect.y0 + 14, rect.x1 - 6, rect.y1 - 3),
            value,
            fontsize=val_size,
            fontname=font_name,
            color=INK,
            lineheight=1.25,
        )


def _draw_invoice_table_header(
    page: fitz.Page,
    x0: float,
    y: float,
    cols: List[Tuple[str, float]],
    *,
    bold_font: str,
) -> float:
    total_w = sum(w for _, w in cols)
    page.draw_rect(fitz.Rect(x0, y, x0 + total_w, y + 18), color=TERRACOTTA, fill=TERRACOTTA)
    cx = x0
    for title, width in cols:
        align = fitz.TEXT_ALIGN_RIGHT if title in {"Qty", "Net Wt (kg)", "Unit Price", "Total Value"} else fitz.TEXT_ALIGN_LEFT
        page.insert_textbox(
            fitz.Rect(cx + 4, y + 4.5, cx + width - 4, y + 16),
            title,
            fontsize=7.2,
            fontname=bold_font,
            color=WHITE,
            align=align,
        )
        cx += width
    return y + 18


def _render_commercial_invoice_pdf(
    fields: Dict[str, str],
    line_items: List[TemplateLineItem],
    *,
    font_name: str,
    bold_font: str,
) -> bytes:
    """Render LogiConnect_Commercial_Invoice.pdf faithfully with multi-page overflow support."""
    doc = fitz.open()
    margin = 28.0
    right = 595.0 - margin
    width = right - margin  # 539.0

    currency_code = (fields.get("currency") or "USD").strip().upper()
    curr_prefix = "INR " if currency_code.startswith("INR") else "$"

    # Page 1 Header Banner
    page = doc.new_page(width=595, height=842)
    page.draw_rect(fitz.Rect(margin, 20, right, 66), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_text(fitz.Point(margin + 12, 50), "COMMERCIAL INVOICE", fontsize=19, fontname=bold_font, color=WHITE)
    page.insert_textbox(
        fitz.Rect(right - 210, 28, right - 12, 46),
        "LogiConnect",
        fontsize=11.5,
        fontname=bold_font,
        color=WHITE,
        align=fitz.TEXT_ALIGN_RIGHT,
    )
    page.insert_textbox(
        fitz.Rect(right - 230, 44, right - 12, 60),
        "Digital logistics for MSME exporters",
        fontsize=7.8,
        fontname=font_name,
        color=WHITE,
        align=fitz.TEXT_ALIGN_RIGHT,
    )

    # Upper Grid: Left Exporter + IEC/GSTIN; Right 2x3 references
    y0 = 66.0
    left_w = 212.0
    right_col_w = (width - left_w) / 2
    rx_mid = margin + left_w + right_col_w

    _draw_cell(
        page,
        fitz.Rect(margin, y0, margin + left_w, y0 + 86),
        "EXPORTER / SHIPPER",
        fields.get("exporter_shipper", ""),
        font_name=font_name,
        bold_font=bold_font,
    )
    _draw_cell(
        page,
        fitz.Rect(margin, y0 + 86, margin + left_w, y0 + 114),
        "IEC / GSTIN / PAN / AD CODE",
        fields.get("exporter_iec_gstin", ""),
        font_name=font_name,
        bold_font=bold_font,
    )

    ref_rows = [
        ("INVOICE NO.", fields.get("invoice_no", ""), "INVOICE DATE", fields.get("invoice_date", "")),
        ("BUYER'S ORDER / PO NO.", fields.get("buyer_po_no", ""), "LETTER OF CREDIT NO.", fields.get("lc_no", "")),
        ("LOGICONNECT SHIPMENT ID", fields.get("shipment_id", ""), "SHIPPING BILL NO. & DATE", fields.get("shipping_bill_no_date", "")),
    ]
    for r_idx, (l1, v1, l2, v2) in enumerate(ref_rows):
        ry0 = y0 + r_idx * 38
        ry1 = ry0 + 38
        _draw_cell(page, fitz.Rect(margin + left_w, ry0, rx_mid, ry1), l1, v1, font_name=font_name, bold_font=bold_font)
        _draw_cell(page, fitz.Rect(rx_mid, ry0, right, ry1), l2, v2, font_name=font_name, bold_font=bold_font)

    # Row 4: 3 cols (Incoterms, Payment Terms, Currency)
    y_r4 = y0 + 114
    c3_w = width / 3
    for idx, (lbl, val) in enumerate([
        ("INCOTERMS / TERMS OF SALE", fields.get("incoterms", "")),
        ("PAYMENT TERMS", fields.get("payment_terms", "")),
        ("CURRENCY (INR / USD)", currency_code),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c3_w, y_r4, margin + (idx + 1) * c3_w, y_r4 + 34), lbl, val, font_name=font_name, bold_font=bold_font)

    # Row 5: 3 cols (Consignee, Buyer, Notify Party)
    y_r5 = y_r4 + 34
    for idx, (lbl, val) in enumerate([
        ("CONSIGNEE (SHIP TO)", fields.get("consignee", "")),
        ("BUYER / IMPORTER (IF DIFFERENT)", fields.get("buyer_importer", "")),
        ("NOTIFY PARTY", fields.get("notify_party", "")),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c3_w, y_r5, margin + (idx + 1) * c3_w, y_r5 + 48), lbl, val, font_name=font_name, bold_font=bold_font)

    # Row 6: 4 cols (Country Origin, Final Dest, Port Loading, Port Discharge)
    y_r6 = y_r5 + 48
    c4_w = width / 4
    for idx, (lbl, val) in enumerate([
        ("COUNTRY OF ORIGIN", fields.get("country_of_origin", "")),
        ("COUNTRY OF FINAL DESTINATION", fields.get("country_of_destination", "")),
        ("PORT OF LOADING", fields.get("port_of_loading", "")),
        ("PORT OF DISCHARGE", fields.get("port_of_discharge", "")),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c4_w, y_r6, margin + (idx + 1) * c4_w, y_r6 + 34), lbl, val, font_name=font_name, bold_font=bold_font)

    # Row 7: 4 cols (Mode, Vessel/Flight/Vehicle, AWB/BL/Container, Date of Shipment)
    y_r7 = y_r6 + 34
    for idx, (lbl, val) in enumerate([
        ("MODE OF TRANSPORT", fields.get("mode_of_transport", "")),
        ("VESSEL / FLIGHT / VEHICLE", fields.get("vessel_flight_vehicle", "")),
        ("AWB / BL / CONTAINER NO.", fields.get("awb_bl_container", "")),
        ("DATE OF SHIPMENT", fields.get("date_of_shipment", "")),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c4_w, y_r7, margin + (idx + 1) * c4_w, y_r7 + 34), lbl, val, font_name=font_name, bold_font=bold_font)

    # Row 8: 2 cols (Freight Forwarder, Customs Broker)
    y_r8 = y_r7 + 34
    c2_w = width / 2
    _draw_cell(page, fitz.Rect(margin, y_r8, margin + c2_w, y_r8 + 32), "FREIGHT FORWARDER", fields.get("freight_forwarder", ""), font_name=font_name, bold_font=bold_font)
    _draw_cell(page, fitz.Rect(margin + c2_w, y_r8, right, y_r8 + 32), "CUSTOMS BROKER (CHA)", fields.get("customs_broker", ""), font_name=font_name, bold_font=bold_font)

    # Row 9: 3 cols (Total Pkgs, Net Wt, Gross Wt)
    y_r9 = y_r8 + 32
    for idx, (lbl, val) in enumerate([
        ("TOTAL NO. OF PACKAGES", fields.get("total_packages", "")),
        ("TOTAL NET WEIGHT (KG)", fields.get("total_net_weight", "")),
        ("TOTAL GROSS WEIGHT (KG)", fields.get("total_gross_weight", "")),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c3_w, y_r9, margin + (idx + 1) * c3_w, y_r9 + 32), lbl, val, font_name=font_name, bold_font=bold_font)

    # Product Table (8 columns summing to 539)
    inv_cols: List[Tuple[str, float]] = [
        ("#", 24),
        ("Product Description", 165),
        ("HS Code", 58),
        ("Qty", 42),
        ("Unit", 42),
        ("Net Wt (kg)", 64),
        ("Unit Price", 68),
        ("Total Value", 76),
    ]

    subtotal = 0.0
    computed_rows: List[Tuple[int, TemplateLineItem, float]] = []
    for idx, item in enumerate(line_items, start=1):
        row_tot = _compute_invoice_row_total(item)
        subtotal += row_tot
        computed_rows.append((idx, item, row_tot))
    subtotal = round(subtotal, 2)

    # Pad to minimum 7 visible rows on Page 1 when <= 7 products (matches uploaded template)
    display_rows: List[Tuple[str, Optional[TemplateLineItem], Optional[float]]] = [
        (str(idx), item, tot) for idx, item, tot in computed_rows
    ]
    while len(display_rows) < 7:
        display_rows.append((str(len(display_rows) + 1), None, None))

    row_h = 20.0
    tbl_y = y_r9 + 42
    ry = _draw_invoice_table_header(page, margin, tbl_y, inv_cols, bold_font=bold_font)

    def _draw_product_row(
        target_page: fitz.Page,
        row_y: float,
        row_num: str,
        item: Optional[TemplateLineItem],
        row_tot: Optional[float],
        alt: bool,
    ) -> float:
        fill_c = ROW_ALT if alt else WHITE
        target_page.draw_rect(fitz.Rect(margin, row_y, right, row_y + row_h), color=BORDER, fill=fill_c, width=0.55)
        cx = margin
        if item is None:
            vals = [row_num, "", "", "", "", "", "", ""]
        else:
            price_num = _parse_amount(item.unit_price)
            unit_p_str = f"{curr_prefix}{price_num:,.2f}" if price_num > 0 else item.unit_price
            tot_str = f"{curr_prefix}{row_tot:,.2f}" if (row_tot and row_tot > 0) else item.total_value
            vals = [
                row_num,
                item.description or "",
                item.hs_code or "",
                item.qty or "",
                item.unit or "",
                item.net_weight or "",
                unit_p_str or "",
                tot_str or "",
            ]
        for col_i, (val, (title, col_w)) in enumerate(zip(vals, inv_cols)):
            if col_i > 0:
                target_page.draw_line(fitz.Point(cx, row_y), fitz.Point(cx, row_y + row_h), color=BORDER, width=0.5)
            align = fitz.TEXT_ALIGN_RIGHT if title in {"Qty", "Net Wt (kg)", "Unit Price", "Total Value"} else (fitz.TEXT_ALIGN_CENTER if title == "#" else fitz.TEXT_ALIGN_LEFT)
            target_page.insert_textbox(
                fitz.Rect(cx + 4, row_y + 5, cx + col_w - 4, row_y + row_h - 2),
                val,
                fontsize=7.5,
                fontname=font_name,
                color=INK,
                align=align,
            )
            cx += col_w
        return row_y + row_h

    # Render first 7 rows on Page 1
    for r_i, (r_num, r_item, r_tot) in enumerate(display_rows[:7]):
        ry = _draw_product_row(page, ry, r_num, r_item, r_tot, r_i % 2 == 1)

    # Render overflow rows (> 7 products) across continuation pages without losing any data
    overflow_rows = display_rows[7:]
    if overflow_rows:
        page.insert_textbox(
            fitz.Rect(margin, 814, right, 830),
            f"Generated via LogiConnect | Continued on next page ({len(line_items)} total product lines)",
            fontsize=7.0,
            fontname=font_name,
            color=MUTED,
            align=fitz.TEXT_ALIGN_CENTER,
        )
        idx_ptr = 0
        while idx_ptr < len(overflow_rows):
            page = doc.new_page(width=595, height=842)
            page.draw_rect(fitz.Rect(margin, 20, right, 54), color=TERRACOTTA, fill=TERRACOTTA)
            page.insert_text(fitz.Point(margin + 12, 42), "COMMERCIAL INVOICE (CONTINUATION)", fontsize=14, fontname=bold_font, color=WHITE)
            page.insert_textbox(
                fitz.Rect(right - 220, 26, right - 12, 48),
                f"Invoice: {fields.get('invoice_no', '')} · Shipment: {fields.get('shipment_id', '')}",
                fontsize=8.0,
                fontname=bold_font,
                color=WHITE,
                align=fitz.TEXT_ALIGN_RIGHT,
            )
            ry = _draw_invoice_table_header(page, margin, 64.0, inv_cols, bold_font=bold_font)
            # Leave 215pt at bottom for summary/declaration/sign-off on final page
            max_y = 605.0 if (len(overflow_rows) - idx_ptr) <= 26 else 795.0
            while idx_ptr < len(overflow_rows) and ry + row_h <= max_y:
                r_num, r_item, r_tot = overflow_rows[idx_ptr]
                ry = _draw_product_row(page, ry, r_num, r_item, r_tot, idx_ptr % 2 == 1)
                idx_ptr += 1

    # Totals + Amount in Words + Declaration + Sign-Off on current (final) page
    if ry + 205 > 815:
        page = doc.new_page(width=595, height=842)
        ry = 32.0

    freight_val = _parse_amount(fields.get("freight_amount", ""))
    insurance_val = _parse_amount(fields.get("insurance_amount", ""))
    total_invoice = round(subtotal + freight_val + insurance_val, 2)
    words_val = (fields.get("amount_in_words") or "").strip() or (
        _amount_in_words(total_invoice, currency_code) if total_invoice > 0 else ""
    )

    sum_y = ry
    left_sum_w = 340.0
    right_sum_x = margin + left_sum_w
    right_lbl_w = 110.0

    _draw_cell(
        page,
        fitz.Rect(margin, sum_y, right_sum_x, sum_y + 38),
        "AMOUNT IN WORDS",
        words_val,
        font_name=font_name,
        bold_font=bold_font,
        val_size=7.6,
    )
    _draw_cell(
        page,
        fitz.Rect(margin, sum_y + 38, right_sum_x, sum_y + 76),
        "GST / EXPORT STATUS (E.G. UNDER LUT, WITHOUT PAYMENT OF IGST)",
        fields.get("gst_export_status", ""),
        font_name=font_name,
        bold_font=bold_font,
        val_size=7.6,
    )

    summary_rows = [
        ("Sub-total", f"{curr_prefix}{subtotal:,.2f}", False),
        ("Freight", f"{curr_prefix}{freight_val:,.2f}" if freight_val > 0 else "—", False),
        ("Insurance", f"{curr_prefix}{insurance_val:,.2f}" if insurance_val > 0 else "—", False),
        (f"Total Invoice Value ({currency_code})", f"{curr_prefix}{total_invoice:,.2f}", True),
    ]
    for s_idx, (s_lbl, s_val, is_tot) in enumerate(summary_rows):
        sy0 = sum_y + s_idx * 19
        sy1 = sy0 + 19
        fill_c = CARD_BG if is_tot else WHITE
        f_use = bold_font if is_tot else font_name
        page.draw_rect(fitz.Rect(right_sum_x, sy0, right, sy1), color=BORDER, fill=fill_c, width=0.65)
        page.draw_line(fitz.Point(right_sum_x + right_lbl_w, sy0), fitz.Point(right_sum_x + right_lbl_w, sy1), color=BORDER, width=0.5)
        page.insert_text(fitz.Point(right_sum_x + 6, sy0 + 12.5), s_lbl, fontsize=7.3, fontname=f_use, color=INK)
        page.insert_textbox(
            fitz.Rect(right_sum_x + right_lbl_w + 4, sy0 + 4, right - 6, sy1 - 2),
            s_val,
            fontsize=7.6,
            fontname=f_use,
            color=INK,
            align=fitz.TEXT_ALIGN_RIGHT,
        )

    # Declaration Callout
    decl_y = sum_y + 84
    page.draw_rect(fitz.Rect(margin, decl_y, right, decl_y + 34), color=BORDER, fill=CARD_BG, width=0.5)
    page.draw_rect(fitz.Rect(margin, decl_y, margin + 4, decl_y + 34), color=TERRACOTTA, fill=TERRACOTTA)
    page.insert_textbox(
        fitz.Rect(margin + 10, decl_y + 6, right - 8, decl_y + 30),
        "We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct. "
        "Goods are of the country of origin stated above. Diversion contrary to the laws of the destination or origin country is prohibited.",
        fontsize=7.3,
        fontname=font_name,
        color=INK,
        lineheight=1.3,
    )

    # Bottom 3-column Sign-off
    sig_y = decl_y + 42
    for idx, (lbl, val) in enumerate([
        ("NAME & DESIGNATION", fields.get("signatory_name_designation", "")),
        ("SIGNATURE & STAMP", ""),
        ("DATE & PLACE", fields.get("signatory_date_place", "")),
    ]):
        _draw_cell(page, fitz.Rect(margin + idx * c3_w, sig_y, margin + (idx + 1) * c3_w, sig_y + 46), lbl, val, font_name=font_name, bold_font=bold_font)

    # Footer
    page.insert_textbox(
        fitz.Rect(margin, sig_y + 52, right, sig_y + 66),
        "Generated via LogiConnect  |  Attach with Packing List and Examination Report as required",
        fontsize=7.0,
        fontname=font_name,
        color=MUTED,
        align=fitz.TEXT_ALIGN_CENTER,
    )

    return doc.tobytes()


def render_template_pdf(
    template_id: DocumentTemplateId,
    fields: Dict[str, str],
    line_items: List[TemplateLineItem],
) -> bytes:
    """Render the template into a crisp vector PDF preserving original template layout."""
    reg_path, bold_path = _select_unicode_font()
    if reg_path and bold_path:
        # Register fonts via standard helv fallback if custom font insertion is not bound to page;
        # fitz.Page supports fontfile on insert_text/textbox only per-call if registered, so we use
        # Page.insert_font when TTFs exist.
        pass

    # Use standard Helvetica on PDF for universal viewer compatibility; check rupee support safely
    font_name = "helv"
    bold_font = "hebo"
    if template_id == "bill_of_lading":
        return _render_bill_of_lading_pdf(fields, line_items, font_name=font_name, bold_font=bold_font)
    if template_id == "commercial_invoice":
        return _render_commercial_invoice_pdf(fields, line_items, font_name=font_name, bold_font=bold_font)
    return _render_quotation_pdf(
        template_id,
        fields,
        line_items,
        font_name=font_name,
        bold_font=bold_font,
        use_rupee_symbol=False,
    )
