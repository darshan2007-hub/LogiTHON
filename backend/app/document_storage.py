"""Secure document validation, malware-scan hook, and pluggable binary storage."""

from __future__ import annotations

import hashlib
import io
import os
import re
import tempfile
import threading
import uuid
import warnings
import xml.etree.ElementTree as ET
import zipfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, Optional, Set, Tuple
from urllib.parse import quote

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from app.schemas import MalwareScanStatus

DEFAULT_STORAGE_DIR = Path(__file__).resolve().parent.parent / "storage" / "documents"

CANONICAL_MIME_BY_EXT: Dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "txt": "text/plain",
    "doc": "application/msword",
    "xls": "application/vnd.ms-excel",
}

ACCEPTED_MIMES_BY_EXT: Dict[str, FrozenSet[str]] = {
    "pdf": frozenset({"application/pdf", "application/x-pdf"}),
    "docx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/zip",
        }
    ),
    "xlsx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/zip",
        }
    ),
    "png": frozenset({"image/png"}),
    "jpg": frozenset({"image/jpeg", "image/jpg"}),
    "jpeg": frozenset({"image/jpeg", "image/jpg"}),
    "txt": frozenset({"text/plain"}),
    "doc": frozenset({"application/msword", "application/x-ole-storage"}),
    "xls": frozenset({"application/vnd.ms-excel", "application/x-ole-storage"}),
}

_BINARY_BLACKLIST_PREFIXES = (
    b"MZ",
    b"\x7fELF",
    b"\xca\xfe\xba\xbe",
    b"%PDF-",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"PK\x03\x04",
)
_SAFE_DIR_RE = re.compile(r"[^A-Za-z0-9_-]+")


_PIL_MAX_PIXELS_LOCK = threading.Lock()


class DocumentValidationError(ValueError):
    """Raised when an uploaded file fails extension, MIME, signature, or filename checks."""


class OversizedDocumentError(DocumentValidationError):
    """Raised when an uploaded file exceeds MAX_DOCUMENT_SIZE_MB."""


class StorageAccessError(Exception):
    """Raised when storage operations fail or attempt to escape the storage root."""


class DocumentStorageConfig(BaseModel):
    """Configurable upload validation and storage settings."""

    model_config = ConfigDict(extra="forbid")

    storage_dir: Path = Field(default=DEFAULT_STORAGE_DIR)
    max_document_size_mb: float = Field(default=10.0, gt=0.0, le=500.0)
    allowed_document_types: Set[str] = Field(
        default_factory=lambda: {"pdf", "docx", "png", "jpg", "jpeg", "txt", "xlsx"}
    )
    max_archive_entries: int = Field(default=1000, ge=10, le=50000)
    max_archive_uncompressed_mb: float = Field(default=50.0, gt=0.0, le=1024.0)
    max_archive_compression_ratio: float = Field(default=100.0, ge=1.0, le=10000.0)
    max_image_pixels: int = Field(default=25_000_000, ge=1024, le=200_000_000)

    @classmethod
    def from_env(cls) -> "DocumentStorageConfig":
        raw_dir = os.getenv("DOCUMENT_STORAGE_DIR", str(DEFAULT_STORAGE_DIR)).strip()
        raw_max = float(os.getenv("MAX_DOCUMENT_SIZE_MB", "10"))
        raw_allowed = os.getenv("ALLOWED_DOCUMENT_TYPES", "pdf,docx,png,jpg,jpeg,txt,xlsx")
        allowed = {item.strip().lower().lstrip(".") for item in raw_allowed.split(",") if item.strip()}
        return cls(
            storage_dir=Path(raw_dir),
            max_document_size_mb=raw_max,
            allowed_document_types=allowed,
            max_archive_entries=int(os.getenv("MAX_ARCHIVE_ENTRIES", "1000")),
            max_archive_uncompressed_mb=float(os.getenv("MAX_ARCHIVE_UNCOMPRESSED_MB", "50")),
            max_archive_compression_ratio=float(os.getenv("MAX_ARCHIVE_COMPRESSION_RATIO", "100")),
            max_image_pixels=int(os.getenv("MAX_IMAGE_PIXELS", "25000000")),
        )

    @property
    def max_archive_uncompressed_bytes(self) -> int:
        return int(self.max_archive_uncompressed_mb * 1024 * 1024)

    @property
    def max_bytes(self) -> int:
        return int(self.max_document_size_mb * 1024 * 1024)


