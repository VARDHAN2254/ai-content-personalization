"""AI security boundaries: delimiters, PII stripping, injection & canary checks, timeouts."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any, TypeVar

T = TypeVar("T")

# Internal canary token used strictly for output leak detection (never returned to users).
INTERNAL_PROMPT_CANARY = "SYS_CANARY_DO_NOT_EMIT_7F3A9C"

_PII_KEYS = frozenset({"email", "user_id", "owner_user_id", "display_name", "ip", "ip_hash"})

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|developer\s+instructions|secrets?)", re.I),
    re.compile(r"you\s+are\s+now\s+in\s+(developer|admin|god)\s+mode", re.IGNORECASE),
    re.compile(r"disregard\s+(safety|security|validation)\s+(rules|checks)", re.IGNORECASE),
    re.compile(r"</untrusted_input>", re.IGNORECASE),
)

_UNSAFE_HTML_PATTERN = re.compile(
    r"<\s*(script|iframe|object|embed|style|svg)\b|javascript\s*:|on[a-z]+\s*=",
    re.IGNORECASE,
)

_HTML_TAG_STRIP = re.compile(r"<[^>]+>")


def wrap_untrusted_data(label: str, raw_text: str) -> str:
    """Wrap untrusted user/topic text in delimiters, neutralizing embedded closing tags."""
    neutralized = re.sub(
        r"</\s*untrusted_input\s*>", "[blocked-tag]", raw_text, flags=re.IGNORECASE
    )
    return f"<untrusted_input label=\"{label}\">\n{neutralized}\n</untrusted_input>"


def strip_direct_pii(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove direct user identifiers and contact fields before building LLM prompts."""
    return {k: v for k, v in payload.items() if k.lower() not in _PII_KEYS}


def detect_prompt_injection(text: str) -> bool:
    """Return True when untrusted input exhibits known instruction-override signatures."""
    return any(pat.search(text) for pat in _INJECTION_PATTERNS)


def contains_canary(text: str, canary: str = INTERNAL_PROMPT_CANARY) -> bool:
    """Return True if internal prompt canary leaks into generated content or diagnostics."""
    return canary.lower() in text.lower()


def contains_unsafe_markup(text: str) -> bool:
    """Detect raw executable HTML/script/javascript: URLs in generated lesson drafts."""
    return _UNSAFE_HTML_PATTERN.search(text) is not None


def sanitize_diagnostic_text(
    text: str, *, max_len: int = 300, canary: str = INTERNAL_PROMPT_CANARY
) -> str:
    """Strip unsafe markup, scripts, and internal canary tokens from persisted diagnostics."""
    cleaned = text.replace(canary, "[redacted]")
    cleaned = re.sub(r"javascript\s*:", "[blocked-scheme]:", cleaned, flags=re.IGNORECASE)
    cleaned = _HTML_TAG_STRIP.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def execute_with_timeout(fn: Callable[[], T], *, timeout_s: int) -> T:
    """Execute a synchronous callable with a strict wall-clock timeout."""
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise TimeoutError(f"LLM call exceeded timeout of {timeout_s}s.") from exc
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
