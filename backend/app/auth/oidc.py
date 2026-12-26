"""Google OIDC client built on Authlib + joserfc (Authorization Code + PKCE S256)."""

from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client
from joserfc import jwt as jose_jwt
from joserfc.jwk import KeySet

from app.core.config import Settings

_ALLOWED_ID_TOKEN_ALGS = ("RS256",)


@dataclass(frozen=True)
class OidcIdentity:
    """Verified identity claims returned by Google OIDC."""

    subject: str
    email: str
    email_verified: bool
    display_name: str
    nonce: str | None


class OidcClient(Protocol):
    """Protocol allowing offline test doubles without network access."""

    async def build_authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str: ...

    async def exchange_code_and_verify(
        self, *, code: str, code_verifier: str, expected_nonce: str, redirect_uri: str
    ) -> OidcIdentity: ...


class AuthlibGoogleOidcClient:
    """Production Google OIDC adapter using Authlib and joserfc claim verification."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def _fetch_discovery(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(self._settings.google_oidc_discovery_url)
            resp.raise_for_status()
            data: Any = resp.json()
            if not isinstance(data, dict):
                raise RuntimeError("Invalid OIDC discovery document.")
            return data

    async def build_authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        if redirect_uri not in self._settings.allowed_redirect_uris:
            raise ValueError("OIDC redirect URI is not allowlisted.")
        discovery = await self._fetch_discovery()
        async with AsyncOAuth2Client(
            client_id=self._settings.google_oidc_client_id,
            client_secret=self._settings.google_oidc_client_secret,
            redirect_uri=redirect_uri,
            scope="openid email profile",
        ) as client:
            url, _ = client.create_authorization_url(
                str(discovery["authorization_endpoint"]),
                state=state,
                nonce=nonce,
                code_challenge=code_challenge,
                code_challenge_method="S256",
            )
            return str(url)

    async def exchange_code_and_verify(
        self, *, code: str, code_verifier: str, expected_nonce: str, redirect_uri: str
    ) -> OidcIdentity:
        if redirect_uri not in self._settings.allowed_redirect_uris:
            raise ValueError("OIDC redirect URI is not allowlisted.")
        discovery = await self._fetch_discovery()
        async with AsyncOAuth2Client(
            client_id=self._settings.google_oidc_client_id,
            client_secret=self._settings.google_oidc_client_secret,
            redirect_uri=redirect_uri,
        ) as client:
            token = await client.fetch_token(
                str(discovery["token_endpoint"]),
                code=code,
                code_verifier=code_verifier,
            )
        id_token = str(token.get("id_token", ""))
        if not id_token:
            raise ValueError("OIDC response missing id_token.")

        async with httpx.AsyncClient(timeout=10.0) as http:
            jwks_resp = await http.get(str(discovery["jwks_uri"]))
            jwks_resp.raise_for_status()
            key_set = KeySet.import_key_set(jwks_resp.json())

        decoded = jose_jwt.decode(id_token, key_set, algorithms=_ALLOWED_ID_TOKEN_ALGS)
        expected_issuer = str(discovery.get("issuer", ""))
        client_id = self._settings.google_oidc_client_id
        registry = jose_jwt.JWTClaimsRegistry(
            leeway=60,
            iss={"essential": True, "value": expected_issuer},
            aud={"essential": True, "value": client_id},
            nonce={"essential": True, "value": expected_nonce},
            sub={"essential": True},
        )
        registry.validate(decoded.claims)

        claims = decoded.claims
        sub = str(claims.get("sub", "")).strip()
        email = str(claims.get("email", "")).strip()
        if not sub or not email:
            raise ValueError("OIDC token missing required subject or email.")
        display_name = str(claims.get("name") or email.split("@", 1)[0])[:120]
        nonce_claim = claims.get("nonce")
        return OidcIdentity(
            subject=sub,
            email=email,
            email_verified=bool(claims.get("email_verified", False)),
            display_name=display_name,
            nonce=nonce_claim if isinstance(nonce_claim, str) else None,
        )
