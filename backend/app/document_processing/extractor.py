"""Runs untrusted PDF/DOCX/TXT extraction in an isolated, scrubbed subprocess."""

import json
import os
import subprocess  # noqa: S404  # nosec B404
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.document_processing.validation import DocumentFormat


@dataclass(frozen=True)
class ExtractedDocument:
    """Normalized document sections produced by the isolated parser worker."""

    page_count: int | None
    sections: list[dict[str, Any]]
    char_count: int


def extract_document_isolated(
    *,
    data: bytes,
    file_format: DocumentFormat,
    max_pages: int = 50,
    max_chars: int = 200_000,
    docx_max_uncompressed_bytes: int = 52_428_800,
    docx_max_compression_ratio: float = 25.0,
    cpu_limit_s: int = 10,
    memory_limit_mb: int = 512,
    timeout_s: int = 15,
) -> ExtractedDocument:
    """Execute parser_worker in a scrubbed temp directory with guaranteed cleanup."""
    backend_root = Path(__file__).resolve().parents[2]
    # Minimal environment: NEVER pass DATABASE_URL, secrets, or API keys to parser subprocess.
    safe_env: dict[str, str] = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(backend_root),
        "PYTHONNOUSERSITE": "1",
    }
    if "SYSTEMROOT" in os.environ:
        safe_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

    with tempfile.TemporaryDirectory(prefix="acp_parse_") as tmpdir:
        tmp_path = Path(tmpdir)
        input_path = tmp_path / f"input.{file_format}"
        output_path = tmp_path / "output.json"
        input_path.write_bytes(data)

        cmd = [
            sys.executable,
            "-m",
            "app.document_processing.parser_worker",
            str(input_path),
            file_format,
            str(output_path),
            str(max_pages),
            str(max_chars),
            str(docx_max_uncompressed_bytes),
            str(docx_max_compression_ratio),
            f"{cpu_limit_s}:{memory_limit_mb}",
        ]
        try:
            completed = subprocess.run(  # noqa: S603  # nosec B603
                cmd,
                cwd=str(backend_root),
                env=safe_env,
                timeout=timeout_s,
                capture_output=True,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError(
                status_code=422,
                code="EXTRACTION_TIMEOUT",
                message="Document parsing exceeded safety time limit.",
            ) from exc

        if completed.returncode != 0 or not output_path.is_file():
            raise AppError(
                status_code=422,
                code="EXTRACTION_FAILED",
                message="Document parsing failed in isolated worker.",
            )

        payload = json.loads(output_path.read_text(encoding="utf-8"))
        if not payload.get("ok"):
            raise AppError(
                status_code=422,
                code=str(payload.get("error_code", "EXTRACTION_FAILED")),
                message=str(payload.get("error_message", "Document could not be parsed.")),
            )

        return ExtractedDocument(
            page_count=payload.get("page_count"),
            sections=list(payload.get("sections", [])),
            char_count=int(payload.get("char_count", 0)),
        )
