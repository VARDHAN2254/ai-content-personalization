"""Cryptographic helpers for email normalization, tokens, OTP HMAC, proxy IP, and cursors."""

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import unicodedata
from datetime import datetime
from typing import Any
from uuid import UUID


def canonicalize_email(raw_email: str) -> str:
    """Canonical email strategy matching DB CHECK (email = lower(btrim(email)))."""
    return unicodedata.normalize("NFKC", raw_email).strip().lower()


def sha256_hex(value: str) -> str:
    """Return SHA-256 hex digest (used for 256-bit opaque session & CSRF tokens)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate CSPRNG URL-safe token (default 256 bits entropy)."""
    return secrets.token_urlsafe(nbytes)


def generate_otp_code(digits: int = 6) -> str:
    """Generate CSPRNG numeric OTP code (default 6 digits)."""
    upper = 10**digits
    return f"{secrets.randbelow(upper):0{digits}d}"


def compute_otp_hmac(*, key: str, email: str, purpose: str, code: str) -> str:
    """Compute HMAC-SHA256 digest bound to canonical email + purpose + code."""
    canonical = canonicalize_email(email)
    msg = f"{canonical}:{purpose}:{code}".encode()
    return hmac.new(key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    """Constant-time string comparison avoiding timing side channels."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def generate_pkce_pair() -> tuple[str, str]:
    """Generate PKCE verifier and S256 code_challenge."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def hash_ip(ip_address: str | None) -> str | None:
    """Hash client IP for privacy-minimized audit logs and rate limits."""
    if not ip_address:
        return None
    return sha256_hex(ip_address.strip())


def extract_client_ip(
    *, peer_ip: str | None, x_forwarded_for: str | None, trusted_cidrs: list[str]
) -> str:
    """Extract client IP, trusting X-Forwarded-For ONLY when peer IP is in trusted_cidrs."""
    if not peer_ip:
        return "unknown"
    if not x_forwarded_for or not trusted_cidrs:
        return peer_ip
    try:
        peer = ipaddress.ip_address(peer_ip)
        is_trusted = any(
            peer in ipaddress.ip_network(cidr, strict=False) for cidr in trusted_cidrs
        )
    except ValueError:
        return peer_ip
    if not is_trusted:
        return peer_ip
    parts = [part.strip() for part in x_forwarded_for.split(",") if part.strip()]
    return parts[0] if parts else peer_ip


def encode_cursor(*, created_at: datetime, item_id: UUID) -> str:
    """Encode opaque base64url cursor for deterministic (created_at DESC, id DESC) pagination."""
    raw = json.dumps({"ts": created_at.isoformat(), "id": str(item_id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).rstrip(b"=").decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """Decode opaque cursor; raises ValueError on malformed/tampered input."""
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        data: Any = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        ts = datetime.fromisoformat(str(data["ts"]))
        item_id = UUID(str(data["id"]))
        return ts, item_id
    except Exception as exc:
        raise ValueError("Invalid pagination cursor.") from exc
