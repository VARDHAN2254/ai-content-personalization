"""Provider-agnostic EmailSender interface and offline/dev adapters (DEC-05 pending)."""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol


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
    """Local SMTP adapter (e.g., Mailpit) for development without real API keys."""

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
