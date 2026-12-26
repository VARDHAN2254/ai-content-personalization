"""Typed SQLAlchemy 2.x ORM entities aligned with Alembic migrations."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_user_role = Enum("learner", "admin", name="user_role", create_type=False)
_user_status = Enum(
    "active", "pending_verification", "suspended", "deleted", name="user_status", create_type=False
)
_auth_provider = Enum("google_oidc", "email_otp", name="auth_provider", create_type=False)
_otp_purpose = Enum(
    "login", "email_verification", "account_recovery", name="otp_purpose", create_type=False
)
_learning_level = Enum(
    "beginner", "intermediate", "advanced", name="learning_level", create_type=False
)
_explanation_style = Enum(
    "concise",
    "step_by_step",
    "analogy_rich",
    "socratic",
    "example_driven",
    name="explanation_style",
    create_type=False,
)
_content_length = Enum("short", "medium", "long", name="content_length", create_type=False)
_lesson_source_type = Enum("topic", "document", name="lesson_source_type", create_type=False)
_document_format = Enum("pdf", "docx", "txt", name="document_format", create_type=False)
_document_status = Enum(
    "uploaded",
    "processing",
    "ready",
    "failed",
    "deleted",
    name="document_status",
    create_type=False,
)
_workflow_status = Enum(
    "pending",
    "analyzing_preferences",
    "preparing_baseline",
    "adapting",
    "validating",
    "revising",
    "delivering",
    "completed",
    "failed",
    "timed_out",
    "cancelled",
    name="workflow_status",
    create_type=False,
)
_agent_name = Enum(
    "preference_agent",
    "adaptation_agent",
    "validation_agent",
    "delivery_agent",
    "feedback_agent",
    name="agent_name",
    create_type=False,
)
_agent_run_status = Enum(
    "started",
    "succeeded",
    "failed",
    "timed_out",
    "skipped",
    name="agent_run_status",
    create_type=False,
)
_recommendation_status = Enum(
    "none",
    "pending_review",
    "accepted",
    "dismissed",
    name="recommendation_status",
    create_type=False,
)
_progress_status = Enum(
    "not_started", "in_progress", "completed", name="progress_status", create_type=False
)
_job_status = Enum(
    "queued",
    "running",
    "retry_scheduled",
    "completed",
    "failed",
    "timed_out",
    "cancelled",
    name="job_status",
    create_type=False,
)
_job_type = Enum(
    "topic_personalization",
    "document_personalization",
    "re_personalization",
    "document_extraction",
    "feedback_analysis",
    name="job_type",
    create_type=False,
)
_validation_overall_status = Enum(
    "passed",
    "passed_with_warnings",
    "failed",
    name="validation_overall_status",
    create_type=False,
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(_user_role, nullable=False, server_default="learner")
    status: Mapped[str] = mapped_column(
        _user_status, nullable=False, server_default="pending_verification"
    )
    status_reason: Mapped[str | None] = mapped_column(String(500))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AuthAccount(Base):
    __tablename__ = "auth_accounts"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(_auth_provider, nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionRecord(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True, nullable=False)
    csrf_token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(512))
    ip_hash: Mapped[str | None] = mapped_column(CHAR(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailOtpChallenge(Base):
    __tablename__ = "email_otp_challenges"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    purpose: Mapped[str] = mapped_column(_otp_purpose, nullable=False)
    hmac_key_id: Mapped[str] = mapped_column(String(32), nullable=False)
    hmac_algorithm: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="hmac-sha256"
    )
    code_hmac: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="5")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidation_reason: Mapped[str | None] = mapped_column(String(32))
    request_ip_hash: Mapped[str | None] = mapped_column(CHAR(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AuthAuditLog(Base):
    __tablename__ = "auth_audit_logs"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    target_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip_hash: Mapped[str | None] = mapped_column(CHAR(64))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class LearnerProfile(Base):
    __tablename__ = "learner_profiles"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    learning_level: Mapped[str] = mapped_column(
        _learning_level, nullable=False, server_default="beginner"
    )
    explanation_style: Mapped[str] = mapped_column(
        _explanation_style, nullable=False, server_default="step_by_step"
    )
    preferred_language: Mapped[str] = mapped_column(String(16), nullable=False, server_default="en")
    content_length: Mapped[str] = mapped_column(
        _content_length, nullable=False, server_default="medium"
    )
    learning_objectives: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    file_format: Mapped[str] = mapped_column(_document_format, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    section_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(_document_status, nullable=False, server_default="uploaded")
    error_code: Mapped[str | None] = mapped_column(String(64))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    storage_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class DocumentSection(Base):
    __tablename__ = "document_sections"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    section_index: Mapped[int] = mapped_column(Integer, nullable=False)
    heading: Mapped[str | None] = mapped_column(String(500))
    heading_level: Mapped[int | None] = mapped_column(SmallInteger)
    source_page_start: Mapped[int | None] = mapped_column(Integer)
    source_page_end: Mapped[int | None] = mapped_column(Integer)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Lesson(Base):
    __tablename__ = "lessons"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(_lesson_source_type, nullable=False)
    document_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    topic_input: Mapped[str | None] = mapped_column(Text)
    baseline_content: Mapped[str | None] = mapped_column(Text)
    baseline_sections_json: Mapped[Any | None] = mapped_column(JSONB)
    source_document_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workflow_status: Mapped[str] = mapped_column(
        _workflow_status, nullable=False, server_default="pending"
    )
    workflow_error_code: Mapped[str | None] = mapped_column(String(64))
    workflow_error_message: Mapped[str | None] = mapped_column(String(300))
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    lesson_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    personalized_version_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    difficulty_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    clarity_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    usefulness_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    written_feedback: Mapped[str | None] = mapped_column(Text)
    recommended_changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    recommendation_status: Mapped[str] = mapped_column(
        _recommendation_status, nullable=False, server_default="none"
    )
    recommendation_responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class LearningProgress(Base):
    __tablename__ = "learning_progress"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    lesson_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(
        _progress_status, nullable=False, server_default="not_started"
    )
    progress_percent: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    last_viewed_version_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    lesson_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    feedback_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    workflow_run_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    agent_name: Mapped[str] = mapped_column(_agent_name, nullable=False)
    status: Mapped[str] = mapped_column(_agent_run_status, nullable=False)
    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    model_provider: Mapped[str | None] = mapped_column(String(64))
    model_id: Mapped[str | None] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RateLimitCounter(Base):
    __tablename__ = "rate_limit_counters"

    bucket_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PersonalizedVersion(Base):
    __tablename__ = "personalized_versions"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    lesson_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    preference_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    structured_sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    revision_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    created_by_agent_run_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    workflow_run_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    personalized_version_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    lesson_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    agent_run_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL")
    )
    overall_status: Mapped[str] = mapped_column(_validation_overall_status, nullable=False)
    objective_coverage_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    source_consistency_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    difficulty_alignment_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    unsupported_claims: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    disclaimer: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class WorkflowJob(Base):
    __tablename__ = "workflow_jobs"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    workflow_run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, unique=True
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    lesson_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    document_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    feedback_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    job_type: Mapped[str] = mapped_column(_job_type, nullable=False)
    status: Mapped[str] = mapped_column(_job_status, nullable=False, server_default="queued")
    workflow_step: Mapped[str] = mapped_column(
        String(48), nullable=False, server_default="pending"
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    request_payload_hash: Mapped[str | None] = mapped_column(CHAR(64))
    idempotency_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="3")
    recovered_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    locked_by: Mapped[str | None] = mapped_column(String(128))
    lease_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("personalized_versions.id", ondelete="SET NULL")
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
