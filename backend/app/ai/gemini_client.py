"""Opt-in Google Gemini REST adapter implementing LLMClient (DEC-02 staging)."""

import logging
import re
import secrets
import time
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.ai.client import PromptBundle, StructuredLLMResult

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_SAFE_MODEL_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class GeminiAPIError(RuntimeError):
    """Sanitized error raised on Gemini failures (never contains keys, prompts, or bodies)."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GeminiLLMClient:
    """Thin httpx adapter for Google Gemini generateContent with structured JSON validation."""

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str,
        timeout_s: int = 45,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        cleaned_key = api_key.strip()
        cleaned_model = model_id.strip()
        if not cleaned_key:
            raise ValueError("GEMINI_API_KEY must be non-empty.")
        if not cleaned_model or not _SAFE_MODEL_RE.fullmatch(cleaned_model):
            raise ValueError("Invalid Gemini model identifier.")
        if max_retries < 0 or max_retries > 5:
            raise ValueError("max_retries must be between 0 and 5.")

        self._api_key = cleaned_key
        self._model_id = cleaned_model
        self._timeout_s = timeout_s
        self._max_retries = max_retries
        self._backoff_base_s = max(0.0, backoff_base_s)
        self._transport = transport
        self._sleep_fn = sleep_fn

    @property
    def model_id(self) -> str:
        return self._model_id

    def _compute_backoff_s(self, attempt: int, retry_after_header: str | None) -> float:
        if retry_after_header is not None:
            try:
                parsed = float(retry_after_header.strip())
                if 0.0 <= parsed <= 10.0:
                    return parsed
            except ValueError:
                pass
        jitter_s = secrets.randbelow(250) / 1000.0
        base_delay = float(self._backoff_base_s * (2**attempt))
        return min(base_delay, 16.0) + jitter_s

    def _extract_json_text(self, payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise GeminiAPIError("Gemini response contained no candidates.")
        first = candidates[0]
        if not isinstance(first, dict):
            raise GeminiAPIError("Gemini response candidate had unexpected shape.")
        content = first.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not parts:
            raise GeminiAPIError("Gemini response contained no content parts.")
        text = parts[0].get("text") if isinstance(parts[0], dict) else None
        if not isinstance(text, str) or not text.strip():
            raise GeminiAPIError("Gemini response text part was empty.")
        return text.strip()

    def _extract_usage(self, payload: dict[str, Any]) -> tuple[int, int]:
        usage = payload.get("usageMetadata")
        if not isinstance(usage, dict):
            return 0, 0
        raw_in = usage.get("promptTokenCount", 0)
        raw_out = usage.get("candidatesTokenCount", 0)
        in_tokens = raw_in if isinstance(raw_in, int) and raw_in >= 0 else 0
        out_tokens = raw_out if isinstance(raw_out, int) and raw_out >= 0 else 0
        return in_tokens, out_tokens

    def generate_structured(
        self,
        *,
        prompt_bundle: PromptBundle,
        response_model: type[T],
        timeout_s: int = 45,
        max_output_tokens: int = 4000,
    ) -> StructuredLLMResult[T]:
        url = f"{_GEMINI_BASE_URL}/{self._model_id}:generateContent"
        # Pass API key via header (never query string) so it cannot leak in URL logs.
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "systemInstruction": {
                "parts": [{"text": prompt_bundle.system_instructions}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt_bundle.untrusted_data}],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "maxOutputTokens": max_output_tokens,
            },
        }
        effective_timeout = min(timeout_s, self._timeout_s)
        started = time.monotonic()

        response_payload: dict[str, Any] | None = None
        last_status: int | None = None
        with httpx.Client(transport=self._transport, timeout=float(effective_timeout)) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    resp = client.post(url, headers=headers, json=body)
                except httpx.TransportError as exc:
                    last_status = None
                    if attempt < self._max_retries:
                        delay = self._compute_backoff_s(attempt, None)
                        logger.warning(
                            "gemini_transport_retry",
                            extra={
                                "model_id": self._model_id,
                                "attempt": attempt + 1,
                                "delay_s": round(delay, 3),
                            },
                        )
                        self._sleep_fn(delay)
                        continue
                    raise GeminiAPIError(
                        "Gemini request failed due to a transport error."
                    ) from exc

                last_status = resp.status_code
                if resp.status_code in _RETRYABLE_STATUS_CODES:
                    if attempt < self._max_retries:
                        delay = self._compute_backoff_s(attempt, resp.headers.get("Retry-After"))
                        logger.warning(
                            "gemini_http_retry",
                            extra={
                                "model_id": self._model_id,
                                "status_code": resp.status_code,
                                "attempt": attempt + 1,
                                "delay_s": round(delay, 3),
                            },
                        )
                        self._sleep_fn(delay)
                        continue
                    raise GeminiAPIError(
                        f"Gemini API returned retryable HTTP {resp.status_code} "
                        f"after {self._max_retries + 1} attempts.",
                        status_code=resp.status_code,
                    )

                if resp.status_code >= 400:
                    raise GeminiAPIError(
                        f"Gemini API request failed with HTTP {resp.status_code}.",
                        status_code=resp.status_code,
                    )

                try:
                    parsed_body = resp.json()
                except ValueError as exc:
                    raise GeminiAPIError(
                        "Gemini API returned invalid JSON envelope.",
                        status_code=resp.status_code,
                    ) from exc
                if not isinstance(parsed_body, dict):
                    raise GeminiAPIError(
                        "Gemini API returned unexpected JSON payload type.",
                        status_code=resp.status_code,
                    )
                response_payload = parsed_body
                break

        if response_payload is None:
            raise GeminiAPIError(
                "Gemini API request did not complete.",
                status_code=last_status,
            )

        raw_text = self._extract_json_text(response_payload)
        try:
            validated = response_model.model_validate_json(raw_text)
        except ValidationError as exc:
            raise GeminiAPIError(
                f"Gemini output failed schema validation for {response_model.__name__}."
            ) from exc

        in_tokens, out_tokens = self._extract_usage(response_payload)
        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        logger.info(
            "gemini_structured_ok",
            extra={
                "model_id": self._model_id,
                "schema": response_model.__name__,
                "input_tokens": in_tokens,
                "output_tokens": out_tokens,
                "latency_ms": latency_ms,
            },
        )
        return StructuredLLMResult(
            parsed_output=validated,
            provider="gemini",
            model_id=self._model_id,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            latency_ms=latency_ms,
            estimated_cost_usd=0.0,  # Free-tier staging default; configure pricing post-eval.
        )
