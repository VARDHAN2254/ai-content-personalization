"""Phase 5 Mode B document upload, extraction, snapshot deletion & IDOR tests (PostgreSQL 16).

Runs against real PostgreSQL when DATABASE_URL is configured (ephemeral postgres:16 in CI).
Skipped cleanly only when DATABASE_URL is unset on offline local workstations.
"""

import os
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.agents.mode_a_agents import ModeADefaultMockLLMClient
from app.ai.client import LLMClient
from app.api.documents import get_object_storage
from app.auth.dependencies import get_email_sender
from app.auth.email_sender import InMemoryEmailSender
from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, create_session_factory, get_db_session
from app.document_processing.storage import LocalObjectStorageAdapter
from app.main import create_app
from app.models.entities import Document, DocumentSection, Lesson
from app.repositories.auth_repo import AuthRepository
from app.workflows.document_executor import run_extraction_worker_once
from app.workflows.personalization_executor import run_worker_once

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="DATABASE_URL not set; PostgreSQL 16 integration tests run in CI.",
)


def _make_pdf(text_body: str) -> bytes:
    fitz: Any = pymupdf
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text_body)
    return bytes(doc.tobytes())


def _test_settings(storage_root: Path) -> Settings:
    return Settings(
        app_env="test",
        app_debug=False,
        database_url=DATABASE_URL,
        frontend_origin="http://localhost:5173",
        cors_allowed_origins="http://localhost:5173",
        session_cookie_name="dev_session",
        csrf_cookie_name="csrf_token",
        oidc_flow_cookie_name="oidc_flow",
        cookie_secure=False,
        email_provider="memory",
        otp_active_hmac_key_id="k1",
        otp_hmac_keys_json='{"k1":"test-only-phase5-pepper"}',
        local_storage_root=str(storage_root),
    )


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
    storage: LocalObjectStorageAdapter,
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
    app.dependency_overrides[get_object_storage] = lambda: storage
    return TestClient(app, follow_redirects=False)


def _login(
    client: TestClient, sender: InMemoryEmailSender, email: str, *, role: str = "learner"
) -> str:
    csrf = str(client.get("/api/v1/auth/csrf").json()["csrf_token"])
    assert (
        client.post(
            "/api/v1/auth/otp/request",
            json={"email": email, "purpose": "login"},
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"},
        ).status_code
        == 202
    )
    code = sender.sent[-1].code
    resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "code": code, "purpose": "login"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 200
    if role == "admin":
        override = client.app.dependency_overrides[get_db_session]  # type: ignore[attr-defined]
        db: Session = next(override())
        try:
            u = AuthRepository(db).get_user_by_id(UUID(str(resp.json()["user"]["id"])))
            assert u is not None
            u.role = "admin"
            db.commit()
        finally:
            db.close()
    return str(client.cookies.get("csrf_token"))


def _llm_factory(lesson: Lesson, prefs: dict[str, Any], run_id: UUID) -> LLMClient:
    src_count = (
        len(lesson.baseline_sections_json)
        if isinstance(lesson.baseline_sections_json, list)
        else 1
    )
    return ModeADefaultMockLLMClient(
        topic=lesson.title,
        title_hint=lesson.title,
        learning_objectives=list(prefs["learning_objectives"]),
        learning_level=prefs["learning_level"],
        explanation_style=prefs["explanation_style"],
        preferred_language=prefs["preferred_language"],
        content_length=prefs["content_length"],
        workflow_run_id=run_id,
        source_section_count=max(1, src_count),
    )