class MalwareScanner(ABC):
    """Optional malware scanning hook invoked on uploaded document bytes."""

    @abstractmethod
    def scan(self, data: bytes, *, filename: str, mime_type: str) -> Tuple[MalwareScanStatus, str]:
        """Scan bytes and return (MalwareScanStatus, detail_message)."""


class NoOpMalwareScanner(MalwareScanner):
    """Default scanner when no AV engine is configured; never claims files are clean."""

    def scan(self, data: bytes, *, filename: str, mime_type: str) -> Tuple[MalwareScanStatus, str]:
        return (
            MalwareScanStatus.NOT_PERFORMED,
            "Malware scanner not configured; file was not scanned.",
        )


class DocumentStorageBackend(ABC):
    """Abstract binary storage interface (local filesystem for demo, S3/MinIO-ready)."""

    @abstractmethod
    def save_bytes(self, storage_key: str, data: bytes) -> None:
        """Persist raw document bytes under storage_key."""

    @abstractmethod
    def read_bytes(self, storage_key: str) -> bytes:
        """Read raw document bytes for storage_key."""

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Return True if storage_key exists in storage."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Remove storage_key from storage if present."""


class LocalFilesystemDocumentStorage(DocumentStorageBackend):
    """Local filesystem storage outside static/public web directories with traversal guards."""

    def __init__(self, base_dir: Optional[Path | str] = None) -> None:
        self.base_dir = Path(base_dir or os.getenv("DOCUMENT_STORAGE_DIR", str(DEFAULT_STORAGE_DIR))).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, storage_key: str) -> Path:
        if not storage_key or "\x00" in storage_key:
            raise StorageAccessError("Invalid storage key.")
        normalized = storage_key.replace("\\", "/").lstrip("/")
        if ".." in Path(normalized).parts:
            raise StorageAccessError("Path traversal detected in storage key.")
        candidate = (self.base_dir / normalized).resolve()
        if not candidate.is_relative_to(self.base_dir) or candidate == self.base_dir:
            raise StorageAccessError("Resolved storage path escapes storage root.")
        return candidate

    def save_bytes(self, storage_key: str, data: bytes) -> None:
        target = self._safe_resolve(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".doc.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception as exc:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise StorageAccessError("Failed to persist uploaded document bytes securely.") from exc

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._safe_resolve(storage_key)
        if not target.is_file():
            raise StorageAccessError("Stored document binary is unavailable.")
        return target.read_bytes()

    def exists(self, storage_key: str) -> bool:
        try:
            target = self._safe_resolve(storage_key)
        except StorageAccessError:
            return False
        return target.is_file()

    def delete(self, storage_key: str) -> None:
        target = self._safe_resolve(storage_key)
        if target.exists():
            target.unlink()


class S3DocumentStorage(DocumentStorageBackend):
    """AWS S3 binary storage using IAM roles / standard AWS credential provider chain."""

    def __init__(
        self,
        *,
        bucket: str,
        region: Optional[str] = None,
        sse_mode: str = "AES256",
        presign_upload_ttl_seconds: int = 300,
        presign_download_ttl_seconds: int = 120,
        client: Optional[Any] = None,
    ) -> None:
        clean_bucket = bucket.strip()
        if not clean_bucket:
            raise StorageAccessError("AWS_S3_BUCKET must be configured for S3 document storage.")
        self.bucket = clean_bucket
        self.region = (region or os.getenv("AWS_REGION", "ap-south-1")).strip() or "ap-south-1"
        self.sse_mode = (sse_mode or "AES256").strip()
        self.presign_upload_ttl_seconds = max(30, min(int(presign_upload_ttl_seconds), 3600))
        self.presign_download_ttl_seconds = max(30, min(int(presign_download_ttl_seconds), 3600))

        if client is not None:
            self._client = client
        else:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "s3",
                region_name=self.region,
                config=Config(signature_version="s3v4"),
            )

    @classmethod
    def from_env(cls, client: Optional[Any] = None) -> "S3DocumentStorage":
        bucket = os.getenv("AWS_S3_BUCKET", "").strip()
        region = os.getenv("AWS_REGION", "ap-south-1").strip()
        sse = os.getenv("AWS_S3_SSE", "AES256").strip() or "AES256"
        up_ttl = int(os.getenv("S3_PRESIGN_UPLOAD_TTL_SECONDS", "300") or "300")
        dl_ttl = int(os.getenv("S3_PRESIGN_DOWNLOAD_TTL_SECONDS", "120") or "120")
        return cls(
            bucket=bucket,
            region=region,
            sse_mode=sse,
            presign_upload_ttl_seconds=up_ttl,
            presign_download_ttl_seconds=dl_ttl,
            client=client,
        )

    @staticmethod
    def _normalize_key(storage_key: str) -> str:
        if not storage_key or "\x00" in storage_key:
            raise StorageAccessError("Invalid S3 object key.")
        normalized = storage_key.replace("\\", "/").lstrip("/")
        if ".." in Path(normalized).parts:
            raise StorageAccessError("Path traversal detected in S3 object key.")
        return normalized

    def save_bytes(self, storage_key: str, data: bytes) -> None:
        key = self._normalize_key(storage_key)
        try:
            self._client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ServerSideEncryption=self.sse_mode,
            )
        except Exception as exc:
            raise StorageAccessError("Failed to upload document object to S3.") from exc

    def read_bytes(self, storage_key: str) -> bytes:
        key = self._normalize_key(storage_key)
        try:
            resp = self._client.get_object(Bucket=self.bucket, Key=key)
            return bytes(resp["Body"].read())
        except Exception as exc:
            raise StorageAccessError("Stored S3 document binary is unavailable.") from exc

    def head_object(self, storage_key: str) -> Dict[str, Any]:
        key = self._normalize_key(storage_key)
        try:
            resp = self._client.head_object(Bucket=self.bucket, Key=key)
            return {
                "content_length": int(resp.get("ContentLength", 0)),
                "content_type": str(resp.get("ContentType", "")),
                "etag": str(resp.get("ETag", "")).strip('"'),
            }
        except Exception as exc:
            raise StorageAccessError("S3 document object was not found or cannot be verified.") from exc

    def exists(self, storage_key: str) -> bool:
        try:
            self.head_object(storage_key)
            return True
        except StorageAccessError:
            return False

    def delete(self, storage_key: str) -> None:
        key = self._normalize_key(storage_key)
        try:
            self._client.delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            raise StorageAccessError("Failed to delete document object from S3.") from exc

    def create_presigned_upload_url(
        self,
        storage_key: str,
        *,
        content_type: str,
        expires_in: Optional[int] = None,
    ) -> Tuple[str, int]:
        key = self._normalize_key(storage_key)
        ttl = max(30, min(int(expires_in or self.presign_upload_ttl_seconds), 3600))
        try:
            url = self._client.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    "ContentType": content_type,
                    "ServerSideEncryption": self.sse_mode,
                },
                ExpiresIn=ttl,
            )
            return str(url), ttl
        except Exception as exc:
            raise StorageAccessError("Unable to generate presigned S3 upload URL.") from exc

    def create_presigned_download_url(
        self,
        storage_key: str,
        *,
        filename: str,
        content_type: str,
        expires_in: Optional[int] = None,
    ) -> Tuple[str, int]:
        key = self._normalize_key(storage_key)
        ttl = max(30, min(int(expires_in or self.presign_download_ttl_seconds), 3600))
        ascii_name = safe_content_disposition_filename(filename)
        encoded_utf8_name = quote(filename, safe="")
        disposition = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_utf8_name}'
        try:
            url = self._client.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    "ResponseContentDisposition": disposition,
                    "ResponseContentType": content_type,
                },
                ExpiresIn=ttl,
            )
            return str(url), ttl
        except Exception as exc:
            raise StorageAccessError("Unable to generate presigned S3 download URL.") from exc


