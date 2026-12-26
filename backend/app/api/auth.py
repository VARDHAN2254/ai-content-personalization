"""Authentication, CSRF, Google OIDC, Email OTP, and session management endpoints."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth.cookies import (
    clear_csrf_cookie,
    clear_oidc_flow_cookie,
    clear_session_cookie,
    set_csrf_cookie,
    set_oidc_flow_cookie,
    set_session_cookie,
)
from app.auth.dependencies import (
    get_client_ip,
    get_current_session_and_user,
    get_email_sender,
    get_oidc_client,
    get_optional_session_and_user,
    verify_authenticated_csrf,
    verify_origin,
    verify_preauth_csrf,
)
from app.auth.email_sender import EmailSender
from app.auth.oidc import OidcClient
from app.auth.security import (
    constant_time_equals,
    decode_cursor,
    encode_cursor,
    generate_opaque_token,
    generate_pkce_pair,
    hash_ip,
)
from app.auth.service import GENERIC_OTP_MESSAGE, AuthService
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import SessionRecord, User
from app.repositories.auth_repo import AuthRepository
from app.schemas.auth import (
    AuthMeResponse,
    CsrfResponse,
    MessageResponse,
    OtpRequestPayload,
    OtpVerifyPayload,
    RevokeAllPayload,
    RevokeAllResponse,
    SessionPage,
    SessionSummary,
    UserSummary,
)

router = APIRouter(prefix="/auth", tags=["Auth"])


def _req_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "req_unknown"))


def _to_user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,  # type: ignore[arg-type]
        status=user.status,  # type: ignore[arg-type]
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at,
    )


@router.get("/csrf", response_model=CsrfResponse)
async def get_csrf_token(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    optional_auth: Annotated[
        tuple[SessionRecord, User] | None, Depends(get_optional_session_and_user)
    ],
) -> CsrfResponse:
    """Issue pre-auth double-submit token or rotate session-bound CSRF token when authenticated."""
    if optional_auth is not None:
        record, user = optional_auth
        service = AuthService(db=db, settings=settings, email_sender=email_sender)
        issued = service.rotate_session_for_csrf(
            record=record,
            user=user,
            user_agent=request.headers.get("User-Agent"),
            client_ip=get_client_ip(request, settings),
            request_id=_req_id(request),
        )
        set_session_cookie(response, token=issued.raw_session_token, settings=settings)
        set_csrf_cookie(
            response,
            token=issued.raw_csrf_token,
            settings=settings,
            max_age=settings.session_absolute_timeout_seconds,
        )
        return CsrfResponse(csrf_token=issued.raw_csrf_token)

    token = generate_opaque_token(32)
    set_csrf_cookie(
        response, token=token, settings=settings, max_age=settings.csrf_preauth_ttl_seconds
    )
    return CsrfResponse(csrf_token=token)


@router.get("/google/start")
async def google_oidc_start(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    oidc_client: Annotated[OidcClient, Depends(get_oidc_client)],
    optional_auth: Annotated[
        tuple[SessionRecord, User] | None, Depends(get_optional_session_and_user)
    ],
    intent: Annotated[Literal["login", "link"], Query()] = "login",
) -> RedirectResponse:
    """Start Google OIDC Authorization Code + PKCE (S256) flow."""
    link_user_id: UUID | None = None
    if intent == "link":
        verify_origin(request, settings)
        if optional_auth is None:
            raise AppError(
                status_code=401,
                code="UNAUTHENTICATED",
                message="Active session required to link Google account.",
            )
        link_user_id = optional_auth[1].id

    state = generate_opaque_token(24)
    nonce = generate_opaque_token(24)
    code_verifier, code_challenge = generate_pkce_pair()
    auth_url = await oidc_client.build_authorization_url(
        state=state,
        nonce=nonce,
        code_challenge=code_challenge,
        redirect_uri=settings.google_oidc_redirect_uri,
    )
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    flow_cookie = service.seal_oidc_flow_cookie(
        state=state,
        nonce=nonce,
        code_verifier=code_verifier,
        intent=intent,
        link_user_id=link_user_id,
    )
    redirect = RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    set_oidc_flow_cookie(redirect, value=flow_cookie, settings=settings)
    return redirect


@router.get("/google/callback")
async def google_oidc_callback(
    request: Request,
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    oidc_client: Annotated[OidcClient, Depends(get_oidc_client)],
    optional_auth: Annotated[
        tuple[SessionRecord, User] | None, Depends(get_optional_session_and_user)
    ],
) -> RedirectResponse:
    """Verify OIDC state/nonce/PKCE, prevent email-only auto-linking, rotate session & redirect."""
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    flow = service.unseal_oidc_flow_cookie(request.cookies.get(settings.oidc_flow_cookie_name))
    expected_state = str(flow.get("state", ""))
    if not expected_state or not constant_time_equals(state, expected_state):
        raise AppError(
            status_code=401, code="OIDC_STATE_INVALID", message="Invalid OIDC state parameter."
        )

    try:
        identity = await oidc_client.exchange_code_and_verify(
            code=code,
            code_verifier=str(flow.get("verifier", "")),
            expected_nonce=str(flow.get("nonce", "")),
            redirect_uri=settings.google_oidc_redirect_uri,
        )
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            status_code=401,
            code="OIDC_STATE_INVALID",
            message="Google sign-in verification failed.",
        ) from exc

    cur_session, cur_user = optional_auth if optional_auth else (None, None)
    try:
        _, issued = service.complete_oidc_login(
            identity=identity,
            intent=str(flow.get("intent", "login")),
            current_user=cur_user,
            current_session=cur_session,
            link_user_id=flow.get("link_user_id"),
            user_agent=request.headers.get("User-Agent"),
            client_ip=get_client_ip(request, settings),
            request_id=_req_id(request),
        )
    except AppError as exc:
        if exc.code == "ACCOUNT_LINK_REQUIRED":
            err_qs = urlencode({"error": "account_link_required"})
            redirect = RedirectResponse(
                url=f"{settings.frontend_origin}/login?{err_qs}",
                status_code=status.HTTP_302_FOUND,
            )
            clear_oidc_flow_cookie(redirect, settings=settings)
            return redirect
        raise

    redirect = RedirectResponse(
        url=f"{settings.frontend_origin}/dashboard",
        status_code=status.HTTP_302_FOUND,
    )
    clear_oidc_flow_cookie(redirect, settings=settings)
    set_session_cookie(redirect, token=issued.raw_session_token, settings=settings)
    set_csrf_cookie(
        redirect,
        token=issued.raw_csrf_token,
        settings=settings,
        max_age=settings.session_absolute_timeout_seconds,
    )
    return redirect


@router.post(
    "/otp/request",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_preauth_csrf)],
)
async def request_email_otp(
    request: Request,
    payload: OtpRequestPayload,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> MessageResponse:
    """Request Email OTP with generic 202 response preventing account enumeration."""
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    service.request_email_otp(
        email=str(payload.email),
        purpose=payload.purpose,
        client_ip=get_client_ip(request, settings),
        user_agent=request.headers.get("User-Agent"),
        request_id=_req_id(request),
    )
    return MessageResponse(message=GENERIC_OTP_MESSAGE)


@router.post(
    "/otp/verify",
    response_model=AuthMeResponse,
    dependencies=[Depends(verify_preauth_csrf)],
)
async def verify_email_otp(
    request: Request,
    response: Response,
    payload: OtpVerifyPayload,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    optional_auth: Annotated[
        tuple[SessionRecord, User] | None, Depends(get_optional_session_and_user)
    ],
) -> AuthMeResponse:
    """Verify OTP, rotate HttpOnly session cookie, and return user summary (no token in JSON)."""
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    cur_session = optional_auth[0] if optional_auth else None
    user, issued = service.verify_email_otp(
        email=str(payload.email),
        code=payload.code,
        purpose=payload.purpose,
        client_ip=get_client_ip(request, settings),
        user_agent=request.headers.get("User-Agent"),
        request_id=_req_id(request),
        current_session=cur_session,
    )
    set_session_cookie(response, token=issued.raw_session_token, settings=settings)
    set_csrf_cookie(
        response,
        token=issued.raw_csrf_token,
        settings=settings,
        max_age=settings.session_absolute_timeout_seconds,
    )
    repo = AuthRepository(db)
    return AuthMeResponse(
        user=_to_user_summary(user),
        linked_providers=repo.list_linked_providers(user.id),
    )


@router.get("/me", response_model=AuthMeResponse)
async def auth_me(
    request: Request,
    response: Response,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(get_current_session_and_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> AuthMeResponse:
    """Return current authenticated user; performs periodic 12h session rotation if due."""
    record, user = session_and_user
    service = AuthService(db=db, settings=settings, email_sender=email_sender)
    if service.should_rotate_session(record):
        issued = service.rotate_session_for_csrf(
            record=record,
            user=user,
            user_agent=request.headers.get("User-Agent"),
            client_ip=get_client_ip(request, settings),
            request_id=_req_id(request),
        )
        set_session_cookie(response, token=issued.raw_session_token, settings=settings)
        set_csrf_cookie(
            response,
            token=issued.raw_csrf_token,
            settings=settings,
            max_age=settings.session_absolute_timeout_seconds,
        )
    repo = AuthRepository(db)
    return AuthMeResponse(
        user=_to_user_summary(user),
        linked_providers=repo.list_linked_providers(user.id),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(verify_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Revoke current server-side session and clear session/CSRF cookies."""
    record, user = session_and_user
    repo = AuthRepository(db)
    repo.revoke_session_by_id(session_id=record.id, user_id=user.id, now=datetime.now(UTC))
    repo.write_audit_log(
        event_type="auth.logout",
        outcome="success",
        actor_user_id=user.id,
        target_user_id=user.id,
        request_id=_req_id(request),
        ip_hash=hash_ip(get_client_ip(request, settings)),
        user_agent=request.headers.get("User-Agent"),
    )
    db.commit()
    clear_session_cookie(response, settings=settings)
    clear_csrf_cookie(response, settings=settings)


