"""Initial PostgreSQL schema following docs/database/DATABASE_DESIGN.md §8 DDL ordering.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-25 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tier 0: PostgreSQL enum types
_ENUM_DEFS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("user_role", ("learner", "admin")),
    ("user_status", ("active", "pending_verification", "suspended", "deleted")),
    ("auth_provider", ("google_oidc", "email_otp")),
    ("otp_purpose", ("login", "email_verification", "account_recovery")),
    ("learning_level", ("beginner", "intermediate", "advanced")),
    (
        "explanation_style",
        ("concise", "step_by_step", "analogy_rich", "socratic", "example_driven"),
    ),
    ("content_length", ("short", "medium", "long")),
    ("lesson_source_type", ("topic", "document")),
    ("document_format", ("pdf", "docx", "txt")),
    ("document_status", ("uploaded", "processing", "ready", "failed", "deleted")),
    (
        "workflow_status",
        (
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
        ),
    ),
    (
        "job_status",
        ("queued", "running", "retry_scheduled", "completed", "failed", "timed_out", "cancelled"),
    ),
    ("job_resource_type", ("lesson", "document", "feedback")),
    (
        "job_type",
        (
            "topic_personalization",
            "document_personalization",
            "re_personalization",
            "document_extraction",
            "feedback_analysis",
        ),
    ),
    (
        "agent_name",
        (
            "preference_agent",
            "adaptation_agent",
            "validation_agent",
            "delivery_agent",
            "feedback_agent",
        ),
    ),
    ("agent_run_status", ("started", "succeeded", "failed", "timed_out", "skipped")),
    ("validation_overall_status", ("passed", "passed_with_warnings", "failed")),
    ("recommendation_status", ("none", "pending_review", "accepted", "dismissed")),
    ("progress_status", ("not_started", "in_progress", "completed")),
)


def _enum(name: str, values: tuple[str, ...]) -> postgresql.ENUM:
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    enums = {name: _enum(name, values) for name, values in _ENUM_DEFS}

    # --- Tier 0: Enums ---
    for enum_type in enums.values():
        enum_type.create(bind, checkfirst=True)

    # --- Tier 1: Root tables (DEC-01) ---
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("role", enums["user_role"], nullable=False, server_default="learner"),
        sa.Column(
            "status",
            enums["user_status"],
            nullable=False,
            server_default="pending_verification",
        ),
        sa.Column("status_reason", sa.String(500), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(btrim(email))", name="email_canonical"),
    )
    op.create_index("ix_users_role_status", "users", ["role", "status"])

    op.create_table(
        "email_otp_challenges",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("purpose", enums["otp_purpose"], nullable=False),
        sa.Column("hmac_key_id", sa.String(32), nullable=False),
        sa.Column("hmac_algorithm", sa.String(32), nullable=False, server_default="hmac-sha256"),
        sa.Column("code_hmac", sa.CHAR(64), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.SmallInteger(), nullable=False, server_default="5"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidation_reason", sa.String(32), nullable=True),
        sa.Column("request_ip_hash", sa.CHAR(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("email = lower(btrim(email))", name="email_canonical"),
        sa.CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        sa.CheckConstraint("attempts <= max_attempts", name="attempts_within_max"),
        sa.CheckConstraint("expires_at > created_at", name="expires_after_created"),
        sa.CheckConstraint(
            "NOT (consumed_at IS NOT NULL AND invalidated_at IS NOT NULL)",
            name="not_consumed_and_invalidated",
        ),
    )
    op.create_index(
        "uq_email_otp_active_per_email_purpose",
        "email_otp_challenges",
        ["email", "purpose"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL AND invalidated_at IS NULL"),
    )
    op.create_index(
        "ix_email_otp_email_purpose_created",
        "email_otp_challenges",
        ["email", "purpose", sa.text("created_at DESC")],
    )
    op.create_index("ix_email_otp_expires_at", "email_otp_challenges", ["expires_at"])

    # --- Tier 2: User-scoped tables (DEC-01 / DEC-03) ---
    op.create_table(
        "auth_accounts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", enums["auth_provider"], nullable=False),
        sa.Column("provider_subject", sa.String(255), nullable=False),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "provider_subject", name="uq_auth_accounts_provider_sub"),
        sa.UniqueConstraint("user_id", "provider", name="uq_auth_accounts_user_provider"),
        sa.CheckConstraint(
            "provider <> 'email_otp' OR provider_subject = lower(btrim(provider_subject))",
            name="email_otp_subject_canonical",
        ),
    )

    op.create_table(
        "sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("csrf_token_hash", sa.CHAR(64), nullable=False),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("ip_hash", sa.CHAR(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index(
        "ix_sessions_user_revoked_abs_exp",
        "sessions",
        ["user_id", "revoked_at", "absolute_expires_at"],
    )

    op.create_table(
        "auth_audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("ip_hash", sa.CHAR(64), nullable=True),
        sa.Column("user_agent", sa.String(256), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.CheckConstraint("outcome IN ('success', 'failure', 'denied')", name="valid_outcome"),
    )
    op.create_index("ix_auth_audit_occurred_at", "auth_audit_logs", [sa.text("occurred_at DESC")])
    op.create_index(
        "ix_auth_audit_event_occurred",
        "auth_audit_logs",
        ["event_type", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "ix_auth_audit_actor_occurred",
        "auth_audit_logs",
        ["actor_user_id", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "ix_auth_audit_target_occurred",
        "auth_audit_logs",
        ["target_user_id", sa.text("occurred_at DESC")],
    )

    op.create_table(
        "learner_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "learning_level",
            enums["learning_level"],
            nullable=False,
            server_default="beginner",
        ),
        sa.Column(
            "explanation_style",
            enums["explanation_style"],
            nullable=False,
            server_default="step_by_step",
        ),
        sa.Column("preferred_language", sa.String(16), nullable=False, server_default="en"),
        sa.Column(
            "content_length",
            enums["content_length"],
            nullable=False,
            server_default="medium",
        ),
        sa.Column(
            "learning_objectives",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("onboarding_completed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("user_id", name="uq_learner_profiles_user_id"),
    )

    op.create_table(
        "documents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("file_format", enums["document_format"], nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.CHAR(64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("section_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", enums["document_status"], nullable=False, server_default="uploaded"),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("storage_purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
        sa.UniqueConstraint("id", "owner_user_id", name="uq_documents_id_owner"),
        sa.CheckConstraint("file_size_bytes > 0", name="file_size_positive"),
        sa.CheckConstraint("page_count IS NULL OR page_count >= 0", name="page_count_non_neg"),
    )
    op.create_index(
        "ix_documents_owner_status_created",
        "documents",
        ["owner_user_id", "status", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_documents_pending_purge",
        "documents",
        ["deleted_at"],
        postgresql_where=sa.text("storage_purged_at IS NULL"),
    )

    # --- Tier 3: Source sections & lessons ---
    op.create_table(
        "document_sections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section_index", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(500), nullable=True),
        sa.Column("heading_level", sa.SmallInteger(), nullable=True),
        sa.Column("source_page_start", sa.Integer(), nullable=True),
        sa.Column("source_page_end", sa.Integer(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("document_id", "section_index", name="uq_doc_sections_doc_idx"),
        sa.CheckConstraint("section_index >= 0", name="section_index_non_neg"),
        sa.CheckConstraint(
            "heading_level IS NULL OR heading_level BETWEEN 1 AND 6",
            name="heading_level_range",
        ),
        sa.CheckConstraint("char_count >= 0", name="char_count_non_neg"),
    )

    op.create_table(
        "lessons",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", enums["lesson_source_type"], nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("topic_input", sa.Text(), nullable=True),
        sa.Column("baseline_content", sa.Text(), nullable=True),
        sa.Column(
            "baseline_sections_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("source_document_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "workflow_status",
            enums["workflow_status"],
            nullable=False,
            server_default="pending",
        ),
        sa.Column("workflow_error_code", sa.String(64), nullable=True),
        sa.Column("workflow_error_message", sa.String(300), nullable=True),
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("id", "owner_user_id", name="uq_lessons_id_owner"),
        sa.CheckConstraint(
            "source_type <> 'topic' OR topic_input IS NOT NULL",
            name="topic_requires_input",
        ),
        sa.CheckConstraint("current_version_number >= 0", name="version_num_non_neg"),
    )
    # PG 15+/16 column-list ON DELETE SET NULL preserves NOT NULL owner_user_id.
    op.execute(
        """
        ALTER TABLE lessons
        ADD CONSTRAINT fk_lessons_document_owner
        FOREIGN KEY (document_id, owner_user_id)
        REFERENCES documents (id, owner_user_id)
        ON DELETE SET NULL (document_id)
        """
    )
    op.create_index(
        "ix_lessons_owner_created",
        "lessons",
        ["owner_user_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index("ix_lessons_workflow_updated", "lessons", ["workflow_status", "updated_at"])

    # --- Tier 4: Versions (without created_by_agent_run_id FK yet), feedback, progress ---
    op.create_table(
        "personalized_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "lesson_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("lessons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "preference_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column(
            "structured_sections",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("revision_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("created_by_agent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("lesson_id", "version_number", name="uq_pv_lesson_version"),
        sa.UniqueConstraint("id", "lesson_id", name="uq_pv_id_lesson"),
        sa.CheckConstraint("version_number >= 1", name="version_number_positive"),
        sa.CheckConstraint("revision_count BETWEEN 0 AND 1", name="revision_count_range"),
    )

    op.create_table(
        "feedback",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lesson_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("personalized_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("difficulty_rating", sa.SmallInteger(), nullable=False),
        sa.Column("clarity_rating", sa.SmallInteger(), nullable=False),
        sa.Column("usefulness_rating", sa.SmallInteger(), nullable=False),
        sa.Column("written_feedback", sa.Text(), nullable=True),
        sa.Column(
            "recommended_changes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "recommendation_status",
            enums["recommendation_status"],
            nullable=False,
            server_default="none",
        ),
        sa.Column("recommendation_responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("id", "lesson_id", name="uq_feedback_id_lesson"),
        sa.UniqueConstraint("id", "user_id", name="uq_feedback_id_user"),
        sa.ForeignKeyConstraint(
            ["lesson_id", "user_id"],
            ["lessons.id", "lessons.owner_user_id"],
            name="fk_feedback_lesson_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["personalized_version_id", "lesson_id"],
            ["personalized_versions.id", "personalized_versions.lesson_id"],
            name="fk_feedback_version_lesson",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("difficulty_rating BETWEEN 1 AND 5", name="difficulty_range"),
        sa.CheckConstraint("clarity_rating BETWEEN 1 AND 5", name="clarity_range"),
        sa.CheckConstraint("usefulness_rating BETWEEN 1 AND 5", name="usefulness_range"),
        sa.CheckConstraint(
            "(recommendation_status IN ('accepted', 'dismissed')) = "
            "(recommendation_responded_at IS NOT NULL)",
            name="recommendation_responded_consistency",
        ),
    )
    op.create_index(
        "ix_feedback_user_created",
        "feedback",
        ["user_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_feedback_lesson_version",
        "feedback",
        ["lesson_id", "personalized_version_id"],
    )
    op.create_index(
        "ix_feedback_pending_review",
        "feedback",
        ["user_id"],
        postgresql_where=sa.text("recommendation_status = 'pending_review'"),
    )

    op.create_table(
        "learning_progress",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lesson_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            enums["progress_status"],
            nullable=False,
            server_default="not_started",
        ),
        sa.Column("progress_percent", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("last_viewed_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("user_id", "lesson_id", name="uq_learning_progress_user_lesson"),
        sa.ForeignKeyConstraint(
            ["lesson_id", "user_id"],
            ["lessons.id", "lessons.owner_user_id"],
            name="fk_progress_lesson_owner",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("progress_percent BETWEEN 0 AND 100", name="progress_percent_range"),
        sa.CheckConstraint(
            "status <> 'completed' OR (completed_at IS NOT NULL AND progress_percent = 100)",
            name="completed_consistency",
        ),
    )
    op.execute(
        """
        ALTER TABLE learning_progress
        ADD CONSTRAINT fk_progress_last_viewed_version
        FOREIGN KEY (last_viewed_version_id, lesson_id)
        REFERENCES personalized_versions (id, lesson_id)
        ON DELETE SET NULL (last_viewed_version_id)
        """
    )

    # --- Tier 5: Telemetry, validation & durable workflow_jobs (DEC-06 exclusive-arc) ---
    op.create_table(
        "agent_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "lesson_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("lessons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", enums["agent_name"], nullable=False),
        sa.Column("status", enums["agent_run_status"], nullable=False),
        sa.Column("attempt_number", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("model_provider", sa.String(64), nullable=True),
        sa.Column("model_id", sa.String(128), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(12, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "output_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["feedback_id", "lesson_id"],
            ["feedback.id", "feedback.lesson_id"],
            name="fk_agent_runs_feedback_lesson",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("attempt_number BETWEEN 1 AND 5", name="attempt_number_range"),
        sa.CheckConstraint("input_tokens >= 0", name="input_tokens_non_neg"),
        sa.CheckConstraint("output_tokens >= 0", name="output_tokens_non_neg"),
        sa.CheckConstraint("estimated_cost_usd >= 0", name="cost_non_neg"),
        sa.CheckConstraint("latency_ms >= 0", name="latency_non_neg"),
        sa.CheckConstraint(
            "(agent_name = 'feedback_agent') = (feedback_id IS NOT NULL)",
            name="feedback_agent_requires_feedback_id",
        ),
    )
    op.create_index(
        "ix_agent_runs_lesson_workflow_started",
        "agent_runs",
        ["lesson_id", "workflow_run_id", "started_at"],
    )
    op.create_index(
        "ix_agent_runs_feedback_started",
        "agent_runs",
        ["feedback_id", "started_at"],
        postgresql_where=sa.text("feedback_id IS NOT NULL"),
    )
    op.create_index("ix_agent_runs_name_started", "agent_runs", ["agent_name", "started_at"])

    op.create_table(
        "validation_results",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_number", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("personalized_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "lesson_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("lessons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("overall_status", enums["validation_overall_status"], nullable=False),
        sa.Column("objective_coverage_score", sa.Numeric(4, 3), nullable=True),
        sa.Column("source_consistency_score", sa.Numeric(4, 3), nullable=True),
        sa.Column("difficulty_alignment_score", sa.Numeric(4, 3), nullable=True),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "unsupported_claims",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("disclaimer", sa.String(300), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "workflow_run_id",
            "attempt_number",
            name="uq_validation_results_run_attempt",
        ),
        sa.CheckConstraint("attempt_number BETWEEN 1 AND 2", name="attempt_number_range"),
        sa.CheckConstraint(
            "objective_coverage_score IS NULL OR objective_coverage_score BETWEEN 0 AND 1",
            name="obj_score_range",
        ),
        sa.CheckConstraint(
            "source_consistency_score IS NULL OR source_consistency_score BETWEEN 0 AND 1",
            name="src_score_range",
        ),
        sa.CheckConstraint(
            "difficulty_alignment_score IS NULL OR difficulty_alignment_score BETWEEN 0 AND 1",
            name="diff_score_range",
        ),
        sa.CheckConstraint(
            "overall_status <> 'failed' OR personalized_version_id IS NULL",
            name="failed_has_no_version",
        ),
    )
    op.execute(
        """
        ALTER TABLE validation_results
        ADD CONSTRAINT fk_validation_version_lesson
        FOREIGN KEY (personalized_version_id, lesson_id)
        REFERENCES personalized_versions (id, lesson_id)
        ON DELETE SET NULL (personalized_version_id)
        """
    )
    op.create_index(
        "ix_validation_results_lesson_created",
        "validation_results",
        ["lesson_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_validation_results_version",
        "validation_results",
        ["personalized_version_id"],
        postgresql_where=sa.text("personalized_version_id IS NOT NULL"),
    )

    op.create_table(
        "workflow_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("lesson_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_type", enums["job_type"], nullable=False),
        sa.Column("status", enums["job_status"], nullable=False, server_default="queued"),
        sa.Column("workflow_step", sa.String(48), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("request_payload_hash", sa.CHAR(64), nullable=True),
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.SmallInteger(), nullable=False, server_default="3"),
        sa.Column("recovered_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column(
            "run_after",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("locked_by", sa.String(128), nullable=True),
        sa.Column("lease_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "result_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("personalized_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("workflow_run_id", name="uq_workflow_jobs_workflow_run_id"),
        sa.ForeignKeyConstraint(
            ["lesson_id", "owner_user_id"],
            ["lessons.id", "lessons.owner_user_id"],
            name="fk_workflow_jobs_lesson_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "owner_user_id"],
            ["documents.id", "documents.owner_user_id"],
            name="fk_workflow_jobs_document_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["feedback_id", "owner_user_id"],
            ["feedback.id", "feedback.user_id"],
            name="fk_workflow_jobs_feedback_owner",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "num_nonnulls(lesson_id, document_id, feedback_id) = 1",
            name="exclusive_arc_single_target",
        ),
        sa.CheckConstraint(
            "(job_type IN ('topic_personalization', 'document_personalization', "
            "'re_personalization') AND lesson_id IS NOT NULL) "
            "OR (job_type = 'document_extraction' AND document_id IS NOT NULL) "
            "OR (job_type = 'feedback_analysis' AND feedback_id IS NOT NULL)",
            name="job_type_matches_target",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="attempt_count_non_neg"),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 5", name="max_attempts_range"),
        sa.CheckConstraint("attempt_count <= max_attempts", name="attempt_within_max"),
        sa.CheckConstraint("recovered_count >= 0", name="recovered_count_non_neg"),
        sa.CheckConstraint(
            "status <> 'running' OR "
            "(locked_by IS NOT NULL AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)",
            name="running_requires_lease",
        ),
        sa.CheckConstraint(
            "status <> 'cancelled' OR cancelled_at IS NOT NULL",
            name="cancelled_requires_timestamp",
        ),
    )
    op.create_index(
        "ix_workflow_jobs_claimable",
        "workflow_jobs",
        ["status", "run_after"],
        postgresql_where=sa.text("status IN ('queued', 'retry_scheduled')"),
    )
    op.create_index(
        "ix_workflow_jobs_expired_leases",
        "workflow_jobs",
        ["lease_expires_at"],
        postgresql_where=sa.text("status = 'running'"),
    )
    # Three per-target partial unique indexes for active-job deduplication (DEC-06).
    op.create_index(
        "uq_workflow_jobs_active_lesson",
        "workflow_jobs",
        ["lesson_id", "job_type"],
        unique=True,
        postgresql_where=sa.text(
            "lesson_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')"
        ),
    )
    op.create_index(
        "uq_workflow_jobs_active_document",
        "workflow_jobs",
        ["document_id", "job_type"],
        unique=True,
        postgresql_where=sa.text(
            "document_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')"
        ),
    )
    op.create_index(
        "uq_workflow_jobs_active_feedback",
        "workflow_jobs",
        ["feedback_id", "job_type"],
        unique=True,
        postgresql_where=sa.text(
            "feedback_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')"
        ),
    )
    op.create_index(
        "uq_workflow_jobs_idempotency",
        "workflow_jobs",
        ["owner_user_id", "job_type", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # --- Tier 6: Deferred FK resolving 3-table DDL cycle ---
    op.execute(
        """
        ALTER TABLE personalized_versions
        ADD CONSTRAINT fk_pv_created_by_agent_run
        FOREIGN KEY (created_by_agent_run_id)
        REFERENCES agent_runs (id)
        ON DELETE SET NULL
        """
    )


def downgrade() -> None:
    bind = op.get_bind()

    # Exact reverse order: Tier 6 -> Tier 5 -> Tier 4 -> Tier 3 -> Tier 2 -> Tier 1 -> Tier 0
    op.execute(
        "ALTER TABLE personalized_versions DROP CONSTRAINT IF EXISTS fk_pv_created_by_agent_run"
    )

    # Tier 5
    op.drop_table("workflow_jobs")
    op.drop_table("validation_results")
    op.drop_table("agent_runs")

    # Tier 4
    op.drop_table("learning_progress")
    op.drop_table("feedback")
    op.drop_table("personalized_versions")

    # Tier 3
    op.drop_table("lessons")
    op.drop_table("document_sections")

    # Tier 2
    op.drop_table("documents")
    op.drop_table("learner_profiles")
    op.drop_table("auth_audit_logs")
    op.drop_table("sessions")
    op.drop_table("auth_accounts")

    # Tier 1
    op.drop_table("email_otp_challenges")
    op.drop_table("users")

    # Tier 0: Enums in reverse order
    for name, values in reversed(_ENUM_DEFS):
        _enum(name, values).drop(bind, checkfirst=True)
