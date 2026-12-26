"""Phase 3 authentication, CSRF, OTP, OIDC, RBAC, and IDOR security tests (PostgreSQL 16).

Runs against real PostgreSQL when DATABASE_URL is configured (ephemeral postgres:16 in CI).
Skipped cleanly only when DATABASE_URL is unset on offline local workstations.
"""

import os
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from scripts.bootstrap_admin import bootstrap_first_admin
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.dependencies import get_email_sender, get_oidc_client
from app.auth.email_sender import InMemoryEmailSender
from app.auth.oidc import OidcIdentity
from app.auth.rate_limit import PostgresRateLimiter
from app.auth.security import compute_otp_hmac, sha256_hex
from app.auth.service import AuthService
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import create_db_engine, create_session_factory, get_db_session
from app.main import create_app
from app.models.entities import AuthAuditLog, EmailOtpChallenge, Lesson, SessionRecord, User

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="DATABASE_URL not set; PostgreSQL 16 security tests run in CI.",
)


class FakeOidcClient:
    """Offline test double implementing OidcClient protocol."""

    def __init__(self, identity: OidcIdentity, *, raise_exc: Exception | None = None) -> None:
        self.identity = identity
        self.raise_exc = raise_exc
        self.last_code_challenge: str | None = None
        self.last_state: str | None = None
        self.last_nonce: str | None = None
        self.last_code_verifier: str | None = None

    async def build_authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        self.last_state = state
        self.last_nonce = nonce
        self.last_code_challenge = code_challenge
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}&nonce={nonce}"

    async def exchange_code_and_verify(
        self, *, code: str, code_verifier: str, expected_nonce: str, redirect_uri: str
    ) -> OidcIdentity:
        self.last_code_verifier = code_verifier
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.identity.nonce != expected_nonce:
            raise ValueError("OIDC nonce mismatch.")
        return self.identity


def _test_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "test",
        "app_debug": False,
        "database_url": DATABASE_URL,
        "frontend_origin": "http://localhost:5173",
        "cors_allowed_origins": "http://localhost:5173",
        "session_cookie_name": "dev_session",
        "csrf_cookie_name": "csrf_token",
        "oidc_flow_cookie_name": "oidc_flow",
        "cookie_secure": False,
        "email_provider": "memory",
        "otp_active_hmac_key_id": "k2",
        "otp_hmac_keys_json": '{"k1":"test-only-old-pepper","k2":"test-only-active-pepper"}',
        "otp_resend_cooldown_seconds": 60,
        "otp_email_limit_hourly": 5,
        "otp_email_limit_daily": 10,
        "otp_ip_request_limit_15m": 10,
        "otp_ip_verify_limit_15m": 20,
        "otp_max_attempts": 5,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture()
def pg_engine() -> Generator[Engine, None, None]:
    engine = create_db_engine(DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_factory(pg_engine: Engine) -> Generator[sessionmaker[Session], None, None]:
    factory = create_session_factory(pg_engine)
    with factory() as db:
        db.execute(
            text(
                "TRUNCATE TABLE "
                "auth_audit_logs, email_otp_challenges, sessions, auth_accounts, "
                "rate_limit_counters, workflow_jobs, validation_results, agent_runs, "
                "learning_progress, feedback, personalized_versions, lessons, "
                "document_sections, documents, learner_profiles, users "
                "CASCADE"
            )
        )
        db.commit()
    yield factory


def _make_client(
    *,
    db_factory: sessionmaker[Session],
    settings: Settings,
    sender: InMemoryEmailSender,
    oidc: FakeOidcClient | None = None,
) -> TestClient:
    app = create_app(settings)

    def _override_db() -> Generator[Session, None, None]:
        session = db_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_email_sender] = lambda: sender
    if oidc is not None:
        app.dependency_overrides[get_oidc_client] = lambda: oidc
    return TestClient(app, follow_redirects=False)


def _issue_csrf(client: TestClient) -> str:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    token = str(resp.json()["csrf_token"])
    return token


def _login_via_otp(
    client: TestClient,
    sender: InMemoryEmailSender,
    email: str,
    *,
    origin: str = "http://localhost:5173",
) -> dict[str, object]:
    csrf = _issue_csrf(client)
    req_resp = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "purpose": "login"},
        headers={"X-CSRF-Token": csrf, "Origin": origin},
    )
    assert req_resp.status_code == 202
    otp_code = sender.sent[-1].code
    ver_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "code": otp_code, "purpose": "login"},
        headers={"X-CSRF-Token": csrf, "Origin": origin},
    )
    assert ver_resp.status_code == 200
    body: dict[str, object] = ver_resp.json()
    return body