def test_sync_txt_async_pdf_mode_b_deletion_and_idor_matrix(
    db_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    settings = _test_settings(tmp_path)
    storage = LocalObjectStorageAdapter(tmp_path)
    sender = InMemoryEmailSender()
    alice = _make_client(db_factory=db_factory, settings=settings, sender=sender, storage=storage)
    bob = _make_client(db_factory=db_factory, settings=settings, sender=sender, storage=storage)
    admin = _make_client(db_factory=db_factory, settings=settings, sender=sender, storage=storage)

    alice_csrf = _login(alice, sender, "alice@example.com")
    bob_csrf = _login(bob, sender, "bob@example.com")
    admin_csrf = _login(admin, sender, "admin@example.com", role="admin")
    hdr_a = {"X-CSRF-Token": alice_csrf, "Origin": "http://localhost:5173"}

    # 1. TXT <= 256 KB returns 201 Created synchronously (never exposes storage_key).
    txt_resp = alice.post(
        "/api/v1/documents",
        files={"file": ("../../notes.txt", b"# Intro\n\nGraphs connect vertices.", "text/plain")},
        headers=hdr_a,
    )
    assert txt_resp.status_code == 201
    txt_body = txt_resp.json()
    assert txt_body["status"] == "ready"
    assert txt_body["original_filename"] == "notes.txt"
    assert "storage_key" not in txt_body
    txt_doc_id = txt_body["id"]

    # 2. PDF always returns 202 Accepted (document_extraction job).
    pdf_bytes = _make_pdf("Neural networks learn weights.")
    pdf_resp = alice.post(
        "/api/v1/documents",
        files={"file": ("chapter1.pdf", pdf_bytes, "application/pdf")},
        headers=hdr_a,
    )
    assert pdf_resp.status_code == 202
    pdf_job = pdf_resp.json()
    assert pdf_job["job_type"] == "document_extraction"
    pdf_doc_id = pdf_job["resource_id"]

    assert (
        run_extraction_worker_once(
            db_factory=db_factory, worker_id="ext-1", storage=storage, settings=settings
        )
        == "completed"
    )
    assert alice.get(f"/api/v1/documents/{pdf_doc_id}").json()["status"] == "ready"
    assert len(alice.get(f"/api/v1/documents/{pdf_doc_id}/sections").json()["items"]) == 1

    # 3. IDOR matrix: Bob & non-owner admin receive 404 on Alice's docs/sections/lesson creation.
    for actor, csrf in ((bob, bob_csrf), (admin, admin_csrf)):
        hdr = {"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"}
        assert actor.get(f"/api/v1/documents/{txt_doc_id}").status_code == 404
        assert actor.get(f"/api/v1/documents/{txt_doc_id}/sections").status_code == 404
        assert actor.delete(f"/api/v1/documents/{txt_doc_id}", headers=hdr).status_code == 404
        assert (
            actor.post(
                "/api/v1/lessons/from-document",
                json={"document_id": txt_doc_id},
                headers=hdr,
            ).status_code
            == 404
        )

    # 4. Mode B lesson creation copies immutable snapshot & runs shared Workflow A.
    lesson_resp = alice.post(
        "/api/v1/lessons/from-document",
        json={"document_id": pdf_doc_id, "title": "NN Lesson"},
        headers=hdr_a,
    )
    assert lesson_resp.status_code == 202
    lesson_id = lesson_resp.json()["resource_id"]
    assert (
        run_worker_once(
            db_factory=db_factory, worker_id="gen-1", llm_client_factory=_llm_factory
        )
        == "completed"
    )
    assert alice.get(f"/api/v1/lessons/{lesson_id}").json()["current_version_number"] == 1

    # 5. Delete PDF -> purges binary & sections, detaches lesson preserving snapshot.
    assert alice.delete(f"/api/v1/documents/{pdf_doc_id}", headers=hdr_a).status_code == 204
    with db_factory() as db:
        deleted_doc = db.get(Document, UUID(pdf_doc_id))
        assert deleted_doc is not None and deleted_doc.status == "deleted"
        assert deleted_doc.storage_purged_at is not None
        assert (
            list(
                db.execute(
                    select(DocumentSection).where(DocumentSection.document_id == UUID(pdf_doc_id))
                ).scalars()
            )
            == []
        )

    # New Mode B lesson from deleted doc -> 404 NOT_FOUND.
    assert (
        alice.post(
            "/api/v1/lessons/from-document", json={"document_id": pdf_doc_id}, headers=hdr_a
        ).status_code
        == 404
    )

    # Re-personalizing lesson WITH snapshot STILL SUCCEEDS!
    detail = alice.get(f"/api/v1/lessons/{lesson_id}").json()
    assert detail["source_document_deleted"] is True
    assert (
        alice.post(
            f"/api/v1/lessons/{lesson_id}/personalize", json={}, headers=hdr_a
        ).status_code
        == 202
    )

    # Lesson WITHOUT snapshot and deleted source -> 409 SOURCE_DOCUMENT_DELETED!
    with db_factory() as db:
        lesson_no_snap = Lesson(
            owner_user_id=db.execute(
                text("SELECT id FROM users WHERE email = 'alice@example.com'")
            ).scalar_one(),
            source_type="document",
            document_id=None,
            title="Orphan No Snapshot",
            baseline_content=None,
            source_document_deleted_at=datetime.now(UTC),
        )
        db.add(lesson_no_snap)
        db.commit()
        orphan_id = str(lesson_no_snap.id)

    err_resp = alice.post(f"/api/v1/lessons/{orphan_id}/personalize", json={}, headers=hdr_a)
    assert err_resp.status_code == 409
    assert err_resp.json()["error"]["code"] == "SOURCE_DOCUMENT_DELETED"
