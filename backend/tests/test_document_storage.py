"""Tests for app.document_storage security validation, malware hook, and local storage."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.document_storage import (
    DocumentStorageConfig,
    DocumentValidationError,
    LocalFilesystemDocumentStorage,
    NoOpMalwareScanner,
    OversizedDocumentError,
    StorageAccessError,
    validate_uploaded_file,
)
from app.schemas import MalwareScanStatus


def test_valid_txt_and_pdf_signatures_and_local_storage_roundtrip(tmp_path: Path) -> None:
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs", max_document_size_mb=1.0)
    storage = LocalFilesystemDocumentStorage(base_dir=cfg.storage_dir)

    txt_bytes = b"Commercial Invoice\nInvoice Number: INV-1001"
    validated = validate_uploaded_file(
        filename="invoice.txt",
        content_type="text/plain",
        data=txt_bytes,
        shipment_id="SHP001",
        config=cfg,
    )
    assert validated.file_format == "txt"
    assert validated.canonical_mime_type == "text/plain"
    assert validated.storage_key.startswith("SHP001/")
    assert "invoice.txt" not in validated.storage_key

    storage.save_bytes(validated.storage_key, txt_bytes)
    assert storage.exists(validated.storage_key) is True
    assert storage.read_bytes(validated.storage_key) == txt_bytes

    scan_status, scan_msg = NoOpMalwareScanner().scan(
        txt_bytes, filename="invoice.txt", mime_type="text/plain"
    )
    assert scan_status == MalwareScanStatus.NOT_PERFORMED
    assert "not scanned" in scan_msg.lower()


@pytest.mark.parametrize(
    "bad_filename",
    [
        "../../etc/passwd.txt",
        "subdir/invoice.txt",
        "subdir\\invoice.txt",
        "evil\x00.txt",
        "   ",
    ],
)
def test_filename_path_traversal_and_storage_escape_blocked(tmp_path: Path, bad_filename: str) -> None:
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs")
    with pytest.raises(DocumentValidationError):
        validate_uploaded_file(
            filename=bad_filename,
            content_type="text/plain",
            data=b"hello",
            shipment_id="SHP001",
            config=cfg,
        )

    storage = LocalFilesystemDocumentStorage(base_dir=cfg.storage_dir)
    with pytest.raises(StorageAccessError):
        storage.save_bytes("../escape.txt", b"hack")
    with pytest.raises(StorageAccessError):
        storage.read_bytes("../../secret.txt")


def test_rejects_empty_oversized_unsupported_mime_and_signature_mismatches(tmp_path: Path) -> None:
    cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs", max_document_size_mb=0.001)

    with pytest.raises(DocumentValidationError, match="empty"):
        validate_uploaded_file(
            filename="empty.txt", content_type="text/plain", data=b"", shipment_id="SHP001", config=cfg
        )

    with pytest.raises(OversizedDocumentError):
        validate_uploaded_file(
            filename="big.txt",
            content_type="text/plain",
            data=b"A" * 5000,
            shipment_id="SHP001",
            config=cfg,
        )

    with pytest.raises(DocumentValidationError, match="Unsupported"):
        validate_uploaded_file(
            filename="script.exe",
            content_type="application/octet-stream",
            data=b"MZ\x90\x00",
            shipment_id="SHP001",
            config=cfg,
        )

    # Spoofed PDF extension carrying executable/text bytes
    with pytest.raises(DocumentValidationError, match="PDF"):
        validate_uploaded_file(
            filename="fake.pdf",
            content_type="application/pdf",
            data=b"Not actually a PDF",
            shipment_id="SHP001",
            config=cfg,
        )

    # Valid PNG bytes but declared as PDF MIME type
    png_header = b"\x89PNG\r\n\x1a\nihdr_stub"
    with pytest.raises(DocumentValidationError, match="MIME type"):
        validate_uploaded_file(
            filename="image.png",
            content_type="application/pdf",
            data=png_header,
            shipment_id="SHP001",
            config=cfg,
        )

    # Corrupted DOCX (PK header but invalid zip)
    with pytest.raises(DocumentValidationError, match="Corrupted DOCX"):
        validate_uploaded_file(
            filename="bad.docx",
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            data=b"PK\x03\x04corrupted_zip_payload",
            shipment_id="SHP001",
            config=cfg,
        )


def test_ooxml_zip_bombs_malformed_xml_xxe_and_image_bombs_rejected(tmp_path: Path) -> None:
    """Stage 7.1 file security: block ZIP bombs, entry floods, XXE XML, image bombs, CRLF names."""
    import io
    import zipfile
    from PIL import Image

    cfg = DocumentStorageConfig(
        storage_dir=tmp_path / "docs",
        max_document_size_mb=5.0,
        max_archive_entries=10,
        max_archive_uncompressed_mb=0.5,
        max_archive_compression_ratio=20.0,
        max_image_pixels=10_000,
    )

    # 1) Control characters / header delimiters in filenames blocked
    for bad_name in ("invoice\r\nX-Evil: 1.txt", "bad;name.txt", ".hidden.txt"):
        with pytest.raises(DocumentValidationError):
            validate_uploaded_file(
                filename=bad_name,
                content_type="text/plain",
                data=b"hello",
                shipment_id="SHP001",
                config=cfg,
            )

    # 2) DOCX with excessive compression ratio / decompression size bomb
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<document/>")
        zf.writestr("word/padding.txt", "A" * (800 * 1024))
    with pytest.raises(DocumentValidationError):
        validate_uploaded_file(
            filename="bomb.docx",
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            data=bomb_buf.getvalue(),
            shipment_id="SHP001",
            config=cfg,
        )

    # 3) DOCX with XXE <!DOCTYPE declaration rejected
    xxe_buf = io.BytesIO()
    with zipfile.ZipFile(xxe_buf, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><Types/>',
        )
        zf.writestr("word/document.xml", "<document/>")
    with pytest.raises(DocumentValidationError, match="DTD/ENTITY"):
        validate_uploaded_file(
            filename="xxe.docx",
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            data=xxe_buf.getvalue(),
            shipment_id="SHP001",
            config=cfg,
        )

    # 4) Image exceeding max_image_pixels (decompression bomb) rejected
    big_png = io.BytesIO()
    Image.new("RGB", (200, 100), color="white").save(big_png, format="PNG")  # 20,000 px > 10,000
    with pytest.raises(DocumentValidationError, match="pixel"):
        validate_uploaded_file(
            filename="huge.png",
            content_type="image/png",
            data=big_png.getvalue(),
            shipment_id="SHP001",
            config=cfg,
        )