def test_otp_flow_no_token_in_json_anti_enumeration_and_session_rotation(
    db_factory: sessionmaker[Session],
) -> None:
    settings = _test_settings()
    sender = InMemoryEmailSender()
    client = _make_client(db_factory=db_factory, settings=settings, sender=sender)

    # Anti-enumeration: non-existent recovery email returns exact same 202 without sending mail.
    csrf = _issue_csrf(client)
    r_missing = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "nobody@example.com", "purpose": "account_recovery"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"},
    )
    assert r_missing.status_code == 202
    assert r_missing.json() == {"message": "If eligible, a verification code has been sent."}
    assert len(sender.sent) == 0

    # Login creates user, rotates session, NEVER returns raw token or session_id in JSON.
    body = _login_via_otp(client, sender, "Alice@Example.com")
    assert "session_id" not in body
    assert "session_token" not in body
    assert "access_token" not in body
    assert body["linked_providers"] == ["email_otp"]
    user_info = body["user"]
    assert isinstance(user_info, dict)
    assert user_info["email"] == "alice@example.com"

    # Non-secret session_handle_id is exposed via /auth/sessions and CANNOT authenticate requests.
    sessions_resp = client.get("/api/v1/auth/sessions")
    assert sessions_resp.status_code == 200
    handle_id = sessions_resp.json()["items"][0]["session_handle_id"]
    raw_client = _make_client(db_factory=db_factory, settings=settings, sender=sender)
    raw_client.cookies.set(settings.session_cookie_name, handle_id)
    assert raw_client.get("/api/v1/auth/me").status_code == 401

    # Old pre-auth CSRF token is rejected once authenticated (session-bound hash check).
    old_csrf_fail = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"},
    )
    assert old_csrf_fail.status_code == 403
    assert old_csrf_fail.json()["error"]["code"] == "CSRF_INVALID"

    # Fresh session-bound CSRF token succeeds and revokes session.
    new_csrf = client.cookies.get(settings.csrf_cookie_name)
    assert new_csrf is not None and new_csrf != csrf
    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": new_csrf, "Origin": "http://localhost:5173"},
    )
    assert logout_resp.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401

    # Verify audit logs contain zero raw OTP codes.
    with db_factory() as db:
        logs = list(db.execute(select(AuthAuditLog)).scalars().all())
        assert len(logs) >= 3
        for log in logs:
            assert sender.sent[-1].code not in str(log.metadata_)


def test_otp_brute_force_cooldown_supersede_hmac_rotation_and_concurrency(
    db_factory: sessionmaker[Session],
) -> None:
    settings = _test_settings(otp_resend_cooldown_seconds=60, otp_max_attempts=3)
    sender = InMemoryEmailSender()
    client = _make_client(db_factory=db_factory, settings=settings, sender=sender)
    csrf = _issue_csrf(client)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"}

    # Request 1 succeeds; immediate resend is silently blocked by cooldown (still 202!).
    assert (
        client.post(
            "/api/v1/auth/otp/request",
            json={"email": "bob@example.com", "purpose": "login"},
            headers=headers,
        ).status_code
        == 202
    )
    assert len(sender.sent) == 1
    assert (
        client.post(
            "/api/v1/auth/otp/request",
            json={"email": "bob@example.com", "purpose": "login"},
            headers=headers,
        ).status_code
        == 202
    )
    assert len(sender.sent) == 1

    # 3 wrong attempts invalidate challenge (even right code fails afterwards).
    first_code = sender.sent[0].code
    wrong_code = "000000" if first_code != "000000" else "999999"
    for _ in range(3):
        r = client.post(
            "/api/v1/auth/otp/verify",
            json={"email": "bob@example.com", "code": wrong_code, "purpose": "login"},
            headers=headers,
        )
        assert r.status_code == 401
    r_after_max = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "bob@example.com", "code": first_code, "purpose": "login"},
        headers=headers,
    )
    assert r_after_max.status_code == 401

    # Age previous challenge beyond cooldown to test supersede + retiring hmac_key_id (k1).
    with db_factory() as db:
        old = db.execute(select(EmailOtpChallenge)).scalar_one()
        old.created_at = datetime.now(UTC) - timedelta(seconds=120)
        db.commit()

    assert (
        client.post(
            "/api/v1/auth/otp/request", json={"email": "bob@example.com", "purpose": "login"},
            headers=headers,
        ).status_code
        == 202
    )
    assert len(sender.sent) == 2
    second_code = sender.sent[1].code

    # Simulate concurrent single-use consumption race against PostgreSQL row lock.
    def _attempt_verify() -> bool:
        with db_factory() as db:
            svc = AuthService(db=db, settings=settings, email_sender=sender)
            try:
                svc.verify_email_otp(
                    email="bob@example.com",
                    code=second_code,
                    purpose="login",
                    client_ip="127.0.0.1",
                    user_agent="pytest-race",
                    request_id="req_race",
                )
                return True
            except AppError as exc:
                assert exc.code == "INVALID_OTP"
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: _attempt_verify(), range(2)))
    assert sorted(outcomes) == [False, True]

    # Verify retiring hmac_key_id ("k1") can still be verified after key rotation to "k2".
    with db_factory() as db:
        k1_code = "654321"
        db.add(
            EmailOtpChallenge(
                email="rotated@example.com",
                purpose="login",
                hmac_key_id="k1",
                code_hmac=compute_otp_hmac(
                    key="test-only-old-pepper",
                    email="rotated@example.com",
                    purpose="login",
                    code=k1_code,
                ),
                max_attempts=5,
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        db.commit()
    ok_rot = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "rotated@example.com", "code": k1_code, "purpose": "login"},
        headers=headers,
    )
    assert ok_rot.status_code == 200


