"""Pydantic v2 DTOs for auth, sessions, profile, dashboard, history, and admin endpoints."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

UserRole = Literal["learner", "admin"]
UserStatus = Literal["active", "pending_verification", "suspended", "deleted"]
AuthProvider = Literal["google_oidc", "email_otp"]
OtpPurpose = Literal["login", "email_verification", "account_recovery"]
LearningLevel = Literal["beginner", "intermediate", "advanced"]
ExplanationStyle = Literal[
    "concise", "step_by_step", "analogy_rich", "socratic", "example_driven"
]
ContentLength = Literal["short", "medium", "long"]
ProgressStatus = Literal["not_started", "in_progress", "completed"]
HealthStatus = Literal["ok", "degraded", "unavailable"]


class CsrfResponse(BaseModel):
    csrf_token: str


class OtpRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    purpose: OtpPurpose


class OtpVerifyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    code: str = Field(min_length=6, max_length=8)
    purpose: OtpPurpose


class MessageResponse(BaseModel):
    message: str


class UserSummary(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: UserRole
    status: UserStatus
    email_verified: bool
    created_at: datetime


class AuthMeResponse(BaseModel):
    user: UserSummary
    linked_providers: list[str]


class SessionSummary(BaseModel):
    session_handle_id: UUID
    is_current: bool
    user_agent_summary: str | None = None
    created_at: datetime
    last_seen_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime


class SessionPage(BaseModel):
    items: list[SessionSummary]
    next_cursor: str | None
    has_more: bool
    limit: int


class RevokeAllPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep_current: bool = True


class RevokeAllResponse(BaseModel):
    revoked_count: int


class LearnerProfileDto(BaseModel):
    display_name: str
    learning_level: LearningLevel
    explanation_style: ExplanationStyle
    preferred_language: str
    content_length: ContentLength
    learning_objectives: list[str]
    onboarding_completed: bool
    updated_at: datetime


class LearnerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    learning_level: LearningLevel
    explanation_style: ExplanationStyle
    preferred_language: str = Field(min_length=2, max_length=16)
    content_length: ContentLength
    learning_objectives: list[str] = Field(max_length=10)


class ProgressUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ProgressStatus
    progress_percent: int = Field(ge=0, le=100)
    last_viewed_version_id: UUID | None = None


class ProgressRecordDto(BaseModel):
    lesson_id: UUID
    status: ProgressStatus
    progress_percent: int
    last_viewed_version_id: UUID | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class LessonSummaryDto(BaseModel):
    id: UUID
    source_type: str
    title: str
    workflow_status: str
    current_version_number: int
    source_document_deleted: bool
    created_at: datetime
    updated_at: datetime


class DocumentSummaryDto(BaseModel):
    id: UUID
    original_filename: str
    file_format: str
    file_size_bytes: int
    page_count: int | None = None
    section_count: int
    char_count: int
    status: str
    error_code: str | None = None
    created_at: datetime


class FeedbackSummaryDto(BaseModel):
    id: UUID
    lesson_id: UUID
    personalized_version_id: UUID
    difficulty_rating: int
    clarity_rating: int
    usefulness_rating: int
    written_feedback: str | None = None
    recommended_changes: dict[str, Any] | None = None
    recommendation_status: str
    recommendation_responded_at: datetime | None = None
    created_at: datetime


class LearningHistoryItem(BaseModel):
    lesson: LessonSummaryDto
    progress: ProgressRecordDto


class HistoryPage(BaseModel):
    items: list[LearningHistoryItem]
    next_cursor: str | None
    has_more: bool
    limit: int


class DashboardResponse(BaseModel):
    profile: LearnerProfileDto
    stats: dict[str, int]
    recent_lessons: list[LessonSummaryDto]
    recent_documents: list[DocumentSummaryDto]
    pending_recommendations: list[FeedbackSummaryDto]


class AuditLogEntryDto(BaseModel):
    id: UUID
    occurred_at: datetime
    actor_user_id: UUID | None = None
    target_user_id: UUID | None = None
    event_type: str
    outcome: str
    request_id: str | None = None
    metadata: dict[str, Any]


class AuditLogPage(BaseModel):
    items: list[AuditLogEntryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class AdminUserSummaryDto(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: UserRole
    status: UserStatus
    email_verified: bool
    status_reason: str | None = None
    created_at: datetime


class AdminUserPage(BaseModel):
    items: list[AdminUserSummaryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class AdminUserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["active", "suspended"]
    reason: str = Field(min_length=5, max_length=500)


class AdminAiProviderHealth(BaseModel):
    status: HealthStatus
    configured: bool
    mode: Literal["mock", "live"]


class AdminHealthChecks(BaseModel):
    api: HealthStatus
    database: HealthStatus
    object_storage: HealthStatus
    job_worker: HealthStatus
    ai_provider: AdminAiProviderHealth


class AdminHealthMetrics(BaseModel):
    workflow_failures_24h: int
    queued_jobs: int
    stale_recovered_24h: int


class AdminHealthResponse(BaseModel):
    status: HealthStatus
    timestamp: datetime
    checks: AdminHealthChecks
    metrics: AdminHealthMetrics


class AgentUsageItem(BaseModel):
    agent_name: str
    runs: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


class AdminAiUsageResponse(BaseModel):
    total_runs: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    by_agent: list[AgentUsageItem]
