"""Learner profile, dashboard, history, and progress endpoints (strictly owner-scoped)."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_verified_user, require_verified_user_csrf
from app.auth.security import decode_cursor, encode_cursor
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import Document, Feedback, LearnerProfile, Lesson, User
from app.repositories.auth_repo import LearnerRepository
from app.schemas.auth import (
    DashboardResponse,
    DocumentSummaryDto,
    FeedbackSummaryDto,
    HistoryPage,
    LearnerProfileDto,
    LearnerProfileUpdate,
    LearningHistoryItem,
    LessonSummaryDto,
    ProgressRecordDto,
    ProgressStatus,
    ProgressUpdatePayload,
)

router = APIRouter(tags=["Profile"])

_ALLOWED_LANGUAGES = {"en", "es", "fr", "de", "hi", "pt", "ja", "zh"}


def _profile_dto(user: User, profile: LearnerProfile) -> LearnerProfileDto:
    return LearnerProfileDto(
        display_name=user.display_name,
        learning_level=profile.learning_level,  # type: ignore[arg-type]
        explanation_style=profile.explanation_style,  # type: ignore[arg-type]
        preferred_language=profile.preferred_language,
        content_length=profile.content_length,  # type: ignore[arg-type]
        learning_objectives=list(profile.learning_objectives),
        onboarding_completed=profile.onboarding_completed,
        updated_at=profile.updated_at,
    )


def _lesson_dto(lesson: Lesson) -> LessonSummaryDto:
    return LessonSummaryDto(
        id=lesson.id,
        source_type=lesson.source_type,
        title=lesson.title,
        workflow_status=lesson.workflow_status,
        current_version_number=lesson.current_version_number,
        source_document_deleted=lesson.source_document_deleted_at is not None,
        created_at=lesson.created_at,
        updated_at=lesson.updated_at,
    )


def _doc_dto(doc: Document) -> DocumentSummaryDto:
    return DocumentSummaryDto(
        id=doc.id,
        original_filename=doc.original_filename,
        file_format=doc.file_format,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        section_count=doc.section_count,
        char_count=doc.char_count,
        status=doc.status,
        error_code=doc.error_code,
        created_at=doc.created_at,
    )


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


@router.get("/profile", response_model=LearnerProfileDto)
async def get_profile(
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> LearnerProfileDto:
    repo = LearnerRepository(db)
    profile = repo.get_or_create_profile(user.id)
    db.commit()
    return _profile_dto(user, profile)


@router.put("/profile", response_model=LearnerProfileDto)
async def update_profile(
    payload: LearnerProfileUpdate,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
) -> LearnerProfileDto:
    lang = payload.preferred_language.strip().lower()
    if lang not in _ALLOWED_LANGUAGES:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Unsupported preferred_language.",
            details=[{"field": "preferred_language", "issue": "must be an allowlisted ISO code"}],
        )
    cleaned_objectives = [obj.strip() for obj in payload.learning_objectives if obj.strip()]
    if any(len(obj) > 200 for obj in cleaned_objectives):
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Each learning objective must be at most 200 characters.",
        )

    repo = LearnerRepository(db)
    profile = repo.get_or_create_profile(user.id)
    if payload.display_name is not None:
        user.display_name = payload.display_name.strip()
        user.updated_at = datetime.now(UTC)
    profile.learning_level = payload.learning_level
    profile.explanation_style = payload.explanation_style
    profile.preferred_language = lang
    profile.content_length = payload.content_length
    profile.learning_objectives = cleaned_objectives
    profile.onboarding_completed = True
    profile.updated_at = datetime.now(UTC)
    db.commit()
    return _profile_dto(user, profile)


@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> DashboardResponse:
    repo = LearnerRepository(db)
    profile = repo.get_or_create_profile(user.id)
    db.commit()
    return DashboardResponse(
        profile=_profile_dto(user, profile),
        stats=repo.get_dashboard_stats(owner_user_id=user.id),
        recent_lessons=[_lesson_dto(x) for x in repo.get_recent_lessons(owner_user_id=user.id)],
        recent_documents=[_doc_dto(x) for x in repo.get_recent_documents(owner_user_id=user.id)],
        pending_recommendations=[
            _feedback_dto(x) for x in repo.get_pending_recommendations(user_id=user.id)
        ],
    )


@router.get("/history", response_model=HistoryPage)
async def get_history(
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    status: Annotated[ProgressStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> HistoryPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = LearnerRepository(db)
    rows = repo.list_history(owner_user_id=user.id, limit=limit, status=status, cursor=decoded)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1][0].created_at, item_id=page_rows[-1][0].id)
        if has_more and page_rows
        else None
    )
    items = [
        LearningHistoryItem(
            lesson=_lesson_dto(lesson),
            progress=ProgressRecordDto(
                lesson_id=lesson.id,
                status=(prog.status if prog else "not_started"),  # type: ignore[arg-type]
                progress_percent=(prog.progress_percent if prog else 0),
                last_viewed_version_id=(prog.last_viewed_version_id if prog else None),
                started_at=(prog.started_at if prog else None),
                completed_at=(prog.completed_at if prog else None),
                updated_at=(prog.updated_at if prog else lesson.updated_at),
            ),
        )
        for lesson, prog in page_rows
    ]
    return HistoryPage(items=items, next_cursor=next_cursor, has_more=has_more, limit=limit)


@router.put("/lessons/{lesson_id}/progress", response_model=ProgressRecordDto)
async def update_lesson_progress(
    lesson_id: UUID,
    payload: ProgressUpdatePayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
) -> ProgressRecordDto:
    repo = LearnerRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    try:
        rec = repo.upsert_progress(
            user_id=user.id,
            lesson_id=lesson_id,
            status=payload.status,
            progress_percent=payload.progress_percent,
            last_viewed_version_id=payload.last_viewed_version_id,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Invalid progress reference for lesson.",
        ) from exc
    return ProgressRecordDto(
        lesson_id=rec.lesson_id,
        status=rec.status,  # type: ignore[arg-type]
        progress_percent=rec.progress_percent,
        last_viewed_version_id=rec.last_viewed_version_id,
        started_at=rec.started_at,
        completed_at=rec.completed_at,
        updated_at=rec.updated_at,
    )