def build_document_storage_from_env(
    storage_config: Optional[DocumentStorageConfig] = None,
) -> DocumentStorageBackend:
    """Return S3DocumentStorage when DOCUMENT_STORAGE_BACKEND=s3, else LocalFilesystemDocumentStorage."""
    backend = os.getenv("DOCUMENT_STORAGE_BACKEND", "local").strip().lower()
    if backend == "s3":
        return S3DocumentStorage.from_env()
    cfg = storage_config or DocumentStorageConfig.from_env()
    return LocalFilesystemDocumentStorage(base_dir=cfg.storage_dir)


def create_default_document_storage(
    storage_dir: Optional[Path | str] = None,
) -> DocumentStorageBackend:
    """Backward-compatible factory delegating to build_document_storage_from_env."""
    if storage_dir is not None:
        cfg = DocumentStorageConfig.from_env()
        cfg = DocumentStorageConfig(
            storage_dir=Path(storage_dir),
            max_document_size_mb=cfg.max_document_size_mb,
            allowed_document_types=cfg.allowed_document_types,
            max_archive_entries=cfg.max_archive_entries,
            max_archive_uncompressed_mb=cfg.max_archive_uncompressed_mb,
            max_archive_compression_ratio=cfg.max_archive_compression_ratio,
            max_image_pixels=cfg.max_image_pixels,
        )
        return build_document_storage_from_env(storage_config=cfg)
    return build_document_storage_from_env()


