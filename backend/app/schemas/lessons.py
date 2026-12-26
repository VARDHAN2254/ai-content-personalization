"""Pydantic v2 DTOs for lessons, versions, validation summaries, and async jobs."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.schemas import (
    ContentLength,
    ExplanationStyle,
    LearningLevel,
    ValidationOverallStatus,
)
from app.schemas.auth import LessonSummaryDto

JobResourceType = Literal["lesson", "document", "feedback"]
JobType = Literal[
    "topic_personalization",
    "document_personalization",
    "re_personalization",
    "document_extraction",
    "feedback_analysis",
]
JobStatus = Literal[
    "queued",
    "running",
    "retry_scheduled",
    "completed",
    "failed",
    "timed_out",
    "cancelled",
]


class PreferenceOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learning_level: LearningLevel | None = None
    explanation_style: ExplanationStyle | None = None
    preferred_language: str | None = Field(default=None, min_length=2, max_length=16)
    content_length: ContentLength | None = None


class CreateTopicLessonPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=3, max_length=500)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    learning_objectives: list[str] = Field(default_factory=list, max_length=10)
    preference_overrides: PreferenceOverrides | None = None


class RePersonalizePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preference_overrides: PreferenceOverrides | None = None


class SafeJobError(BaseModel):
    code: str
    message: str


class AsyncJobResponse(BaseModel):
    job_id: UUID
    resource_type: JobResourceType
    resource_id: UUID
    job_type: JobType
    status: JobStatus
    workflow_step: str
    attempt_count: int = Field(ge=0)
    max_attempts: int = Field(ge=1, le=5)
    result_version_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    status_url: str
    cancel_url: str
    error: SafeJobError | None = None


class ValidationSummaryDto(BaseModel):
    workflow_run_id: UUID
    attempt_number: int = Field(ge=1, le=2)
    overall_status: ValidationOverallStatus
    objective_coverage_score: float | None = Field(default=None, ge=0.0, le=1.0)
    source_consistency_score: float | None = Field(default=None, ge=0.0, le=1.0)
    difficulty_alignment_score: float | None = Field(default=None, ge=0.0, le=1.0)
    checks: list[dict[str, Any]]
    unsupported_claims: list[dict[str, Any]]
    disclaimer: str
    created_at: datetime


class LessonDetailDto(LessonSummaryDto):
    baseline_content: str | None = None
    latest_validation_summary: ValidationSummaryDto | None = None


class LessonPage(BaseModel):
    items: list[LessonSummaryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class VersionSummaryDto(BaseModel):
    id: UUID
    lesson_id: UUID
    version_number: int = Field(ge=1)
    revision_count: int = Field(ge=0, le=1)
    preference_snapshot: dict[str, Any]
    created_at: datetime


class VersionPage(BaseModel):
    items: list[VersionSummaryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class PersonalizedVersionDetailDto(VersionSummaryDto):
    content_markdown: str
    structured_sections: list[dict[str, Any]]
    validation_result: ValidationSummaryDto | None = None
