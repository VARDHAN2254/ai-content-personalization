"""FastAPI dependencies for auth, session validation, CSRF checks, RBAC, and email/OIDC DI."""

from typing import Annotated
from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth.email_sender import (
    EmailSender,
    InMemoryEmailSender,
    MailpitEmailSender,
    ResendEmailSender,
)
from app.auth.oidc import AuthlibGoogleOidcClient, OidcClient
from app.auth.security import constant_time_equals, extract_client_ip, hash_ip, sha256_hex
from app.auth.service import AuthService
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import SessionRecord, User
from app.repositories.auth_repo import AuthRepository

_DEV_IN_MEMORY_SENDER = InMemoryEmailSender()


def get_email_sender(
    settings: Annotated[Settings, Depends(get_settings)],
) -> EmailSender:
    if settings.email_provider in {"memory", "stub"}:
        return _DEV_IN_MEMORY_SENDER
    if settings.email_provider == "resend":
        return ResendEmailSender(
            api_key=settings.resend_api_key,
            from_address=settings.email_from_address,
        )
    return MailpitEmailSender(
        host=settings.smtp_host,
        port=settings.smtp_port,
        from_address=settings.email_from_address,
    )


def get_oidc_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> OidcClient:
    return AuthlibGoogleOidcClient(settings)


def get_client_ip(request: Request, settings: Settings) -> str:
    peer = request.client.host if request.client else None
    return extract_client_ip(
        peer_ip=peer,
        x_forwarded_for=request.headers.get("X-Forwarded-For"),
        trusted_cidrs=settings.trusted_proxy_cidrs_list,
    )


def verify_origin(request: Request, settings: Settings) -> None:
    """Enforce exact Origin allowlist on mutating requests (Referer fallback if Origin absent)."""
    allowed = set(settings.cors_origins_list)
    origin = request.headers.get("Origin", "").strip()
    if origin:
        if origin not in allowed:
            raise AppError(status_code=403, code="CSRF_INVALID", message="Origin not allowed.")
        return
    referer = request.headers.get("Referer", "").strip()
    if referer:
        parsed = urlparse(referer)
        ref_origin = f"{parsed.scheme}://{parsed.netloc}"
        if ref_origin in allowed:
            return
        raise AppError(status_code=403, code="CSRF_INVALID", message="Referer not allowed.")
    if settings.app_env in {"staging", "production"}:
        raise AppError(status_code=403, code="CSRF_INVALID", message="Missing Origin header.")


def verify_preauth_csrf(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Pre-auth double-submit CSRF cookie + X-CSRF-Token + Origin check for OTP endpoints."""
    verify_origin(request, settings)
    cookie_token = request.cookies.get(settings.csrf_cookie_name, "").strip()
    header_token = request.headers.get("X-CSRF-Token", "").strip()
    if not cookie_token or not header_token or not constant_time_equals(cookie_token, header_token):
        raise AppError(status_code=403, code="CSRF_INVALID", message="Invalid CSRF token.")


def get_current_session_and_user(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> tuple[SessionRecord, User]:
    raw_token = request.cookies.get(settings.session_cookie_name, "").strip()
    if not raw_token:
        raise AppError(status_code=401, code="UNAUTHENTICATED", message="Authentication required.")
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    return service.validate_session(raw_token)


def get_optional_session_and_user(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> tuple[SessionRecord, User] | None:
    raw_token = request.cookies.get(settings.session_cookie_name, "").strip()
    if not raw_token:
        return None
    try:
        service = AuthService(db=db, settings=settings, email_sender=email_sender)
        return service.validate_session(raw_token)
    except AppError:
        return None


def verify_authenticated_csrf(
    request: Request,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(get_current_session_and_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> tuple[SessionRecord, User]:
    """Session-bound CSRF verification against sessions.csrf_token_hash + Origin check."""
    verify_origin(request, settings)
    record, user = session_and_user
    header_token = request.headers.get("X-CSRF-Token", "").strip()
    if not header_token or not constant_time_equals(
        sha256_hex(header_token), record.csrf_token_hash
    ):
        raise AppError(status_code=403, code="CSRF_INVALID", message="Invalid CSRF token.")
    return record, user


def require_verified_user(
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(get_current_session_and_user)],
) -> User:
    _, user = session_and_user
    if user.email_verified_at is None:
        raise AppError(
            status_code=403,
            code="EMAIL_NOT_VERIFIED",
            message="Email verification is required.",
        )
    return user


def require_verified_user_csrf(
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(verify_authenticated_csrf)],
) -> User:
    _, user = session_and_user
    if user.email_verified_at is None:
        raise AppError(
            status_code=403,
            code="EMAIL_NOT_VERIFIED",
            message="Email verification is required.",
        )
    return user


def require_admin(
    request: Request,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(get_current_session_and_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    _, user = session_and_user
    if user.role != "admin":
        repo = AuthRepository(db)
        repo.write_audit_log(
            event_type="authz.admin_denied",
            outcome="denied",
            actor_user_id=user.id,
            request_id=str(getattr(request.state, "request_id", "req_unknown")),
            ip_hash=hash_ip(get_client_ip(request, settings)),
            user_agent=request.headers.get("User-Agent"),
        )
        db.commit()
        raise AppError(status_code=403, code="FORBIDDEN", message="Administrator access required.")
    return user


def require_admin_csrf(
    request: Request,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(verify_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    return require_admin(request, session_and_user, db, settings)