@router.get("/sessions", response_model=SessionPage)
async def list_sessions(
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(get_current_session_and_user)],
    db: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> SessionPage:
    """List current user's active sessions using non-secret public session_handle_id."""
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    record, user = session_and_user
    repo = AuthRepository(db)
    rows = repo.list_active_sessions(
        user_id=user.id, now=datetime.now(UTC), limit=limit, cursor=decoded
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    items = [
        SessionSummary(
            session_handle_id=r.id,
            is_current=(r.id == record.id),
            user_agent_summary=r.user_agent[:120] if r.user_agent else None,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            idle_expires_at=r.idle_expires_at,
            absolute_expires_at=r.absolute_expires_at,
        )
        for r in page_rows
    ]
    return SessionPage(items=items, next_cursor=next_cursor, has_more=has_more, limit=limit)


@router.delete("/sessions/{session_handle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    request: Request,
    response: Response,
    session_handle_id: UUID,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(verify_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Revoke one owned session by non-secret public handle UUID (404 on mismatch)."""
    record, user = session_and_user
    repo = AuthRepository(db)
    revoked = repo.revoke_session_by_id(
        session_id=session_handle_id, user_id=user.id, now=datetime.now(UTC)
    )
    if not revoked:
        raise AppError(status_code=404, code="NOT_FOUND", message="Session not found.")
    repo.write_audit_log(
        event_type="auth.session.revoked",
        outcome="success",
        actor_user_id=user.id,
        target_user_id=user.id,
        request_id=_req_id(request),
        ip_hash=hash_ip(get_client_ip(request, settings)),
        user_agent=request.headers.get("User-Agent"),
        metadata={"session_handle_id": str(session_handle_id)},
    )
    db.commit()
    if session_handle_id == record.id:
        clear_session_cookie(response, settings=settings)
        clear_csrf_cookie(response, settings=settings)


@router.post("/sessions/revoke-all", response_model=RevokeAllResponse)
async def revoke_all_sessions(
    request: Request,
    response: Response,
    payload: RevokeAllPayload,
    session_and_user: Annotated[tuple[SessionRecord, User], Depends(verify_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RevokeAllResponse:
    """Revoke all active sessions for current user (optionally keeping current)."""
    record, user = session_and_user
    repo = AuthRepository(db)
    count = repo.revoke_all_user_sessions(
        user_id=user.id,
        now=datetime.now(UTC),
        keep_session_id=record.id if payload.keep_current else None,
    )
    repo.write_audit_log(
        event_type="auth.session.revoke_all",
        outcome="success",
        actor_user_id=user.id,
        target_user_id=user.id,
        request_id=_req_id(request),
        ip_hash=hash_ip(get_client_ip(request, settings)),
        user_agent=request.headers.get("User-Agent"),
        metadata={"keep_current": payload.keep_current, "revoked_count": count},
    )
    db.commit()
    if not payload.keep_current:
        clear_session_cookie(response, settings=settings)
        clear_csrf_cookie(response, settings=settings)
    return RevokeAllResponse(revoked_count=count)
