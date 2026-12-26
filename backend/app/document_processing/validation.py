"""Strict upload validation: extension, size, magic bytes, zip-bomb/macro, UTF-8 checks."""

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.core.errors import AppError

DocumentFormat = Literal["pdf", "docx", "txt"]

_ALLOWED_EXTENSIONS: dict[str, tuple[DocumentFormat, str]] = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".txt": ("txt", "text/plain"),
}

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_MAX_ZIP_ENTRIES = 500
_MACRO_INDICATORS = ("vbaproject.bin", "vbadatabase", "macrosheets")


@dataclass(frozen=True)
class ValidatedUpload:
    """Verified upload metadata ready for private storage and extraction."""

    safe_filename: str
    file_format: DocumentFormat
    mime_type: str
    size_bytes: int
    sha256_checksum: str


def sanitize_filename(raw_name: str | None, *, fallback_ext: str = "txt") -> str:
    """Strip path traversal, null bytes, and control chars; cap display name at 255 chars."""
    if not raw_name:
        return f"document.{fallback_ext}"
    cleaned = raw_name.replace("\x00", "").replace("\\", "/")
    basename = cleaned.split("/")[-1].strip()
    basename = re.sub(r"[\x00-\x1f\x7f]", "", basename)
    basename = basename.lstrip(".")
    if not basename:
        return f"document.{fallback_ext}"
    if len(basename) > 255:
        if "." in basename:
            stem, ext = basename.rsplit(".", 1)
            keep_ext = ext[:10]
            return f"{stem[: 255 - len(keep_ext) - 1]}.{keep_ext}"
        return basename[:255]
    return basename


def generate_storage_key(
    *, owner_user_id: UUID, document_id: UUID, file_format: DocumentFormat
) -> str:
    """Generate opaque non-guessable private storage key with zero user-supplied text."""
    return f"docs/{owner_user_id}/{document_id}.{file_format}"


def _inspect_docx_archive(
    data: bytes, *, max_uncompressed_bytes: int, max_ratio: float
) -> None:
    if not data.startswith(_ZIP_MAGIC):
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="File content does not match DOCX format.",
        )
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), mode="r")
    except zipfile.BadZipFile as exc:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="Uploaded DOCX archive is invalid or corrupted.",
        ) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise AppError(
                status_code=422,
                code="ZIP_BOMB_DETECTED",
                message="DOCX archive contains too many entries.",
            )
        names = set()
        total_uncompressed = 0
        for info in infos:
            lower = info.filename.lower().replace("\\", "/")
            if ".." in lower.split("/") or lower.startswith("/"):
                raise AppError(
                    status_code=422,
                    code="DOCX_INVALID_ENTRY",
                    message="DOCX archive contains an unsafe entry path.",
                )
            if any(ind in lower for ind in _MACRO_INDICATORS):
                raise AppError(
                    status_code=415,
                    code="DOCX_MACROS_FORBIDDEN",
                    message="Macro-enabled Word documents are not permitted.",
                )
            total_uncompressed += info.file_size
            if total_uncompressed > max_uncompressed_bytes:
                raise AppError(
                    status_code=422,
                    code="ZIP_BOMB_DETECTED",
                    message="DOCX uncompressed size exceeds safety limit.",
                )
            # Check ratio on entries >= 1 MB (python-docx stylesWithEffects.xml is ~438 KB @ 32x).
            if (
                info.file_size >= 1_048_576
                and info.compress_size > 0
                and (info.file_size / info.compress_size) > max_ratio
            ):
                raise AppError(
                    status_code=422,
                    code="ZIP_BOMB_DETECTED",
                    message="DOCX compression ratio exceeds safety limit.",
                )
            names.add(lower)
        if "[content_types].xml" not in names or "word/document.xml" not in names:
            raise AppError(
                status_code=415,
                code="UNSUPPORTED_MEDIA_TYPE",
                message="Uploaded archive is missing required DOCX structure.",
            )
        ct_bytes = zf.read("[Content_Types].xml")
        if b"macroEnabled" in ct_bytes or b"vbaData" in ct_bytes:
            raise AppError(
                status_code=415,
                code="DOCX_MACROS_FORBIDDEN",
                message="Macro-enabled Word documents are not permitted.",
            )


def _inspect_txt_bytes(data: bytes) -> None:
    if b"\x00" in data:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="TXT uploads must not contain binary null bytes.",
        )
    try:
        decoded = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="TXT uploads must be valid UTF-8 text.",
        ) from exc
    if not decoded.strip():
        raise AppError(
            status_code=422,
            code="EMPTY_DOCUMENT",
            message="Uploaded text document is empty.",
        )


def validate_upload_bytes(
    *,
    raw_filename: str | None,
    data: bytes,
    max_pdf_docx_bytes: int,
    max_txt_bytes: int,
    docx_max_uncompressed_bytes: int,
    docx_max_compression_ratio: float,
) -> ValidatedUpload:
    """Validate extension, byte size, magic bytes, macro/zip-bomb safety, and UTF-8 text."""
    safe_name = sanitize_filename(raw_filename)
    if "." not in safe_name:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="File extension must be one of: .pdf, .docx, .txt.",
        )
    ext = "." + safe_name.rsplit(".", 1)[1].lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_MEDIA_TYPE",
            message="Only .pdf, .docx, and .txt files are supported.",
        )
    file_format, mime_type = _ALLOWED_EXTENSIONS[ext]

    size_bytes = len(data)
    if size_bytes == 0:
        raise AppError(
            status_code=422,
            code="EMPTY_DOCUMENT",
            message="Uploaded file is empty.",
        )
    max_allowed = max_txt_bytes if file_format == "txt" else max_pdf_docx_bytes
    if size_bytes > max_allowed:
        raise AppError(
            status_code=413,
            code="FILE_TOO_LARGE",
            message=f"File exceeds maximum allowed size of {max_allowed} bytes.",
        )

    if file_format == "pdf":
        if not data.startswith(_PDF_MAGIC):
            raise AppError(
                status_code=415,
                code="UNSUPPORTED_MEDIA_TYPE",
                message="File content does not match PDF signature.",
            )
    elif file_format == "docx":
        _inspect_docx_archive(
            data,
            max_uncompressed_bytes=docx_max_uncompressed_bytes,
            max_ratio=docx_max_compression_ratio,
        )
    else:
        _inspect_txt_bytes(data)

    checksum = hashlib.sha256(data).hexdigest()
    return ValidatedUpload(
        safe_filename=safe_name,
        file_format=file_format,
        mime_type=mime_type,
        size_bytes=size_bytes,
        sha256_checksum=checksum,
    )