def test_cross_worker_postgres_rate_limiting(db_factory: sessionmaker[Session]) -> None:
    # Two separate DB sessions simulating two worker processes share the same counter bucket.
    with db_factory() as db1, db_factory() as db2:
        lim1 = PostgresRateLimiter(db1)
        lim2 = PostgresRateLimiter(db2)
        assert lim1.hit(bucket_key="shared_ip:test", limit=2, window_seconds=60) is True
        db1.commit()
        assert lim2.hit(bucket_key="shared_ip:test", limit=2, window_seconds=60) is True
        db2.commit()
        assert lim1.hit(bucket_key="shared_ip:test", limit=2, window_seconds=60) is False
        db1.commit()


def test_oidc_pkce_state_nonce_and_no_email_only_auto_linking(
    db_factory: sessionmaker[Session],
) -> None:
    settings = _test_settings()
    sender = InMemoryEmailSender()
    fake_oidc = FakeOidcClient(
        identity=OidcIdentity(
            subject="google-sub-1",
            email="carol@example.com",
            email_verified=True,
            display_name="Carol",
            nonce="placeholder",
        )
    )
    client = _make_client(db_factory=db_factory, settings=settings, sender=sender, oidc=fake_oidc)

    # Create Carol first via Email OTP.
    _login_via_otp(client, sender, "carol@example.com")

    # Separate anonymous browser tries Google login with Carol's email -> MUST NOT auto-link!
    anon_client = _make_client(
        db_factory=db_factory, settings=settings, sender=sender, oidc=fake_oidc
    )
    start_resp = anon_client.get("/api/v1/auth/google/start?intent=login")
    assert start_resp.status_code == 302
    assert fake_oidc.last_code_challenge is not None
    qs = parse_qs(urlparse(start_resp.headers["location"]).query)
    state = qs["state"][0]
    nonce = qs["nonce"][0]
    fake_oidc.identity = OidcIdentity(
        subject="google-sub-1",
        email="carol@example.com",
        email_verified=True,
        display_name="Carol",
        nonce=nonce,
    )

    # Tampered state rejected 401.
    bad_state = anon_client.get(f"/api/v1/auth/google/callback?code=abc&state=tampered-{state}")
    assert bad_state.status_code == 401

    # Valid state/nonce but matching email without link -> redirected to account_link_required.
    blocked = anon_client.get(f"/api/v1/auth/google/callback?code=abc&state={state}")
    assert blocked.status_code == 302
    assert "error=account_link_required" in blocked.headers["location"]
    assert anon_client.get("/api/v1/auth/me").status_code == 401

    # Explicit authenticated linking succeeds.
    link_start = client.get(
        "/api/v1/auth/google/start?intent=link",
        headers={"Origin": "http://localhost:5173"},
    )
    assert link_start.status_code == 302
    link_qs = parse_qs(urlparse(link_start.headers["location"]).query)
    fake_oidc.identity = OidcIdentity(
        subject="google-sub-1",
        email="carol@example.com",
        email_verified=True,
        display_name="Carol",
        nonce=link_qs["nonce"][0],
    )
    linked = client.get(f"/api/v1/auth/google/callback?code=abc&state={link_qs['state'][0]}")
    assert linked.status_code == 302
    assert linked.headers["location"].endswith("/dashboard")
    me = client.get("/api/v1/auth/me").json()
    assert sorted(me["linked_providers"]) == ["email_otp", "google_oidc"]


