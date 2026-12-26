"""Structured JSON logging with secret and PII redaction."""

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_REDACTED = "[REDACTED]"
_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|secret|token|cookie|authorization|api[_-]?key|otp|pepper|csrf|email)",
    re.IGNORECASE,
)


def redact_value(key: str, value: Any) -> Any:
    """Redact sensitive fields before emitting structured logs."""
    if _SENSITIVE_KEY_PATTERN.search(key):
        return _REDACTED
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    return value


class JsonRedactingFormatter(logging.Formatter):
    """Formats log records as single-line JSON with sensitive keys redacted."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None)
        if request_id is not None:
            payload["request_id"] = request_id
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            for key, value in extra_fields.items():
                payload[key] = redact_value(key, value)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger once with the redacting JSON formatter."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    if not any(isinstance(h.formatter, JsonRedactingFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonRedactingFormatter())
        root.handlers = [handler]
