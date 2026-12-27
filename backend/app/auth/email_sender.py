"""Provider-agnostic EmailSender interface and adapters (DEC-05 staging: Resend)."""

import logging
import secrets
import smtplib
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)

_RESEND_EMAILS_URL = "https://api.resend.com/emails"


class ResendEmailError(RuntimeError):
    """Sanitized Resend failure (never includes OTP codes, recipients, or API keys)."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class SentOtpEmail:
    to_email: str
    purpose: str
    code: str


class EmailSender(Protocol):
    """Narrow email adapter interface so DEC-05 vendor choice stays isolated."""

    def send_otp(self, *, to_email: str, purpose: str, code: str, ttl_minutes: int) -> None: ...


class InMemoryEmailSender:
    """Offline test adapter capturing sent OTP emails in memory (never logs codes)."""

    def __init__(self) -> None:
        self.sent: list[SentOtpEmail] = []

    def send_otp(self, *, to_email: str, purpose: str, code: str, ttl_minutes: int) -> None:
        _ = ttl_minutes
        self.sent.append(SentOtpEmail(to_email=to_email, purpose=purpose, code=code))


class MailpitEmailSender:
    """Local SMTP adapter (e.g., Mailpit or SMTP fallback) without API keys."""

    def __init__(self, *, host: str, port: int, from_address: str) -> None:
        self._host = host
        self._port = port
        self._from_address = from_address

    def send_otp(self, *, to_email: str, purpose: str, code: str, ttl_minutes: int) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"Your verification code ({purpose.replace('_', ' ')})"
        msg["From"] = self._from_address
        msg["To"] = to_email
        msg.set_content(
            f"Your one-time verification code is: {code}\n"
            f"This code expires in {ttl_minutes} minutes.\n"
            "If you did not request this code, you can safely ignore this message."
        )
        with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
            smtp.send_message(msg)


class ResendEmailSender:
    """Opt-in Resend REST adapter (never logs OTP codes, recipients, or API keys)."""

    def __init__(
        self,
        *,
        api_key: str,
        from_address: str,
        timeout_s: float = 10.0,
        max_retries: int = 2,
        backoff_base_s: float = 0.5,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        cleaned_key = api_key.strip()
        cleaned_from = from_address.strip()
        if not cleaned_key:
            raise ValueError("RESEND_API_KEY must be non-empty.")
        if not cleaned_from:
            raise ValueError("EMAIL_FROM_ADDRESS must be non-empty.")
        if max_retries < 0 or max_retries > 5:
            raise ValueError("max_retries must be between 0 and 5.")

        self._api_key = cleaned_key
        self._from_address = cleaned_from
        self._timeout_s = timeout_s
        self._max_retries = max_retries
        self._backoff_base_s = max(0.0, backoff_base_s)
        self._transport = transport
        self._sleep_fn = sleep_fn

    def _backoff_s(self, attempt: int) -> float:
        jitter_s = secrets.randbelow(200) / 1000.0
        base_delay = float(self._backoff_base_s * (2**attempt))
        return min(base_delay, 8.0) + jitter_s

    def send_otp(self, *, to_email: str, purpose: str, code: str, ttl_minutes: int) -> None:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "from": self._from_address,
            "to": [to_email],
            "subject": f"Your verification code ({purpose.replace('_', ' ')})",
            "text": (
                f"Your one-time verification code is: {code}\n"
                f"This code expires in {ttl_minutes} minutes.\n"
                "If you did not request this code, you can safely ignore this message."
            ),
        }
        with httpx.Client(transport=self._transport, timeout=self._timeout_s) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    resp = client.post(_RESEND_EMAILS_URL, headers=headers, json=payload)
                except httpx.TransportError as exc:
                    if attempt < self._max_retries:
                        self._sleep_fn(self._backoff_s(attempt))
                        continue
                    raise ResendEmailError(
                        "Resend email delivery failed due to a transport error."
                    ) from exc

                if 200 <= resp.status_code < 300:
                    logger.info(
                        "resend_otp_dispatched",
                        extra={"purpose": purpose, "status_code": resp.status_code},
                    )
                    return

                if resp.status_code >= 500 and attempt < self._max_retries:
                    logger.warning(
                        "resend_http_retry",
                        extra={"status_code": resp.status_code, "attempt": attempt + 1},
                    )
                    self._sleep_fn(self._backoff_s(attempt))
                    continue

                raise ResendEmailError(
                    f"Resend email delivery failed with HTTP {resp.status_code}.",
                    status_code=resp.status_code,
                )
