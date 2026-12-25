"""Offline unit tests verifying DB engine guards and initial Alembic migration structure."""

import ast
from pathlib import Path

import pytest

from app.db.session import create_db_engine

MIGRATION_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / (
    "0001_initial_schema.py"
)


def test_create_db_engine_rejects_empty_url() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        create_db_engine("")


def test_initial_migration_has_required_tables_and_constraints() -> None:
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert tree is not None

    expected_tables = [
        "users",
        "email_otp_challenges",
        "auth_accounts",
        "sessions",
        "auth_audit_logs",
        "learner_profiles",
        "documents",
        "document_sections",
        "lessons",
        "personalized_versions",
        "feedback",
        "learning_progress",
        "agent_runs",
        "validation_results",
        "workflow_jobs",
    ]
    for table in expected_tables:
        assert f'"{table}"' in source, f"Missing table {table} in 0001_initial_schema.py"

    assert 'down_revision: str | None = None' in source
    assert "num_nonnulls(lesson_id, document_id, feedback_id) = 1" in source
    assert "fk_pv_created_by_agent_run" in source
    assert "uq_workflow_jobs_active_lesson" in source
    assert "uq_workflow_jobs_active_document" in source
    assert "uq_workflow_jobs_active_feedback" in source
    assert "revision_count BETWEEN 0 AND 1" in source
    assert "email = lower(btrim(email))" in source
    assert "ON DELETE SET NULL (document_id)" in source
