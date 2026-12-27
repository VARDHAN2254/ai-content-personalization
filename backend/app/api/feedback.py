"""Phase 6 feedback submission, listing, and explicit accept/dismiss endpoints."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.api.learner import _profile_dto
from app.api.lessons import job_to_response
from app.auth.dependencies import require_verified_user, require_verified_user_csrf
from app.auth.security import decode_cursor, encode_cursor
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import Feedback, User
from app.repositories.auth_repo import LearnerRepository
from app.repositories.feedback_repo import FeedbackRepository
from app.repositories.lesson_repo import LessonRepository
from app.schemas.auth import FeedbackSummaryDto
from app.schemas.feedback import (
    FeedbackPage,
    RespondRecommendationPayload,
    RespondRecommendationResponse,
    SubmitFeedbackPayload,
    SubmitFeedbackResponse,
)
from app.workflows.job_runner import compute_payload_hash, enqueue_feedback_analysis_job

router = APIRouter(tags=["Feedback"])

_ALLOWED_PROFILE_FIELDS = frozenset({"learning_level", "explanation_style", "content_length"})
_ALLOWED_LEVELS = frozenset({"beginner", "intermediate", "advanced"})
_ALLOWED_STYLES = frozenset(
    {"concise", "step_by_step", "analogy_rich", "socratic", "example_driven"}
)
_ALLOWED_LENGTHS = frozenset({"short", "medium", "long"})


def _feedback_dto(fb: Feedback) -> FeedbackSummaryDto:
    return FeedbackSummaryDto(
        id=fb.id,
        lesson_id=fb.lesson_id,
        personalized_version_id=fb.personalized_version_id,
        difficulty_rating=fb.difficulty_rating,
        clarity_rating=fb.clarity_rating,
        usefulness_rating=fb.usefulness_rating,
        written_feedback=fb.written_feedback,
        recommended_changes=fb.recommended_changes,
        recommendation_status=fb.recommendation_status,
        recommendation_responded_at=fb.recommendation_responded_at,
        created_at=fb.created_at,
    )


@router.post(
    "/lessons/{lesson_id}/versions/{version_id}/feedback",
    response_model=SubmitFeedbackResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_feedback(
    lesson_id: UUID,
    version_id: UUID,
    payload: SubmitFeedbackPayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=128)
    ] = None,
) -> SubmitFeedbackResponse:
    """Persist feedback immediately (status='none') and enqueue independent feedback_analysis."""
    lesson_repo = LessonRepository(db)
    lesson = lesson_repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    version = lesson_repo.get_lesson_version(lesson_id=lesson.id, version_id=version_id)
    if version is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson version not found.")

    clean_written = (
        payload.written_feedback.strip()
        if payload.written_feedback and payload.written_feedback.strip()
        else None
    )
    fb_repo = FeedbackRepository(db)
    fb = fb_repo.create_feedback(
        user_id=user.id,
        lesson_id=lesson.id,
        personalized_version_id=version.id,
        difficulty_rating=payload.difficulty_rating,
        clarity_rating=payload.clarity_rating,
        usefulness_rating=payload.usefulness_rating,
        written_feedback=clean_written,
    )
    payload_hash = compute_payload_hash(
        {
            "lesson_id": str(lesson.id),
            "version_id": str(version.id),
            **payload.model_dump(mode="json"),
        }
    )
    job, created = enqueue_feedback_analysis_job(
        db=db,
        owner_user_id=user.id,
        feedback_id=fb.id,
        payload_hash=payload_hash,
        idempotency_key=idempotency_key,
    )
    if not created and job.feedback_id is not None and job.feedback_id != fb.id:
        db.delete(fb)
        existing_fb = db.get(Feedback, job.feedback_id)
        db.commit()
        if existing_fb is None:
            raise AppError(status_code=409, code="CONFLICT", message="Idempotent feedback missing.")
        return SubmitFeedbackResponse(
            feedback=_feedback_dto(existing_fb),
            analysis_job=job_to_response(job, api_prefix=settings.api_prefix),
        )
    db.commit()
    return SubmitFeedbackResponse(
        feedback=_feedback_dto(fb),
        analysis_job=job_to_response(job, api_prefix=settings.api_prefix),
    )


@router.get("/lessons/{lesson_id}/feedback", response_model=FeedbackPage)
async def list_lesson_feedback(
    lesson_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> FeedbackPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    lesson_repo = LessonRepository(db)
    lesson = lesson_repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    fb_repo = FeedbackRepository(db)
    rows = fb_repo.list_lesson_feedback(
        user_id=user.id, lesson_id=lesson.id, limit=limit, cursor=decoded
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return FeedbackPage(
        items=[_feedback_dto(item) for item in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.post(
    "/feedback/{feedback_id}/recommendation/respond",
    response_model=RespondRecommendationResponse,
)
async def respond_to_recommendation(
    feedback_id: UUID,
    payload: RespondRecommendationPayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
) -> RespondRecommendationResponse:
    """Explicitly accept or dismiss a pending recommendation (409 on replay)."""
    fb_repo = FeedbackRepository(db)
    fb = fb_repo.get_owned_feedback_for_update(feedback_id=feedback_id, user_id=user.id)
    if fb is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Feedback not found.")

    if fb.recommendation_status in {"accepted", "dismissed"}:
        raise AppError(
            status_code=409,
            code="RECOMMENDATION_ALREADY_RESOLVED",
            message="This recommendation has already been resolved.",
        )
    if fb.recommendation_status != "pending_review" or not fb.recommended_changes:
        raise AppError(
            status_code=409,
            code="CONFLICT",
            message="No pending recommendation is available for this feedback.",
        )

    now = datetime.now(UTC)
    if payload.action == "dismiss":
        fb.recommendation_status = "dismissed"
        fb.recommendation_responded_at = now
        db.commit()
        return RespondRecommendationResponse(
            feedback_id=fb.id,
            recommendation_status="dismissed",
            updated_profile=None,
        )

    # Strict allowlist enforcement: only safe learner preference fields may ever be applied.
    raw_changes = fb.recommended_changes.get("changes", {})
    if not isinstance(raw_changes, dict):
        raise AppError(
            status_code=409,
            code="CONFLICT",
            message="Stored recommendation payload is invalid.",
        )
    learner_repo = LearnerRepository(db)
    profile = learner_repo.get_or_create_profile(user.id)
    for key, value in raw_changes.items():
        if key not in _ALLOWED_PROFILE_FIELDS or not isinstance(value, str):
            continue
        if key == "learning_level" and value in _ALLOWED_LEVELS:
            profile.learning_level = value
        elif key == "explanation_style" and value in _ALLOWED_STYLES:
            profile.explanation_style = value
        elif key == "content_length" and value in _ALLOWED_LENGTHS:
            profile.content_length = value
    profile.updated_at = now
    fb.recommendation_status = "accepted"
    fb.recommendation_responded_at = now
    db.commit()
    return RespondRecommendationResponse(
        feedback_id=fb.id,
        recommendation_status="accepted",
        updated_profile=_profile_dto(user, profile),
    )
