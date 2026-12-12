"""Tests for app.document_extractor across TXT, PDF, scanned PDF, DOCX, XLSX, and images."""

from __future__ import annotations

import io

import docx
import openpyxl
import pymupdf
import pytest
from PIL import Image

from app.document_extractor import (
    CorruptedDocumentError,
    DocumentExtractor,
    DocumentResourceLimitError,
    MockOCRAdapter,
    PasswordProtectedDocumentError,
    UnavailableOCRAdapter,
    UnsupportedDocumentFormatError,
)
from app.schemas import DocumentType, ExtractionStatus


def _build_pdf_with_text(lines: list[str], *, encrypt_password: str | None = None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line)
        y += 18
    if encrypt_password:
        buf = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw=encrypt_password,
            user_pw=encrypt_password,
        )
    else:
        buf = doc.tobytes()
    doc.close()
    return buf


def _build_scanned_image_pdf() -> bytes:
    # Render a blank PNG image inside a PDF page with zero selectable text
    img_buf = io.BytesIO()
    Image.new("RGB", (200, 100), color="white").save(img_buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 250, 150), stream=img_buf.getvalue())
    buf = doc.tobytes()
    doc.close()
    return buf


def _build_docx_with_paragraphs_and_table() -> bytes:
    d = docx.Document()
    d.add_paragraph("PACKING LIST")
    d.add_paragraph("Packing List Number: PL-2026-09")
    d.add_paragraph("Exporter Name: Madras Electronics Pvt Ltd")
    table = d.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Cargo Description"
    table.cell(0, 1).text = "Electronic components"
    table.cell(1, 0).text = "Package Count"
    table.cell(1, 1).text = "100"
    table.cell(2, 0).text = "Gross Weight"
    table.cell(2, 1).text = "5000 kg"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _build_xlsx_multi_sheet() -> bytes:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Header"
    ws1["A1"] = "Commercial Invoice"
    ws1["A2"] = "Invoice Number"
    ws1["B2"] = "INV-XLSX-77"
    ws1["A3"] = "Currency"
    ws1["B3"] = "USD"
    ws2 = wb.create_sheet("Totals")
    ws2["A1"] = "Gross Weight"
    ws2["B1"] = 5000
    ws2["A2"] = "Total Value"
    ws2["B2"] = 42000
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_txt_extraction_preserves_references_and_null_missing_fields() -> None:
    extractor = DocumentExtractor(ocr_adapter=UnavailableOCRAdapter(), llm_enabled=False)
    txt = (
        b"COMMERCIAL INVOICE\n"
        b"Invoice Number: INV-2026-001\n"
        b"Exporter Name: Chennai Tech Exports\n"
        b"Total Value: 18500.50\n"
        b"Currency: USD\n"
    )
    raw = extractor.read_raw_content(txt, file_format="txt")
    res = extractor.extract_fields(
        document_id="DOC-1",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        raw_content=raw,
    )

    assert res.extraction_status == ExtractionStatus.COMPLETED
    assert res.fields["invoice_number"].value == "INV-2026-001"
    assert res.fields["invoice_number"].source_reference == "line=2"
    assert res.fields["total_value"].value == pytest.approx(18500.50)
    assert res.fields["currency"].value == "USD"
    # Absent fields must never be fabricated
    assert res.fields["consignee_name"].value is None
    assert res.fields["consignee_name"].confidence == 0.0


def test_pdf_selectable_text_extraction_and_page_references() -> None:
    extractor = DocumentExtractor(ocr_adapter=UnavailableOCRAdapter(), llm_enabled=False)
    pdf_bytes = _build_pdf_with_text(
        [
            "COMMERCIAL INVOICE",
            "Invoice Number: INV-PDF-01",
            "Invoice Date: 2026-12-10",
            "Gross Weight: 5000 kg",
            "Currency: USD",
            "Total Value: 50000",
        ]
    )
    raw = extractor.read_raw_content(pdf_bytes, file_format="pdf")
    res = extractor.extract_fields(
        document_id="DOC-PDF",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        raw_content=raw,
    )

    assert res.page_count == 1
    assert res.ocr_used is False
    assert res.fields["invoice_number"].value == "INV-PDF-01"
    assert res.fields["invoice_number"].source_reference == "page=1"
    assert res.fields["gross_weight"].value == pytest.approx(5000.0)