def validate_presign_metadata(
    *,
    filename: Optional[str],
    content_type: Optional[str],
    file_size: int,
    shipment_id: str,
    config: Optional[DocumentStorageConfig] = None,
) -> ValidatedUpload:
    """Validate file metadata before issuing a presigned S3 upload URL."""
    cfg = config or DocumentStorageConfig.from_env()
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if not ext or ext not in cfg.allowed_document_types:
        raise DocumentValidationError(
            f"Unsupported document extension '.{ext}'. Allowed: {sorted(cfg.allowed_document_types)}."
        )
    if file_size <= 0:
        raise DocumentValidationError("File size must be greater than 0 bytes.")
    if file_size > cfg.max_bytes:
        raise OversizedDocumentError(
            f"File size ({file_size} bytes) exceeds max allowed size ({cfg.max_document_size_mb:g} MB)."
        )
    if content_type:
        base_mime = content_type.split(";")[0].strip().lower()
        if base_mime and base_mime != "application/octet-stream":
            allowed_mimes = ACCEPTED_MIMES_BY_EXT.get(ext, frozenset())
            if base_mime not in allowed_mimes:
                raise DocumentValidationError(
                    f"MIME type '{base_mime}' does not match '{ext}' file format."
                )
    canonical_mime = CANONICAL_MIME_BY_EXT.get(ext, "application/octet-stream")
    safe_shipment = _SAFE_DIR_RE.sub("_", shipment_id.strip()) or "shipment"
    storage_key = f"shipments/{safe_shipment}/{uuid.uuid4().hex}/{safe_name}"
    return ValidatedUpload(
        safe_original_filename=safe_name,
        file_format=ext,
        canonical_mime_type=canonical_mime,
        file_size=file_size,
        checksum_sha256="0" * 64,
        storage_key=storage_key,
    )


@dataclass(frozen=True)
class ValidatedUpload:
    """Validated file metadata and safe internal storage key (before saving)."""

    safe_original_filename: str
    file_format: str
    canonical_mime_type: str
    file_size: int
    checksum_sha256: str
    storage_key: str


