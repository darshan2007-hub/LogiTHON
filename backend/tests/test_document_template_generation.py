"""Regression tests for Official Document Template Auto-Population, Preview & PDF Generation."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pymupdf as fitz
from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader
from app.data_loader import LogisticsDataLoader


def _build_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("USER_AUTH_SECRET", "doc-template-test-secret-0123456789")
    monkeypatch.setenv("APP_ENV", "development")
    loader = LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
    app = create_app()
    app.dependency_overrides[get_data_loader] = lambda: loader
    return TestClient(app)


def _register(client: TestClient, payload: dict) -> tuple[Dict[str, str], dict]:
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['token']}"}, data


def test_role_based_template_visibility_and_end_to_end_generation(
    tmp_path: Path, monkeypatch
) -> None:
    client = _build_client(tmp_path, monkeypatch)

    exp_hdr, _ = _register(
        client,
        {
            "name": "Meera Exporter",
            "email": "exp@templates.in",
            "password": "Password123",
            "company": "Coromandel Precision Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
        },
    )
    ff_hdr, ff = _register(
        client,
        {
            "name": "Arjun Forwarder",
            "email": "ff@templates.in",
            "password": "Password123",
            "company": "BlueWave Global Forwarders",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["SEA_FREIGHT", "AIR_FREIGHT"],
        },
    )
    tr_hdr, _ = _register(
        client,
        {
            "name": "Ramesh Transporter",
            "email": "tr@templates.in",
            "password": "Password123",
            "company": "Southern Roadways",
            "role": "transporter",
            "location": "Chennai",
            "country": "India",
        },
    )
    sl_hdr, _ = _register(
        client,
        {
            "name": "Karthik Liner",
            "email": "sl@templates.in",
            "password": "Password123",
            "company": "Oceanic Container Line",
            "role": "shipping_line",
            "location": "Chennai",
            "country": "India",
        },
    )
    cb_hdr, _ = _register(
        client,
        {
            "name": "Priya Customs",
            "email": "cb@templates.in",
            "password": "Password123",
            "company": "Harbor Customs House",
            "role": "customs_broker",
            "location": "Chennai",
            "country": "India",
        },
    )

    # 1. Verify role-based template listing
    exp_tpls = [t["template_id"] for t in client.get("/api/v1/ecosystem/document-templates", headers=exp_hdr).json()]
    ff_tpls = [t["template_id"] for t in client.get("/api/v1/ecosystem/document-templates", headers=ff_hdr).json()]
    tr_tpls = [t["template_id"] for t in client.get("/api/v1/ecosystem/document-templates", headers=tr_hdr).json()]
    sl_tpls = [t["template_id"] for t in client.get("/api/v1/ecosystem/document-templates", headers=sl_hdr).json()]
    cb_tpls = [t["template_id"] for t in client.get("/api/v1/ecosystem/document-templates", headers=cb_hdr).json()]

    assert set(exp_tpls) == {"international_freight_quotation", "commercial_invoice"}
    assert set(ff_tpls) == {"bill_of_lading", "international_freight_quotation", "domestic_freight_quotation", "commercial_invoice"}
    assert tr_tpls == ["domestic_freight_quotation"]
    assert sl_tpls == ["bill_of_lading"]
    assert cb_tpls == []

    # 2. Create Sea Freight shipment & assign Forwarder
    shp_resp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_hdr,
        json={
            "shipment_id": "LC-2026-000123",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Electronic Components Export",
            "origin": "Chennai, Tamil Nadu",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Hamburg, Germany",
            "destination_port": "Port of Hamburg (DEHAM)",
            "cargo_name": "Anti-Static Electronic Components",
            "cargo_type": "Electronics & Energy Systems",
            "hs_code": "8542.31",
            "packages_count": 14,
            "gross_weight_kg": 489,
            "dimensions_cm": "2.84 CBM",
            "container_type": "20ft Dry Container",
            "consignee_details": "Hanseatic Electronics GmbH",
        },
    )
    assert shp_resp.status_code == 201, shp_resp.text

    assign_resp = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/assign",
        headers=exp_hdr,
        json={"category": "freight_forwarder", "provider_id": ff["provider"]["provider_id"]},
    )
    assert assign_resp.status_code == 200, assign_resp.text

    # 3. Customs broker cannot access quotation template prefill (403)
    assert (
        client.get(
            "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/prefill",
            headers=cb_hdr,
        ).status_code
        == 403
    )

    # 4. Forwarder prefills International Freight Quotation: checks auto-fill + missing mandatory warning
    prefill = client.get(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/prefill",
        headers=ff_hdr,
    )
    assert prefill.status_code == 200, prefill.text
    pdata = prefill.json()
    field_map = {f["key"]: f["value"] for f in pdata["fields"]}
    assert field_map["shipment_id"] == "LC-2026-000123"
    assert field_map["exporter_company"] == "Coromandel Precision Exports"
    assert field_map["prepared_by"] == "BlueWave Global Forwarders"
    # Never fabricated when missing
    assert "Valid Until" in pdata["missing_mandatory_fields"]
    assert "Incoterm" in pdata["missing_mandatory_fields"]

    # Attempting to generate while mandatory fields are missing is blocked (400)
    bad_gen = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/generate",
        headers=ff_hdr,
        json={"fields": field_map, "line_items": pdata["line_items"]},
    )
    assert bad_gen.status_code == 400

    # Complete missing fields, preview live PDF, then generate v1 & v2
    field_map["valid_until"] = "2027-01-31"
    field_map["incoterm"] = "CIF Hamburg"
    items = [
        {"description": "Anti-Static Crate (x4)", "dims_cm": "60x60x50", "weight": "180 kg", "rate_per_kg": "$6.85", "amount": "$1,233.00"},
        {"description": "Fragile Handling Fee", "dims_cm": "-", "weight": "-", "rate_per_kg": "Flat", "amount": "$850.00"},
    ]

    prev_resp = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/preview-pdf",
        headers=ff_hdr,
        json={"fields": field_map, "line_items": items},
    )
    assert prev_resp.status_code == 200
    assert prev_resp.headers["content-type"].startswith("application/pdf")
    assert prev_resp.content.startswith(b"%PDF")
    with fitz.open(stream=prev_resp.content, filetype="pdf") as pdf:
        text = pdf[0].get_text()
        assert "INTERNATIONAL FREIGHT" in text
        assert "Coromandel Precision Exports" in text
        assert "$2,083.00" in text

    gen_v1 = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/generate",
        headers=ff_hdr,
        json={"fields": field_map, "line_items": items},
    )
    assert gen_v1.status_code == 201, gen_v1.text
    doc_v1 = gen_v1.json()
    assert doc_v1["version"] == 1
    assert doc_v1["storage_key"]
    assert doc_v1["checksum_sha256"]

    # Download saved PDF as exporter
    dl_resp = client.get(
        f"/api/v1/ecosystem/documents/{doc_v1['document_id']}/download",
        headers=exp_hdr,
    )
    assert dl_resp.status_code == 200
    assert dl_resp.content.startswith(b"%PDF")

    # Generate v2 -> increments version & supersedes v1
    field_map["incoterm"] = "FOB Chennai"
    gen_v2 = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/international_freight_quotation/generate",
        headers=ff_hdr,
        json={"fields": field_map, "line_items": items},
    )
    assert gen_v2.status_code == 201
    doc_v2 = gen_v2.json()
    assert doc_v2["version"] == 2
    assert doc_v2["previous_document_id"] == doc_v1["document_id"]

    # 5. Verify Domestic Quotation (18% GST) & Bill of Lading (DRAFT notice) preview rendering
    dom_prev = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/domestic_freight_quotation/preview-pdf",
        headers=ff_hdr,
        json={
            "fields": {
                "quote_id": "LC-DOM-2026-001",
                "shipment_id": "LC-2026-000123",
                "quote_date": "12 Dec 2026",
                "valid_until": "12 Jan 2027",
                "prepared_by": "Southern Roadways",
                "exporter_company": "Coromandel Precision Exports",
                "pickup": "Ambattur, Chennai",
                "delivery": "Chennai Port (INMAA)",
                "mode": "Road freight",
                "cargo": "Electronic components",
                "gross_weight": "489 kg",
                "scope_of_work": "Inland port haulage",
            },
            "line_items": [
                {"description": "Road Haulage", "dims_cm": "-", "weight": "489 kg", "rate_per_kg": "-", "amount": "10000"},
            ],
        },
    )
    assert dom_prev.status_code == 200
    with fitz.open(stream=dom_prev.content, filetype="pdf") as pdf:
        text = pdf[0].get_text()
        assert "DOMESTIC FREIGHT" in text
        assert "GST (18%)" in text
        assert "11,800.00" in text

    bl_prev = client.post(
        "/api/v1/ecosystem/shipments/LC-2026-000123/document-templates/bill_of_lading/preview-pdf",
        headers=ff_hdr,
        json={
            "fields": {
                "bl_number": "LC-BL-2026-001-DRAFT",
                "shipment_id": "LC-2026-000123",
                "booking_ref": "BK-9981",
                "date_of_issue": "12 Dec 2026",
                "shipper_company": "Coromandel Precision Exports",
                "consignee_name": "Hanseatic Electronics GmbH",
                "shipping_line_name": "Oceanic Container Line",
                "vessel_voyage": "MV NORDIC / V042",
                "port_of_loading": "Chennai Port (INMAA)",
                "port_of_discharge": "Port of Hamburg (DEHAM)",
                "incoterm": "CIF Hamburg",
            },
            "line_items": [
                {
                    "container_marks": "MSKU 482913-7",
                    "packages": "14",
                    "description": "Anti-Static Electronic Components",
                    "hs_code": "8542.31",
                    "gross_weight": "489 kg",
                    "cbm": "2.84",
                }
            ],
        },
    )
    assert bl_prev.status_code == 200
    with fitz.open(stream=bl_prev.content, filetype="pdf") as pdf:
        text = pdf[0].get_text()
        assert "BILL OF LADING" in text
        assert "DRAFT" in text
        assert "NOT AN OFFICIALLY ISSUED" in text.upper()


def test_commercial_invoice_generation_multipage_and_calculations(
    tmp_path: Path, monkeypatch
) -> None:
    client = _build_client(tmp_path, monkeypatch)

    exp_hdr, _ = _register(
        client,
        {
            "name": "Lakshmi Narayanan",
            "email": "lakshmi@coromandel.in",
            "password": "Password123",
            "company": "Coromandel Precision Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
            "phone": "+91-44-2250-1100",
        },
    )
    ff_hdr, ff = _register(
        client,
        {
            "name": "Vikram Forwarder",
            "email": "vikram@bluewave.in",
            "password": "Password123",
            "company": "BlueWave Marine Forwarders",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
            "supported_modes": ["SEA_FREIGHT"],
        },
    )
    tr_hdr, _ = _register(
        client,
        {
            "name": "Suresh Transport",
            "email": "suresh@roadways.in",
            "password": "Password123",
            "company": "Kongu Roadways",
            "role": "transporter",
            "location": "Chennai",
            "country": "India",
        },
    )

    # Exporter creates a shipment and assigns Freight Forwarder
    shp = client.post(
        "/api/v1/ecosystem/shipments",
        headers=exp_hdr,
        json={
            "shipment_id": "SHP-CI-2026-01",
            "transport_mode": "SEA_FREIGHT",
            "shipment_name": "Precision Components Germany Export",
            "origin": "Ambattur, Chennai",
            "origin_port": "Chennai Port (INMAA)",
            "destination": "Hamburg, Germany",
            "destination_port": "Port of Hamburg (DEHAM)",
            "cargo_name": "Precision Electronic Assemblies",
            "cargo_type": "Electronics & Energy Systems",
            "hs_code": "8542.31",
            "packages_count": 25,
            "gross_weight_kg": 1240,
            "container_type": "20ft Dry Container",
            "consignee_details": "Hanseatic Electronics GmbH, Hamburg",
        },
    )
    assert shp.status_code == 201, shp.text
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/SHP-CI-2026-01/assign",
            headers=exp_hdr,
            json={"category": "freight_forwarder", "provider_id": ff["provider"]["provider_id"]},
        ).status_code
        == 200
    )

    # Transporter is NOT permitted to prefill Commercial Invoice (403)
    assert (
        client.get(
            "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/prefill",
            headers=tr_hdr,
        ).status_code
        == 403
    )

    # Exporter prefills Commercial Invoice
    prefill = client.get(
        "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/prefill",
        headers=exp_hdr,
    )
    assert prefill.status_code == 200, prefill.text
    pdata = prefill.json()
    assert pdata["document_type"] == "commercial_invoice"
    fmap = {f["key"]: f["value"] for f in pdata["fields"]}
    assert fmap["shipment_id"] == "SHP-CI-2026-01"
    assert "Coromandel Precision Exports" in fmap["exporter_shipper"]
    assert fmap["freight_forwarder"] == "BlueWave Marine Forwarders"
    # Official Shipping Bill must NEVER be fabricated when none is recorded
    assert fmap["shipping_bill_no_date"] == ""
    assert "Incoterms / Terms of Sale" in pdata["missing_mandatory_fields"]

    # Missing mandatory fields block final generation (400)
    assert (
        client.post(
            "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/generate",
            headers=exp_hdr,
            json={"fields": fmap, "line_items": pdata["line_items"]},
        ).status_code
        == 400
    )

    # Provide 9 products (> 7) + commercial details + Freight & Insurance
    fmap["incoterms"] = "CIF Hamburg"
    fmap["payment_terms"] = "100% L/C at Sight"
    fmap["currency"] = "USD"
    fmap["freight_amount"] = "450.00"
    fmap["insurance_amount"] = "125.00"

    # 9 items: each Qty=10, Unit Price=100 -> 1,000 each -> Subtotal = 9,000.00; Total = 9,575.00
    products = [
        {
            "description": f"Export Component Model #{i}",
            "hs_code": "8542.31",
            "qty": "10",
            "unit": "PCS",
            "net_weight": "120",
            "unit_price": "100.00",
            "total_value": "",
        }
        for i in range(1, 10)
    ]

    # Preview multi-page PDF
    prev = client.post(
        "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/preview-pdf",
        headers=exp_hdr,
        json={"fields": fmap, "line_items": products},
    )
    assert prev.status_code == 200
    assert prev.content.startswith(b"%PDF")
    with fitz.open(stream=prev.content, filetype="pdf") as pdf:
        assert len(pdf) >= 2  # Page 1 has rows 1-7, continuation page has rows 8-9
        all_text = "\n".join(p.get_text() for p in pdf)
        assert "COMMERCIAL INVOICE" in all_text
        assert "Export Component Model #1" in all_text
        assert "Export Component Model #8" in all_text
        assert "Export Component Model #9" in all_text
        assert "$9,000.00" in all_text
        assert "$9,575.00" in all_text

    # Generate & Save v1 -> verify shared with Freight Forwarder
    gen1 = client.post(
        "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/generate",
        headers=exp_hdr,
        json={"fields": fmap, "line_items": products},
    )
    assert gen1.status_code == 201, gen1.text
    doc1 = gen1.json()
    assert doc1["document_type"] == "commercial_invoice"
    assert doc1["version"] == 1
    assert doc1["storage_key"]
    assert client.get(f"/api/v1/ecosystem/documents/{doc1['document_id']}/download", headers=ff_hdr).status_code == 200

    # Generate v2 -> increments version & supersedes v1
    fmap["insurance_amount"] = "150.00"
    gen2 = client.post(
        "/api/v1/ecosystem/shipments/SHP-CI-2026-01/document-templates/commercial_invoice/generate",
        headers=exp_hdr,
        json={"fields": fmap, "line_items": products},
    )
    assert gen2.status_code == 201
    doc2 = gen2.json()
    assert doc2["version"] == 2
    assert doc2["previous_document_id"] == doc1["document_id"]
