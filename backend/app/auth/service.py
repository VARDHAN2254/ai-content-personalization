"""Core authentication service: sessions, rotation, CSRF, OTP, Google OIDC, and audit logging."""

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.auth.email_sender import EmailSender
from app.auth.oidc import OidcIdentity
from app.auth.rate_limit import PostgresRateLimiter
from app.auth.security import (
    canonicalize_email,
    compute_otp_hmac,
    constant_time_equals,
    generate_opaque_token,
    generate_otp_code,
    hash_ip,
    sha256_hex,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.models.entities import SessionRecord, User
from app.repositories.auth_repo import AuthRepository

GENERIC_OTP_MESSAGE = "If eligible, a verification code has been sent."


@dataclass(frozen=True)
class IssuedSession:
    """Internal result carrying raw cookie tokens — NEVER serialize raw tokens into JSON."""

    session: SessionRecord
    raw_session_token: str
    raw_csrf_token: str


def _sign_payload(data: dict[str, Any], secret: str) -> str:
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_payload(cookie_value: str, secret: str) -> dict[str, Any] | None:
    if "." not in cookie_value:
        return None
    b64, sig = cookie_value.rsplit(".", 1)
    expected = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not constant_time_equals(sig, expected):
        return None
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        parsed: Any = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


class AuthService:
    """Implements Phase 3 auth/session/OTP/OIDC/audit rules with atomic DB persistence."""

    def __init__(
        self,
        *,
        db: Session,
        settings: Settings,
        email_sender: EmailSender,
    ) -> None:
        self._db = db
        self._settings = settings
        self._repo = AuthRepository(db)
        self._limiter = PostgresRateLimiter(db)
        self._email_sender = email_sender

    def _active_pepper(self) -> tuple[str, str]:
        keys = self._settings.otp_hmac_keys
        key_id = self._settings.otp_active_hmac_key_id
        pepper = keys.get(key_id)
        if pepper:
            return key_id, pepper
        if self._settings.app_env in {"development", "test"}:
            return "dev_k1", "dev-only-insecure-pepper-do-not-use-in-prod"
        raise AppError(
            status_code=500,
            code="INTERNAL_ERROR",
            message="OTP signing key is not configured.",
        )

    def _resolve_pepper(self, key_id: str) -> str | None:
        keys = self._settings.otp_hmac_keys
        if key_id in keys:
            return keys[key_id]
        if self._settings.app_env in {"development", "test"} and key_id == "dev_k1":
            return "dev-only-insecure-pepper-do-not-use-in-prod"
        return None

    def _flow_signing_secret(self) -> str:
        _, pepper = self._active_pepper()
        return sha256_hex(f"oidc-flow:{pepper}")

    # --- Session Lifecycle ---
    def issue_session(
        self,
        *,
        user: User,
        user_agent: str | None,
        client_ip: str | None,
        revoke_session: SessionRecord | None = None,
    ) -> IssuedSession:
        now = datetime.now(UTC)
        if revoke_session is not None and revoke_session.revoked_at is None:
            revoke_session.revoked_at = now
        raw_session_token = generate_opaque_token(32)
        raw_csrf_token = generate_opaque_token(32)
        session = self._repo.create_session(
            user_id=user.id,
            token_hash=sha256_hex(raw_session_token),
            csrf_token_hash=sha256_hex(raw_csrf_token),
            idle_expires_at=now + timedelta(seconds=self._settings.session_idle_timeout_seconds),
            absolute_expires_at=now
            + timedelta(seconds=self._settings.session_absolute_timeout_seconds),
            user_agent=user_agent,
            ip_hash=hash_ip(client_ip),
        )
        return IssuedSession(
            session=session,
            raw_session_token=raw_session_token,
            raw_csrf_token=raw_csrf_token,
        )

    def validate_session(self, raw_session_token: str) -> tuple[SessionRecord, User]:
        now = datetime.now(UTC)
        record = self._repo.get_session_by_token_hash(sha256_hex(raw_session_token))
        if record is None or record.revoked_at is not None:
            raise AppError(
                status_code=401, code="UNAUTHENTICATED", message="Authentication required."
            )
        if record.idle_expires_at <= now or record.absolute_expires_at <= now:
            raise AppError(status_code=401, code="SESSION_EXPIRED", message="Session has expired.")
        user = self._repo.get_user_by_id(record.user_id)
        if user is None:
            raise AppError(
                status_code=401, code="UNAUTHENTICATED", message="Authentication required."
            )
        if user.status == "suspended":
            raise AppError(
                status_code=403, code="ACCOUNT_SUSPENDED", message="Account is suspended."
            )
        # Throttled sliding idle update (avoid DB write on every request).
        if (now - record.last_seen_at).total_seconds() >= 300:
            record.last_seen_at = now
            record.idle_expires_at = min(
                now + timedelta(seconds=self._settings.session_idle_timeout_seconds),
                record.absolute_expires_at,
            )
            self._db.commit()
        return record, user

    def should_rotate_session(self, record: SessionRecord) -> bool:
        now = datetime.now(UTC)
        return (now - record.created_at).total_seconds() >= self._settings.session_rotation_seconds

    def rotate_session_for_csrf(
        self,
        *,
        record: SessionRecord,
        user: User,
        user_agent: str | None,
        client_ip: str | None,
        request_id: str | None,
    ) -> IssuedSession:
        issued = self.issue_session(
            user=user, user_agent=user_agent, client_ip=client_ip, revoke_session=record
        )
        self._repo.write_audit_log(
            event_type="auth.session.rotated",
            outcome="success",
            actor_user_id=user.id,
            target_user_id=user.id,
            request_id=request_id,
            ip_hash=hash_ip(client_ip),
            user_agent=user_agent,
        )
        self._db.commit()
        return issued

    # --- Email OTP ---
    def request_email_otp(
        self,
        *,
        email: str,
        purpose: str,
        client_ip: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        canonical = canonicalize_email(email)
        ip_h = hash_ip(client_ip)

        # Cross-worker PostgreSQL rate limits (DEC-16 Option A).
        if not self._limiter.hit(
            bucket_key=f"otp_req_ip:{ip_h or 'unknown'}",
            limit=self._settings.otp_ip_request_limit_15m,
            window_seconds=900,
        ):
            self._repo.write_audit_log(
                event_type="auth.otp.request_rate_limited_ip",
                outcome="denied",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose},
            )
            self._db.commit()
            raise AppError(
                status_code=429,
                code="RATE_LIMITED",
                message="Too many verification requests. Please try again later.",
            )

        # Per-email caps & cooldown ALWAYS return generic 202 (no enumeration!).
        email_h = sha256_hex(canonical)
        hourly_ok = self._limiter.hit(
            bucket_key=f"otp_req_em_h:{email_h}:{purpose}",
            limit=self._settings.otp_email_limit_hourly,
            window_seconds=3600,
        )
        daily_ok = self._limiter.hit(
            bucket_key=f"otp_req_em_d:{email_h}:{purpose}",
            limit=self._settings.otp_email_limit_daily,
            window_seconds=86400,
        )
        if not (hourly_ok and daily_ok):
            self._repo.write_audit_log(
                event_type="auth.otp.request_throttled_email",
                outcome="denied",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose},
            )
            self._db.commit()
            return

        now = datetime.now(UTC)
        latest = self._repo.get_latest_otp_challenge(email=canonical, purpose=purpose)
        if latest is not None and (now - latest.created_at).total_seconds() < (
            self._settings.otp_resend_cooldown_seconds
        ):
            self._repo.write_audit_log(
                event_type="auth.otp.request_cooldown",
                outcome="denied",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose},
            )
            self._db.commit()
            return

        # Account recovery / email_verification silently no-op if user absent (no enumeration).
        existing_user = self._repo.get_user_by_email(canonical)
        if purpose in {"email_verification", "account_recovery"} and existing_user is None:
            self._db.commit()
            return

        key_id, pepper = self._active_pepper()
        code = generate_otp_code(6)
        code_hmac = compute_otp_hmac(key=pepper, email=canonical, purpose=purpose, code=code)

        # Atomically supersede any prior active challenge for (email, purpose).
        self._repo.invalidate_active_otp_challenges(
            email=canonical, purpose=purpose, reason="superseded", now=now
        )
        self._repo.create_otp_challenge(
            email=canonical,
            purpose=purpose,
            hmac_key_id=key_id,
            code_hmac=code_hmac,
            max_attempts=self._settings.otp_max_attempts,
            expires_at=now + timedelta(seconds=self._settings.otp_ttl_seconds),
            request_ip_hash=ip_h,
        )
        self._repo.write_audit_log(
            event_type="auth.otp.requested",
            outcome="success",
            actor_user_id=existing_user.id if existing_user else None,
            request_id=request_id,
            ip_hash=ip_h,
            user_agent=user_agent,
            metadata={"purpose": purpose, "hmac_key_id": key_id},
        )
        self._db.commit()

        # Deliver via EmailSender interface (NEVER logs live OTP code).
        self._email_sender.send_otp(
            to_email=canonical,
            purpose=purpose,
            code=code,
            ttl_minutes=max(1, self._settings.otp_ttl_seconds // 60),
        )

    def verify_email_otp(
        self,
        *,
        email: str,
        code: str,
        purpose: str,
        client_ip: str | None,
        user_agent: str | None,
        request_id: str | None,
        current_session: SessionRecord | None = None,
    ) -> tuple[User, IssuedSession]:
        canonical = canonicalize_email(email)
        ip_h = hash_ip(client_ip)
        now = datetime.now(UTC)

        if not self._limiter.hit(
            bucket_key=f"otp_ver_ip:{ip_h or 'unknown'}",
            limit=self._settings.otp_ip_verify_limit_15m,
            window_seconds=900,
        ):
            self._repo.write_audit_log(
                event_type="auth.otp.verify_rate_limited_ip",
                outcome="denied",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose},
            )
            self._db.commit()
            raise AppError(
                status_code=429,
                code="RATE_LIMITED",
                message="Too many verification attempts. Please try again later.",
            )

        challenge = self._repo.get_active_otp_for_update(email=canonical, purpose=purpose)
        if (
            challenge is None
            or challenge.expires_at <= now
            or challenge.attempts >= challenge.max_attempts
        ):
            self._repo.write_audit_log(
                event_type="auth.otp.verify_failed",
                outcome="failure",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose, "reason": "no_active_or_expired"},
            )
            self._db.commit()
            raise AppError(
                status_code=401, code="INVALID_OTP", message="Invalid or expired verification code."
            )

        pepper = self._resolve_pepper(challenge.hmac_key_id)
        if pepper is None:
            self._repo.write_audit_log(
                event_type="auth.otp.verify_failed",
                outcome="failure",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose, "reason": "unknown_hmac_key_id"},
            )
            self._db.commit()
            raise AppError(
                status_code=401, code="INVALID_OTP", message="Invalid or expired verification code."
            )

        candidate_hmac = compute_otp_hmac(key=pepper, email=canonical, purpose=purpose, code=code)
        if not constant_time_equals(candidate_hmac, challenge.code_hmac):
            self._repo.record_failed_otp_attempt(challenge_id=challenge.id, now=now)
            self._repo.write_audit_log(
                event_type="auth.otp.verify_failed",
                outcome="failure",
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
                metadata={"purpose": purpose, "reason": "mismatch"},
            )
            self._db.commit()
            raise AppError(
                status_code=401, code="INVALID_OTP", message="Invalid or expired verification code."
            )

        consumed = self._repo.atomic_consume_otp(challenge_id=challenge.id, now=now)
        if not consumed:
            self._db.commit()
            raise AppError(
                status_code=401, code="INVALID_OTP", message="Invalid or expired verification code."
            )

        user = self._repo.get_user_by_email(canonical)
        existing_acct = self._repo.get_auth_account(
            provider="email_otp", provider_subject=canonical
        )

        if user is None:
            user = self._repo.create_user(
                email=canonical,
                display_name=canonical.split("@", 1)[0],
                email_verified_at=now,
                status="active",
            )
            self._repo.create_auth_account(
                user_id=user.id, provider="email_otp", provider_subject=canonical
            )
        else:
            if user.status == "suspended":
                self._repo.write_audit_log(
                    event_type="auth.otp.verify_denied_suspended",
                    outcome="denied",
                    actor_user_id=user.id,
                    request_id=request_id,
                    ip_hash=ip_h,
                    user_agent=user_agent,
                )
                self._db.commit()
                raise AppError(
                    status_code=403, code="ACCOUNT_SUSPENDED", message="Account is suspended."
                )
            # Check silent cross-provider link refusal before mutating user verification state.
            if existing_acct is None and purpose == "login":
                # Do NOT auto-link email_otp onto a google_oidc-only user without explicit linking.
                self._repo.write_audit_log(
                    event_type="auth.otp.link_required",
                    outcome="denied",
                    actor_user_id=user.id,
                    request_id=request_id,
                    ip_hash=ip_h,
                    user_agent=user_agent,
                )
                self._db.commit()
                raise AppError(
                    status_code=409,
                    code="ACCOUNT_LINK_REQUIRED",
                    message="Sign in with your linked provider to connect Email OTP.",
                )
            if user.email_verified_at is None:
                user.email_verified_at = now
                if user.status == "pending_verification":
                    user.status = "active"
                user.updated_at = now
            if purpose == "account_recovery":
                # Revoke all prior sessions upon recovery completion.
                self._repo.revoke_all_user_sessions(user_id=user.id, now=now)

        if existing_acct is not None:
            existing_acct.last_used_at = now

        issued = self.issue_session(
            user=user,
            user_agent=user_agent,
            client_ip=client_ip,
            revoke_session=current_session,
        )
        self._repo.write_audit_log(
            event_type=f"auth.otp.{purpose}_success",
            outcome="success",
            actor_user_id=user.id,
            target_user_id=user.id,
            request_id=request_id,
            ip_hash=ip_h,
            user_agent=user_agent,
        )
        self._db.commit()
        return user, issued

    # --- Google OIDC Flow Cookie & Identity Resolution ---
    def seal_oidc_flow_cookie(
        self, *, state: str, nonce: str, code_verifier: str, intent: str, link_user_id: UUID | None
    ) -> str:
        exp_ts = int(
            (
                datetime.now(UTC) + timedelta(seconds=self._settings.oidc_flow_ttl_seconds)
            ).timestamp()
        )
        payload: dict[str, Any] = {
            "state": state,
            "nonce": nonce,
            "verifier": code_verifier,
            "intent": intent,
            "link_user_id": str(link_user_id) if link_user_id else None,
            "exp": exp_ts,
        }
        return _sign_payload(payload, self._flow_signing_secret())

    def unseal_oidc_flow_cookie(self, cookie_value: str | None) -> dict[str, Any]:
        if not cookie_value:
            raise AppError(
                status_code=401, code="OIDC_STATE_INVALID", message="Missing OIDC flow state."
            )
        data = _verify_payload(cookie_value, self._flow_signing_secret())
        if data is None or int(data.get("exp", 0)) < int(datetime.now(UTC).timestamp()):
            raise AppError(
                status_code=401, code="OIDC_STATE_INVALID", message="Invalid or expired OIDC state."
            )
        return data

    def complete_oidc_login(
        self,
        *,
        identity: OidcIdentity,
        intent: str,
        current_user: User | None,
        current_session: SessionRecord | None,
        link_user_id: str | None,
        user_agent: str | None,
        client_ip: str | None,
        request_id: str | None,
    ) -> tuple[User, IssuedSession]:
        now = datetime.now(UTC)
        ip_h = hash_ip(client_ip)
        canonical = canonicalize_email(identity.email)

        existing_acct = self._repo.get_auth_account(
            provider="google_oidc", provider_subject=identity.subject
        )

        if intent == "link":
            if current_user is None or str(current_user.id) != str(link_user_id):
                self._repo.write_audit_log(
                    event_type="auth.oidc.link_failed",
                    outcome="denied",
                    actor_user_id=current_user.id if current_user else None,
                    request_id=request_id,
                    ip_hash=ip_h,
                    user_agent=user_agent,
                )
                self._db.commit()
                raise AppError(
                    status_code=401,
                    code="UNAUTHENTICATED",
                    message="Active session required to link.",
                )
            if existing_acct is not None and existing_acct.user_id != current_user.id:
                raise AppError(
                    status_code=409,
                    code="CONFLICT",
                    message="This Google account is already linked to another user.",
                )
            if existing_acct is None:
                self._repo.create_auth_account(
                    user_id=current_user.id,
                    provider="google_oidc",
                    provider_subject=identity.subject,
                )
            else:
                existing_acct.last_used_at = now
            issued = self.issue_session(
                user=current_user,
                user_agent=user_agent,
                client_ip=client_ip,
                revoke_session=current_session,
            )
            self._repo.write_audit_log(
                event_type="auth.oidc.link_success",
                outcome="success",
                actor_user_id=current_user.id,
                target_user_id=current_user.id,
                request_id=request_id,
                ip_hash=ip_h,
                user_agent=user_agent,
            )
            self._db.commit()
            return current_user, issued

        # Standard login intent
        if existing_acct is not None:
            user = self._repo.get_user_by_id(existing_acct.user_id)
            if user is None:
                raise AppError(
                    status_code=401, code="UNAUTHENTICATED", message="Account unavailable."
                )
            if user.status == "suspended":
                raise AppError(
                    status_code=403, code="ACCOUNT_SUSPENDED", message="Account is suspended."
                )
            existing_acct.last_used_at = now
        else:
            # STRICT RULE (AC-AUTH-08): NEVER auto-link by matching email alone!
            existing_email_user = self._repo.get_user_by_email(canonical)
            if existing_email_user is not None:
                self._repo.write_audit_log(
                    event_type="auth.oidc.auto_link_blocked",
                    outcome="denied",
                    target_user_id=existing_email_user.id,
                    request_id=request_id,
                    ip_hash=ip_h,
                    user_agent=user_agent,
                )
                self._db.commit()
                raise AppError(
                    status_code=409,
                    code="ACCOUNT_LINK_REQUIRED",
                    message=(
                        "An account with this email already exists. "
                        "Sign in first to link Google."
                    ),
                )
            user = self._repo.create_user(
                email=canonical,
                display_name=identity.display_name,
                email_verified_at=now if identity.email_verified else None,
                status="active" if identity.email_verified else "pending_verification",
            )
            self._repo.create_auth_account(
                user_id=user.id,
                provider="google_oidc",
                provider_subject=identity.subject,
            )

        issued = self.issue_session(
            user=user,
            user_agent=user_agent,
            client_ip=client_ip,
            revoke_session=current_session,
        )
        self._repo.write_audit_log(
            event_type="auth.oidc.login_success",
            outcome="success",
            actor_user_id=user.id,
            target_user_id=user.id,
            request_id=request_id,
            ip_hash=ip_h,
            user_agent=user_agent,
        )
        self._db.commit()
        return user, issued