def test_scanned_pdf_routes_to_ocr_adapter_and_reports_unavailable_honestly() -> None:
    scanned_pdf = _build_scanned_image_pdf()

    # 1) Unavailable OCR never pretends OCR succeeded
    no_ocr_ext = DocumentExtractor(ocr_adapter=UnavailableOCRAdapter(), llm_enabled=False)
    raw_unavail = no_ocr_ext.read_raw_content(scanned_pdf, file_format="pdf")
    res_unavail = no_ocr_ext.extract_fields(
        document_id="DOC-SCAN-1",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        raw_content=raw_unavail,
    )
    assert res_unavail.ocr_used is True
    assert res_unavail.ocr_status == "unavailable"
    assert res_unavail.extraction_status == ExtractionStatus.OCR_UNAVAILABLE

    # 2) Mock OCR adapter extracts fields and flags low-confidence OCR for review
    mock_ocr = MockOCRAdapter(
        {
            "ocr:page=1": (
                "COMMERCIAL INVOICE\nInvoice Number: INV-OCR-99\nGross Weight: 5000\n",
                0.62,
            )
        }
    )
    ocr_ext = DocumentExtractor(ocr_adapter=mock_ocr, llm_enabled=False)
    raw_mocked = ocr_ext.read_raw_content(scanned_pdf, file_format="pdf")
    res_mocked = ocr_ext.extract_fields(
        document_id="DOC-SCAN-2",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        raw_content=raw_mocked,
    )
    assert res_mocked.ocr_status == "mocked"
    assert res_mocked.fields["invoice_number"].value == "INV-OCR-99"
    assert res_mocked.fields["invoice_number"].source_reference == "ocr:page=1"
    assert res_mocked.fields["invoice_number"].review_required is True


def test_docx_paragraphs_and_tables_and_xlsx_multisheet_extraction() -> None:
    extractor = DocumentExtractor(llm_enabled=False)

    docx_bytes = _build_docx_with_paragraphs_and_table()
    raw_docx = extractor.read_raw_content(docx_bytes, file_format="docx")
    res_docx = extractor.extract_fields(
        document_id="DOC-DOCX",
        shipment_id="SHP001",
        document_type=DocumentType.PACKING_LIST,
        raw_content=raw_docx,
    )
    assert res_docx.fields["packing_list_number"].value == "PL-2026-09"
    assert res_docx.fields["packing_list_number"].source_reference == "paragraph=2"
    assert res_docx.fields["package_count"].value == 100
    assert res_docx.fields["package_count"].source_reference == "table=1,row=2"
    assert res_docx.fields["gross_weight"].value == pytest.approx(5000.0)

    xlsx_bytes = _build_xlsx_multi_sheet()
    raw_xlsx = extractor.read_raw_content(xlsx_bytes, file_format="xlsx")
    res_xlsx = extractor.extract_fields(
        document_id="DOC-XLSX",
        shipment_id="SHP001",
        document_type=DocumentType.COMMERCIAL_INVOICE,
        raw_content=raw_xlsx,
    )
    assert res_xlsx.page_count == 2
    assert res_xlsx.fields["invoice_number"].value == "INV-XLSX-77"
    assert "sheet=Header" in (res_xlsx.fields["invoice_number"].source_reference or "")
    assert res_xlsx.fields["total_value"].value == pytest.approx(42000.0)
    assert "sheet=Totals" in (res_xlsx.fields["total_value"].source_reference or "")


def test_corrupted_password_protected_and_unsupported_documents() -> None:
    extractor = DocumentExtractor(llm_enabled=False)

    encrypted_pdf = _build_pdf_with_text(["Secret Invoice"], encrypt_password="secret")
    with pytest.raises(PasswordProtectedDocumentError):
        extractor.read_raw_content(encrypted_pdf, file_format="pdf")

    with pytest.raises(CorruptedDocumentError):
        extractor.read_raw_content(b"%PDF-1.4\nnot valid xref", file_format="pdf")

    with pytest.raises(CorruptedDocumentError):
        extractor.read_raw_content(b"not-an-image", file_format="png")

    with pytest.raises(UnsupportedDocumentFormatError):
        extractor.read_raw_content(b"data", file_format="exe")


def test_pdf_page_timeout_limits_and_image_ooxml_resource_guards() -> None:
    """Stage 7.1 extractor guards: PDF page/timeout caps, image pixel caps, malformed OOXML."""
    import zipfile

    doc = pymupdf.open()
    for i in range(5):
        p = doc.new_page()
        p.insert_text((72, 72), f"Page {i + 1}")
    five_page_pdf = doc.tobytes()
    doc.close()

    capped_extractor = DocumentExtractor(llm_enabled=False, max_pdf_pages=2)
    with pytest.raises(DocumentResourceLimitError, match="page count"):
        capped_extractor.read_raw_content(five_page_pdf, file_format="pdf")

    timeout_extractor = DocumentExtractor(llm_enabled=False, max_pdf_extraction_seconds=0.0)
    with pytest.raises(DocumentResourceLimitError, match="timeout"):
        timeout_extractor.read_raw_content(five_page_pdf, file_format="pdf")

    img_buf = io.BytesIO()
    Image.new("RGB", (200, 100), color="white").save(img_buf, format="PNG")
    img_capped = DocumentExtractor(llm_enabled=False, max_image_pixels=10_000)
    with pytest.raises(DocumentResourceLimitError):
        img_capped.read_raw_content(img_buf.getvalue(), file_format="png")

    malformed_docx = io.BytesIO()
    with zipfile.ZipFile(malformed_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<broken><xml>")
    with pytest.raises(CorruptedDocumentError):
        DocumentExtractor(llm_enabled=False).read_raw_content(
            malformed_docx.getvalue(), file_format="docx"
        )
