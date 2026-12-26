"""Isolated subprocess parser worker for untrusted PDF, DOCX, and TXT files."""

import json
import re
import socket
import sys
import zipfile
from pathlib import Path
from typing import Any


def _apply_os_limits(cpu_seconds: int, memory_mb: int) -> None:
    """Apply Unix rlimits where available (enforced on Linux CI/staging/production)."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        mem_bytes = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    except (ImportError, ValueError, OSError):
        pass


def _disable_network() -> None:
    """Block outbound sockets inside the parser subprocess as defense-in-depth."""

    def _blocked(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("Network access is disabled inside document parser.")

    sock_mod: Any = socket
    sock_mod.socket = _blocked
    sock_mod.create_connection = _blocked


def _normalize_text(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _parse_pdf(input_path: Path, max_pages: int, max_chars: int) -> dict[str, Any]:
    import pymupdf

    fitz: Any = pymupdf
    doc = fitz.open(str(input_path))
    try:
        if doc.is_encrypted:
            return {
                "ok": False,
                "error_code": "PDF_ENCRYPTED",
                "error_message": "Encrypted or password-protected PDFs are not supported.",
            }
        page_count = int(doc.page_count)
        if page_count > max_pages:
            return {
                "ok": False,
                "error_code": "PDF_TOO_MANY_PAGES",
                "error_message": f"PDF exceeds maximum of {max_pages} pages.",
            }
        sections: list[dict[str, Any]] = []
        total_chars = 0
        for idx in range(page_count):
            page_text = _normalize_text(str(doc[idx].get_text("text")))
            if not page_text:
                continue
            remaining = max_chars - total_chars
            if remaining <= 0:
                break
            chunk = page_text[:remaining]
            total_chars += len(chunk)
            sections.append(
                {
                    "section_index": len(sections),
                    "heading": f"Page {idx + 1}",
                    "heading_level": 2,
                    "source_page_start": idx + 1,
                    "source_page_end": idx + 1,
                    "raw_text": chunk,
                    "char_count": len(chunk),
                }
            )
        if not sections:
            return {
                "ok": False,
                "error_code": "NO_EXTRACTABLE_TEXT",
                "error_message": "PDF contains no extractable text (OCR is not enabled).",
            }
        return {
            "ok": True,
            "page_count": page_count,
            "sections": sections,
            "char_count": total_chars,
        }
    finally:
        doc.close()


def _parse_docx(
    input_path: Path, max_chars: int, max_uncompressed_bytes: int, max_ratio: float
) -> dict[str, Any]:
    # Re-verify archive safety inside the isolated subprocess.
    with zipfile.ZipFile(input_path, "r") as zf:
        total = 0
        for info in zf.infolist():
            lower = info.filename.lower()
            if "vbaproject.bin" in lower or "vbadatabase" in lower:
                return {
                    "ok": False,
                    "error_code": "DOCX_MACROS_FORBIDDEN",
                    "error_message": "Macro-enabled Word documents are not permitted.",
                }
            total += info.file_size
            # Check ratio on entries >= 1 MB (python-docx stylesWithEffects.xml is ~438 KB @ 32x).
            if total > max_uncompressed_bytes or (
                info.file_size >= 1_048_576
                and info.compress_size > 0
                and (info.file_size / info.compress_size) > max_ratio
            ):
                return {
                    "ok": False,
                    "error_code": "ZIP_BOMB_DETECTED",
                    "error_message": "DOCX archive exceeded decompression safety limits.",
                }

    import docx

    document = docx.Document(str(input_path))
    sections: list[dict[str, Any]] = []
    current_heading: str | None = None
    current_level: int | None = None
    buffer: list[str] = []
    total_chars = 0

    def _flush() -> None:
        nonlocal total_chars
        text = _normalize_text("\n\n".join(buffer))
        buffer.clear()
        if not text:
            return
        remaining = max_chars - total_chars
        if remaining <= 0:
            return
        chunk = text[:remaining]
        total_chars += len(chunk)
        sections.append(
            {
                "section_index": len(sections),
                "heading": current_heading[:500] if current_heading else None,
                "heading_level": current_level,
                "source_page_start": None,
                "source_page_end": None,
                "raw_text": chunk,
                "char_count": len(chunk),
            }
        )

    for para in document.paragraphs:
        if total_chars >= max_chars:
            break
        raw = para.text.strip()
        if not raw:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            _flush()
            current_heading = raw
            digits = "".join(ch for ch in style_name if ch.isdigit())
            level = int(digits) if digits else 1
            current_level = max(1, min(6, level))
        else:
            buffer.append(raw)
    _flush()

    if not sections:
        return {
            "ok": False,
            "error_code": "NO_EXTRACTABLE_TEXT",
            "error_message": "DOCX document contains no extractable text.",
        }
    return {"ok": True, "page_count": None, "sections": sections, "char_count": total_chars}


def _parse_txt(input_path: Path, max_chars: int) -> dict[str, Any]:
    raw_bytes = input_path.read_bytes()
    if b"\x00" in raw_bytes:
        return {
            "ok": False,
            "error_code": "UNSUPPORTED_MEDIA_TYPE",
            "error_message": "TXT contains binary null bytes.",
        }
    try:
        text = _normalize_text(raw_bytes.decode("utf-8", errors="strict"))
    except UnicodeDecodeError:
        return {
            "ok": False,
            "error_code": "UNSUPPORTED_MEDIA_TYPE",
            "error_message": "TXT must be valid UTF-8.",
        }
    if not text:
        return {
            "ok": False,
            "error_code": "NO_EXTRACTABLE_TEXT",
            "error_message": "TXT document is empty.",
        }

    truncated = text[:max_chars]
    sections: list[dict[str, Any]] = []
    heading: str | None = None
    level: int | None = None
    buf: list[str] = []

    def _flush() -> None:
        body = _normalize_text("\n\n".join(buf))
        buf.clear()
        if not body:
            return
        sections.append(
            {
                "section_index": len(sections),
                "heading": heading[:500] if heading else f"Section {len(sections) + 1}",
                "heading_level": level or 2,
                "source_page_start": None,
                "source_page_end": None,
                "raw_text": body,
                "char_count": len(body),
            }
        )

    for block in re.split(r"\n{2,}", truncated):
        line = block.strip()
        if not line:
            continue
        if line.startswith("#"):
            _flush()
            hashes = len(line) - len(line.lstrip("#"))
            level = max(1, min(6, hashes))
            heading = line.lstrip("#").strip() or f"Section {len(sections) + 1}"
        else:
            buf.append(line)
    _flush()

    if not sections:
        sections.append(
            {
                "section_index": 0,
                "heading": heading or "Section 1",
                "heading_level": level or 2,
                "source_page_start": None,
                "source_page_end": None,
                "raw_text": truncated,
                "char_count": len(truncated),
            }
        )
    return {
        "ok": True,
        "page_count": None,
        "sections": sections,
        "char_count": sum(int(s["char_count"]) for s in sections),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 9:
        return 2
    input_path = Path(argv[1])
    fmt = argv[2]
    output_path = Path(argv[3])
    max_pages = int(argv[4])
    max_chars = int(argv[5])
    max_uncompressed = int(argv[6])
    max_ratio = float(argv[7])
    cpu_s, mem_mb = (int(x) for x in argv[8].split(":", 1))

    _apply_os_limits(cpu_s, mem_mb)
    _disable_network()

    try:
        if fmt == "pdf":
            result = _parse_pdf(input_path, max_pages, max_chars)
        elif fmt == "docx":
            result = _parse_docx(input_path, max_chars, max_uncompressed, max_ratio)
        elif fmt == "txt":
            result = _parse_txt(input_path, max_chars)
        else:
            result = {
                "ok": False,
                "error_code": "UNSUPPORTED_MEDIA_TYPE",
                "error_message": "Unsupported document format.",
            }
    except Exception:
        result = {
            "ok": False,
            "error_code": "EXTRACTION_FAILED",
            "error_message": "Document could not be parsed safely.",
        }

    output_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
