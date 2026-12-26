"""Cookie helpers enforcing __Host- Path=/ Secure SameSite=Lax rules in non-dev envs."""

from fastapi import Response

from app.core.config import Settings


def set_session_cookie(response: Response, *, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_absolute_timeout_seconds,
    )


def clear_session_cookie(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def set_csrf_cookie(response: Response, *, token: str, settings: Settings, max_age: int) -> None:
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=max_age,
    )


def clear_csrf_cookie(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        samesite="lax",
    )


def set_oidc_flow_cookie(response: Response, *, value: str, settings: Settings) -> None:
    # RFC 6265bis: __Host- prefix cookies MUST use Path=/ and NO Domain attribute.
    response.set_cookie(
        key=settings.oidc_flow_cookie_name,
        value=value,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.oidc_flow_ttl_seconds,
    )


def clear_oidc_flow_cookie(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.oidc_flow_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
