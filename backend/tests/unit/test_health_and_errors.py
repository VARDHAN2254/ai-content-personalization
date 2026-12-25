"""Unit tests for BACK-03 health endpoints, security headers, settings, and error envelope."""

import pytest
from fastapi.testclient import TestClient

from app.api.health import get_db_health_check
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import redact_value
from app.main import create_app


def _make_client(db_ok: bool = True) -> TestClient:
    settings = Settings(app_env="test", cors_allowed_origins="http://localhost:5173")
    app = create_app(settings=settings)
    app.dependency_overrides[get_db_health_check] = lambda: (lambda: db_ok)
    return TestClient(app, raise_server_exceptions=False)


def test_health_live_returns_canonical_ok_and_security_headers() -> None:
    client = _make_client()
    resp = client.get("/api/v1/health/live")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "timestamp" in body
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Request-ID"].startswith("req_")


def test_health_ready_returns_503_when_db_unavailable() -> None:
    client = _make_client(db_ok=False)
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "unavailable"
    assert resp.json()["checks"]["database"] == "unavailable"


def test_not_found_returns_standard_error_envelope() -> None:
    client = _make_client()
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    err = resp.json()["error"]
    assert err["code"] == "NOT_FOUND"
    assert err["request_id"].startswith("req_")
    assert isinstance(err["details"], list)


def test_app_error_handler_uses_canonical_envelope() -> None:
    settings = Settings(app_env="test")
    app = create_app(settings=settings)

    @app.get("/api/v1/test-error")
    async def boom() -> None:
        raise AppError(status_code=403, code="CSRF_INVALID", message="Invalid CSRF token.")

    resp = TestClient(app).get("/api/v1/test-error")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "CSRF_INVALID"


def test_production_settings_enforce_host_prefix_and_secure_cookies() -> None:
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(app_env="production", cookie_secure=False)
    with pytest.raises(ValueError, match="__Host-"):
        Settings(app_env="production", cookie_secure=True, session_cookie_name="dev_session")


def test_wildcard_cors_is_rejected() -> None:
    with pytest.raises(ValueError, match="Wildcard"):
        Settings(app_env="test", cors_allowed_origins="*")


def test_log_redaction_hides_sensitive_keys() -> None:
    assert redact_value("api_key", "secret123") == "[REDACTED]"
    assert redact_value("otp_code", "123456") == "[REDACTED]"
    assert redact_value("email", "user@example.com") == "[REDACTED]"
    assert redact_value("workflow_step", "validating") == "validating"