def test_session_expiry_revoke_all_and_rbac_idor_admin_guards(
    db_factory: sessionmaker[Session],
) -> None:
    settings = _test_settings()
    sender = InMemoryEmailSender()

    # Bootstrap first admin; second bootstrap attempt must fail.
    bootstrap_first_admin(
        email="admin@example.com", display_name="Platform Admin", database_url=DATABASE_URL
    )
    with pytest.raises(RuntimeError, match="already exists"):
        bootstrap_first_admin(
            email="admin2@example.com", display_name="Admin 2", database_url=DATABASE_URL
        )

    alice = _make_client(db_factory=db_factory, settings=settings, sender=sender)
    alice_me = _login_via_otp(alice, sender, "alice@example.com")
    alice_id = str(alice_me["user"]["id"])  # type: ignore[index]
    alice_csrf = str(alice.cookies.get(settings.csrf_cookie_name))

    bob = _make_client(db_factory=db_factory, settings=settings, sender=sender)
    _login_via_otp(bob, sender, "bob@example.com")

    admin = _make_client(db_factory=db_factory, settings=settings, sender=sender)
    admin_me = _login_via_otp(admin, sender, "admin@example.com")
    admin_id = str(admin_me["user"]["id"])  # type: ignore[index]
    admin_csrf = str(admin.cookies.get(settings.csrf_cookie_name))

    # Create a lesson owned by Alice to verify 4-actor IDOR isolation.
    with db_factory() as db:
        lesson = Lesson(
            owner_user_id=db.execute(
                select(User.id).where(User.email == "alice@example.com")
            ).scalar_one(),
            source_type="topic",
            title="Alice Private Lesson",
            topic_prompt="Recursion",
            baseline_content="Baseline",
        )
        db.add(lesson)
        db.commit()
        alice_lesson_id = str(lesson.id)

    # Learner Bob cannot update Alice's lesson progress (404 anti-probing).
    bob_csrf = str(bob.cookies.get(settings.csrf_cookie_name))
    idor_resp = bob.put(
        f"/api/v1/lessons/{alice_lesson_id}/progress",
        json={"status": "in_progress", "progress_percent": 50},
        headers={"X-CSRF-Token": bob_csrf, "Origin": "http://localhost:5173"},
    )
    assert idor_resp.status_code == 404

    # Non-owner admin also gets 404 on Alice's private lesson progress (DEC-11 least privilege).
    admin_priv_resp = admin.put(
        f"/api/v1/lessons/{alice_lesson_id}/progress",
        json={"status": "in_progress", "progress_percent": 50},
        headers={"X-CSRF-Token": admin_csrf, "Origin": "http://localhost:5173"},
    )
    assert admin_priv_resp.status_code == 404

    # Owner Alice succeeds.
    own_resp = alice.put(
        f"/api/v1/lessons/{alice_lesson_id}/progress",
        json={"status": "completed", "progress_percent": 100},
        headers={"X-CSRF-Token": alice_csrf, "Origin": "http://localhost:5173"},
    )
    assert own_resp.status_code == 200

    # Learner cannot access /admin/health or /admin/users (403 audited).
    assert alice.get("/api/v1/admin/health").status_code == 403
    assert alice.get("/api/v1/admin/users").status_code == 403

    # Admin can inspect metadata health & audit logs.
    assert admin.get("/api/v1/admin/health").status_code == 200
    assert admin.get("/api/v1/admin/audit-logs").status_code == 200

    # Admin self-suspend / last-admin suspend rejected 409.
    self_susp = admin.patch(
        f"/api/v1/admin/users/{admin_id}/status",
        json={"status": "suspended", "reason": "Testing self suspend block"},
        headers={"X-CSRF-Token": admin_csrf, "Origin": "http://localhost:5173"},
    )
    assert self_susp.status_code == 409
    assert self_susp.json()["error"]["code"] == "LAST_ADMIN_PROTECTED"

    # Admin suspending Alice immediately revokes Alice's sessions (401/403).
    susp = admin.patch(
        f"/api/v1/admin/users/{alice_id}/status",
        json={"status": "suspended", "reason": "Policy test suspension"},
        headers={"X-CSRF-Token": admin_csrf, "Origin": "http://localhost:5173"},
    )
    assert susp.status_code == 200
    assert alice.get("/api/v1/auth/me").status_code in {401, 403}

    # Test idle expiration -> 401 SESSION_EXPIRED.
    bob_tok = str(bob.cookies.get(settings.session_cookie_name))
    with db_factory() as db:
        rec = db.execute(
            select(SessionRecord).where(SessionRecord.token_hash == sha256_hex(bob_tok))
        ).scalar_one()
        rec.idle_expires_at = datetime.now(UTC) - timedelta(seconds=10)
        db.commit()
    exp_resp = bob.get("/api/v1/auth/me")
    assert exp_resp.status_code == 401
    assert exp_resp.json()["error"]["code"] == "SESSION_EXPIRED"

    # Test revoke-all keep_current=False logs out admin.
    rev_all = admin.post(
        "/api/v1/auth/sessions/revoke-all",
        json={"keep_current": False},
        headers={"X-CSRF-Token": admin_csrf, "Origin": "http://localhost:5173"},
    )
    assert rev_all.status_code == 200
    assert rev_all.json()["revoked_count"] >= 1
    assert admin.get("/api/v1/auth/me").status_code == 401
