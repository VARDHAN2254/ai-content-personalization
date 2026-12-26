"""Pydantic v2 DTOs for Phase 6 feedback, recommendations, and deterministic diffs."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import FeedbackSummaryDto, LearnerProfileDto
from app.schemas.lessons import AsyncJobResponse


class SubmitFeedbackPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    difficulty_rating: int = Field(ge=1, le=5)
    clarity_rating: int = Field(ge=1, le=5)
    usefulness_rating: int = Field(ge=1, le=5)
    written_feedback: str | None = Field(default=None, max_length=2000)


class SubmitFeedbackResponse(BaseModel):
    feedback: FeedbackSummaryDto
    analysis_job: AsyncJobResponse


class FeedbackPage(BaseModel):
    items: list[FeedbackSummaryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class RespondRecommendationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "dismiss"]


class RespondRecommendationResponse(BaseModel):
    feedback_id: UUID
    recommendation_status: Literal["accepted", "dismissed"]
    updated_profile: LearnerProfileDto | None = None


class DiffSegmentDto(BaseModel):
    op: Literal["equal", "insert", "delete"]
    text: str


class DiffBlockDto(BaseModel):
    change_type: Literal["equal", "added", "removed", "modified"]
    base_text: str | None = None
    target_text: str | None = None
    segments: list[DiffSegmentDto]


class DiffSummaryDto(BaseModel):
    added_blocks: int = Field(ge=0)
    removed_blocks: int = Field(ge=0)
    modified_blocks: int = Field(ge=0)


class DiffResponseDto(BaseModel):
    lesson_id: UUID
    base: dict[str, Any]
    target: dict[str, Any]
    summary: DiffSummaryDto
    blocks: list[DiffBlockDto]
    preference_snapshot: dict[str, Any]
    validation_status: Literal["passed", "passed_with_warnings", "failed"]
