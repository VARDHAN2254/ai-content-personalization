"""Offline pure-unit tests for Phase 3 auth security helpers and settings guards."""

import base64
import hashlib
import logging
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.auth.email_sender import InMemoryEmailSender
from app.auth.security import (
    canonicalize_email,
    compute_otp_hmac,
    constant_time_equals,
    decode_cursor,
    encode_cursor,
    extract_client_ip,
    generate_opaque_token,
    generate_otp_code,
    generate_pkce_pair,
)
from app.core.config import Settings


def test_canonicalize_email_normalizes_nfkc_whitespace_and_case() -> None:
    assert canonicalize_email("  Alice.Smith@Example.COM \t") == "alice.smith@example.com"
    assert canonicalize_email("Ａlice@example.com") == "alice@example.com"


def test_otp_code_and_hmac_key_rotation_binding() -> None:
    code = generate_otp_code(6)
    assert len(code) == 6
    assert code.isdigit()

    mac_k1 = compute_otp_hmac(key="pepper-1", email="a@example.com", purpose="login", code="123456")
    mac_k2 = compute_otp_hmac(key="pepper-2", email="a@example.com", purpose="login", code="123456")
    mac_other_purpose = compute_otp_hmac(
        key="pepper-1", email="a@example.com", purpose="account_recovery", code="123456"
    )
    assert not constant_time_equals(mac_k1, mac_k2)
    assert not constant_time_equals(mac_k1, mac_other_purpose)
    assert constant_time_equals(
        mac_k1,
        compute_otp_hmac(key="pepper-1", email="a@example.com", purpose="login", code="123456"),
    )


def test_pkce_pair_is_valid_s256() -> None:
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected


def test_opaque_tokens_are_unique_and_high_entropy() -> None:
    t1 = generate_opaque_token(32)
    t2 = generate_opaque_token(32)
    assert t1 != t2
    assert len(t1) >= 43


def test_extract_client_ip_rejects_spoofed_xff_from_untrusted_peer() -> None:
    # Untrusted peer sending spoofed X-Forwarded-For must be ignored.
    ip = extract_client_ip(
        peer_ip="203.0.113.10",
        x_forwarded_for="198.51.100.7, 10.0.0.1",
        trusted_cidrs=["10.0.0.0/8"],
    )
    assert ip == "203.0.113.10"

    # Trusted proxy peer extracts right-most non-trusted client IP.
    trusted_ip = extract_client_ip(
        peer_ip="10.1.2.3",
        x_forwarded_for="198.51.100.7, 10.0.0.5",
        trusted_cidrs=["10.0.0.0/8"],
    )
    assert trusted_ip == "198.51.100.7"


def test_cursor_roundtrip_and_tamper_rejection() -> None:
    now = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)
    item_id = uuid4()
    token = encode_cursor(created_at=now, item_id=item_id)
    decoded_ts, decoded_id = decode_cursor(token)
    assert decoded_ts == now
    assert decoded_id == item_id

    with pytest.raises(ValueError):
        decode_cursor("not-valid-base64!!!")


def test_in_memory_email_sender_never_logs_otp_code(caplog: pytest.LogCaptureFixture) -> None:
    sender = InMemoryEmailSender()
    sample_otp = generate_otp_code(6)
    with caplog.at_level(logging.DEBUG):
        sender.send_otp(
            to_email="user@example.com", purpose="login", code=sample_otp, ttl_minutes=10
        )
    assert len(sender.sent) == 1
    assert sample_otp not in caplog.text


def test_non_dev_settings_enforce_host_cookies_secure_and_hmac_key_ring() -> None:
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(
            app_env="production",
            app_debug=False,
            cookie_secure=False,
            session_cookie_name="__Host-session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="mailpit",
            otp_active_hmac_key_id="k1",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )

    with pytest.raises(ValueError, match="__Host-"):
        Settings(
            app_env="staging",
            app_debug=False,
            cookie_secure=True,
            session_cookie_name="dev_session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="mailpit",
            otp_active_hmac_key_id="k1",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )

    with pytest.raises(ValueError, match="EMAIL_PROVIDER"):
        Settings(
            app_env="production",
            app_debug=False,
            cookie_secure=True,
            session_cookie_name="__Host-session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="memory",
            otp_active_hmac_key_id="k1",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )

    with pytest.raises(ValueError, match="OTP_ACTIVE_HMAC_KEY_ID"):
        Settings(
            app_env="production",
            app_debug=False,
            cookie_secure=True,
            session_cookie_name="__Host-session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="mailpit",
            otp_active_hmac_key_id="missing_key",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )

    valid = Settings(
        app_env="production",
        app_debug=False,
        cookie_secure=True,
        session_cookie_name="__Host-session",
        csrf_cookie_name="__Host-csrf",
        oidc_flow_cookie_name="__Host-oidc_flow",
        email_provider="mailpit",
        otp_active_hmac_key_id="k1",
        otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
    )
    assert valid.cookie_secure is True