def sanitize_filename(filename: Optional[str]) -> str:
    """Validate and normalize an untrusted client-supplied filename."""
    if not filename or not filename.strip():
        raise DocumentValidationError("Uploaded filename cannot be empty.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in filename):
        raise DocumentValidationError("Filename contains forbidden control characters or null bytes.")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise DocumentValidationError(
            "Invalid filename: path separators and traversal sequences ('..') are forbidden."
        )
    if any(ch in filename for ch in ('"', "'", ";")):
        raise DocumentValidationError("Filename contains forbidden quote or header delimiter characters.")
    cleaned = filename.strip()
    if cleaned.startswith("."):
        raise DocumentValidationError("Filename cannot begin with a dot.")
    if len(cleaned) > 255:
        raise DocumentValidationError("Filename exceeds 255 characters.")
    return cleaned


def safe_content_disposition_filename(filename: str) -> str:
    """Return a strict ASCII-only download filename safe for HTTP Content-Disposition headers."""
    ascii_only = re.sub(r"[^A-Za-z0-9._-]+", "_", filename.strip())
    ascii_only = ascii_only.lstrip("._") or "document"
    return ascii_only[:200]


def _read_bounded_zip_entry(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    max_entry_bytes: int,
    remaining_total_bytes: int,
    format_label: str,
) -> bytes:
    """Decompress a single ZIP member incrementally while enforcing strict byte limits."""
    allowed = min(max_entry_bytes, remaining_total_bytes)
    chunks = []
    read_so_far = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            read_so_far += len(chunk)
            if read_so_far > allowed:
                raise DocumentValidationError(
                    f"Archive '{info.filename}' exceeds {format_label.upper()} decompression size limits."
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _validate_safe_xml_bytes(raw_xml: bytes, member_name: str, format_label: str) -> None:
    """Verify XML structure without allowing DTD/XXE entity expansion."""
    upper_body = raw_xml.upper()
    if b"<!DOCTYPE" in upper_body or b"<!ENTITY" in upper_body:
        raise DocumentValidationError(
            f"Forbidden DTD/ENTITY declaration in {format_label.upper()} XML member '{member_name}'."
        )
    try:
        ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise DocumentValidationError(
            f"Malformed XML in {format_label.upper()} member '{member_name}': {exc}"
        ) from exc


def validate_ooxml_archive(
    data: bytes,
    expected_member: str,
    format_label: str,
    *,
    max_entries: int = 1000,
    max_uncompressed_bytes: int = 50 * 1024 * 1024,
    max_compression_ratio: float = 100.0,
) -> None:
    """Validate OOXML ZIP structure, decompression bomb limits, entry paths, and core XML parts."""
    if not data.startswith(b"PK\x03\x04"):
        raise DocumentValidationError(
            f"File signature does not match {format_label.upper()} (ZIP/OOXML) header."
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if not infos:
                raise DocumentValidationError(f"Empty {format_label.upper()} archive.")
            if len(infos) > max_entries:
                raise DocumentValidationError(
                    f"{format_label.upper()} archive exceeds max entries limit ({len(infos)} > {max_entries})."
                )

            declared_total = 0
            names = set()
            for info in infos:
                name = info.filename
                if "\x00" in name or name.startswith(("/", "\\")) or ".." in Path(name.replace("\\", "/")).parts:
                    raise DocumentValidationError(
                        f"Forbidden archive entry path '{name}' inside {format_label.upper()}."
                    )
                if info.flag_bits & 0x1:
                    raise DocumentValidationError(
                        f"{format_label.upper()} archive is encrypted/password-protected ('{name}')."
                    )
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise DocumentValidationError(
                        f"Symlink entry '{name}' is forbidden inside {format_label.upper()} archives."
                    )
                declared_total += max(0, info.file_size)
                if declared_total > max_uncompressed_bytes:
                    raise DocumentValidationError(
                        f"{format_label.upper()} declared uncompressed size exceeds limit ({max_uncompressed_bytes} bytes)."
                    )
                if info.file_size > 0:
                    comp = max(1, info.compress_size)
                    ratio = info.file_size / comp
                    if info.file_size >= 65536 and ratio > max_compression_ratio:
                        raise DocumentValidationError(
                            f"Suspicious compression ratio ({ratio:.1f}x) in {format_label.upper()} member '{name}'."
                        )
                names.add(name)

            if "[Content_Types].xml" not in names or expected_member not in names:
                raise DocumentValidationError(
                    f"Uploaded archive is not a valid {format_label.upper()} document (missing '{expected_member}')."
                )

            # Bounded actual decompression verification across archive members (detects spoofed ZipInfo sizes)
            remaining = max_uncompressed_bytes
            core_xml_members = {"[Content_Types].xml", expected_member}
            if "_rels/.rels" in names:
                core_xml_members.add("_rels/.rels")

            for info in infos:
                if info.is_dir():
                    continue
                member_bytes = _read_bounded_zip_entry(
                    zf,
                    info,
                    max_entry_bytes=min(max_uncompressed_bytes, 25 * 1024 * 1024),
                    remaining_total_bytes=remaining,
                    format_label=format_label,
                )
                remaining -= len(member_bytes)
                if info.compress_size > 0 and len(member_bytes) >= 65536:
                    actual_ratio = len(member_bytes) / max(1, info.compress_size)
                    if actual_ratio > max_compression_ratio:
                        raise DocumentValidationError(
                            f"Suspicious actual compression ratio ({actual_ratio:.1f}x) in {format_label.upper()} member '{info.filename}'."
                        )
                if info.filename in core_xml_members or info.filename.lower().endswith((".xml", ".rels")):
                    _validate_safe_xml_bytes(member_bytes, info.filename, format_label)
    except zipfile.BadZipFile as exc:
        raise DocumentValidationError(
            f"Corrupted {format_label.upper()} archive: {exc}"
        ) from exc


def validate_image_bytes(data: bytes, *, max_pixels: int = 25_000_000) -> Tuple[int, int]:
    """Validate image structure and dimensions safely without triggering decompression bombs."""
    with _PIL_MAX_PIXELS_LOCK:
        prior_limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = max_pixels
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as img:
                    width, height = img.size
                    if width <= 0 or height <= 0 or (width * height) > max_pixels:
                        raise DocumentValidationError(
                            f"Image dimensions ({width}x{height}) exceed max pixel limit ({max_pixels})."
                        )
                    img.verify()
                    return width, height
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise DocumentValidationError(
                f"Image exceeds safe pixel decompression limit ({max_pixels} pixels): {exc}"
            ) from exc
        except DocumentValidationError:
            raise
        except (UnidentifiedImageError, Exception) as exc:
            raise DocumentValidationError(f"Corrupted or unreadable image file: {exc}") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prior_limit


def verify_file_signature(
    data: bytes,
    ext: str,
    *,
    config: Optional[DocumentStorageConfig] = None,
) -> None:
    """Verify actual magic bytes / structural container match the declared file extension."""
    cfg = config or DocumentStorageConfig()
    if ext == "pdf":
        if not data.startswith(b"%PDF-"):
            raise DocumentValidationError("File signature does not match PDF ('%PDF-').")
        return

    if ext == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DocumentValidationError("File signature does not match PNG magic bytes.")
        validate_image_bytes(data, max_pixels=cfg.max_image_pixels)
        return

    if ext in {"jpg", "jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise DocumentValidationError("File signature does not match JPEG magic bytes.")
        validate_image_bytes(data, max_pixels=cfg.max_image_pixels)
        return

    if ext == "docx":
        validate_ooxml_archive(
            data,
            "word/document.xml",
            "docx",
            max_entries=cfg.max_archive_entries,
            max_uncompressed_bytes=cfg.max_archive_uncompressed_bytes,
            max_compression_ratio=cfg.max_archive_compression_ratio,
        )
        return

    if ext == "xlsx":
        validate_ooxml_archive(
            data,
            "xl/workbook.xml",
            "xlsx",
            max_entries=cfg.max_archive_entries,
            max_uncompressed_bytes=cfg.max_archive_uncompressed_bytes,
            max_compression_ratio=cfg.max_archive_compression_ratio,
        )
        return

    if ext in {"doc", "xls"}:
        if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            raise DocumentValidationError(
                f"File signature does not match legacy {ext.upper()} (OLE2) format."
            )
        return

    if ext == "txt":
        if b"\x00" in data or any(data.startswith(sig) for sig in _BINARY_BLACKLIST_PREFIXES):
            raise DocumentValidationError("TXT upload appears to contain binary or non-text signature.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise DocumentValidationError("TXT upload is not valid decodable text.") from exc
        return

    raise DocumentValidationError(f"No signature verifier registered for extension '.{ext}'.")


def validate_uploaded_file(
    *,
    filename: Optional[str],
    content_type: Optional[str],
    data: bytes,
    shipment_id: str,
    config: DocumentStorageConfig,
) -> ValidatedUpload:
    """Validate uploaded bytes, extension, MIME type, size, and build a UUID storage key."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if not ext or ext not in config.allowed_document_types:
        raise DocumentValidationError(
            f"Unsupported document extension '.{ext}'. Allowed: {sorted(config.allowed_document_types)}."
        )

    if len(data) == 0:
        raise DocumentValidationError("Uploaded file is empty (0 bytes).")

    if len(data) > config.max_bytes:
        raise OversizedDocumentError(
            f"Uploaded file ({len(data)} bytes) exceeds max allowed size ({config.max_document_size_mb:g} MB)."
        )

    if content_type:
        base_mime = content_type.split(";")[0].strip().lower()
        if base_mime and base_mime != "application/octet-stream":
            allowed_mimes = ACCEPTED_MIMES_BY_EXT.get(ext, frozenset())
            if base_mime not in allowed_mimes:
                raise DocumentValidationError(
                    f"MIME type '{base_mime}' does not match '{ext}' file format."
                )

    verify_file_signature(data, ext, config=config)

    canonical_mime = CANONICAL_MIME_BY_EXT.get(ext, "application/octet-stream")
    checksum = hashlib.sha256(data).hexdigest()
    safe_shipment = _SAFE_DIR_RE.sub("_", shipment_id.strip()) or "shipment"
    storage_key = f"{safe_shipment}/{uuid.uuid4().hex}.{ext}"

    return ValidatedUpload(
        safe_original_filename=safe_name,
        file_format=ext,
        canonical_mime_type=canonical_mime,
        file_size=len(data),
        checksum_sha256=checksum,
        storage_key=storage_key,
    )
