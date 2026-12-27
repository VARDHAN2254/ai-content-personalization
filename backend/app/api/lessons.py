"""Mode A lesson generation, re-personalization, version history, and job status endpoints."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_verified_user, require_verified_user_csrf
from app.auth.security import decode_cursor, encode_cursor
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import Lesson, PersonalizedVersion, User, ValidationResult, WorkflowJob
from app.repositories.document_repo import DocumentRepository
from app.repositories.lesson_repo import LessonRepository
from app.schemas.auth import LessonSummaryDto
from app.schemas.documents import CreateDocumentLessonPayload
from app.schemas.feedback import (
    DiffBlockDto,
    DiffResponseDto,
    DiffSegmentDto,
    DiffSummaryDto,
)
from app.schemas.lessons import (
    AsyncJobResponse,
    CreateTopicLessonPayload,
    LessonDetailDto,
    LessonPage,
    PersonalizedVersionDetailDto,
    RePersonalizePayload,
    SafeJobError,
    ValidationSummaryDto,
    VersionPage,
    VersionSummaryDto,
)
from app.services.diff_engine import compute_text_diff
from app.workflows.job_runner import compute_payload_hash, enqueue_lesson_job

router = APIRouter(prefix="/lessons", tags=["Lessons"])

_ALLOWED_LANGUAGES = {"en", "es", "fr", "de", "hi", "pt", "ja", "zh"}


def job_to_response(job: WorkflowJob, *, api_prefix: str = "/api/v1") -> AsyncJobResponse:
    """Serialize WorkflowJob into the canonical AsyncJobResponse contract."""
    if job.lesson_id is not None:
        res_type: Literal["lesson", "document", "feedback"] = "lesson"
        res_id = job.lesson_id
    elif job.document_id is not None:
        res_type = "document"
        res_id = job.document_id
    else:
        if job.feedback_id is None:
            raise ValueError("WorkflowJob missing exclusive-arc target identifier.")
        res_type = "feedback"
        res_id = job.feedback_id

    err: SafeJobError | None = None
    if job.error_code and job.error_message:
        err = SafeJobError(code=job.error_code, message=job.error_message)

    return AsyncJobResponse(
        job_id=job.id,
        resource_type=res_type,
        resource_id=res_id,
        job_type=job.job_type,  # type: ignore[arg-type]
        status=job.status,  # type: ignore[arg-type]
        workflow_step=job.workflow_step,
        attempt_count=job.attempt_count,
        max_attempts=job.max_attempts,
        result_version_id=job.result_version_id,
        created_at=job.created_at,
        updated_at=job.updated_at,
        status_url=f"{api_prefix}/jobs/{job.id}",
        cancel_url=f"{api_prefix}/jobs/{job.id}/cancel",
        error=err,
    )


def _lesson_summary(lesson: Lesson) -> LessonSummaryDto:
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


def _validation_summary(vr: ValidationResult) -> ValidationSummaryDto:
    return ValidationSummaryDto(
        workflow_run_id=vr.workflow_run_id,
        attempt_number=vr.attempt_number,
        overall_status=vr.overall_status,  # type: ignore[arg-type]
        objective_coverage_score=(
            float(vr.objective_coverage_score) if vr.objective_coverage_score is not None else None
        ),
        source_consistency_score=(
            float(vr.source_consistency_score) if vr.source_consistency_score is not None else None
        ),
        difficulty_alignment_score=(
            float(vr.difficulty_alignment_score)
            if vr.difficulty_alignment_score is not None
            else None
        ),
        checks=list(vr.checks),
        unsupported_claims=list(vr.unsupported_claims),
        disclaimer=vr.disclaimer,
        created_at=vr.created_at,
    )


def _version_summary(ver: PersonalizedVersion) -> VersionSummaryDto:
    return VersionSummaryDto(
        id=ver.id,
        lesson_id=ver.lesson_id,
        version_number=ver.version_number,
        revision_count=ver.revision_count,
        preference_snapshot=dict(ver.preference_snapshot),
        created_at=ver.created_at,
    )


def _validate_overrides(lang: str | None) -> None:
    if lang is not None and lang.strip().lower() not in _ALLOWED_LANGUAGES:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Unsupported preferred_language override.",
        )


@router.post("/topic", response_model=AsyncJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_topic_lesson(
    payload: CreateTopicLessonPayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=128)
    ] = None,
) -> AsyncJobResponse:
    """Mode A — Queue topic-based baseline generation and personalization."""
    topic = payload.topic.strip()
    if len(topic) < 3:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Topic must be at least 3 characters.",
        )
    if any(len(obj.strip()) > 200 for obj in payload.learning_objectives):
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Each learning objective must be at most 200 characters.",
        )
    _validate_overrides(
        payload.preference_overrides.preferred_language if payload.preference_overrides else None
    )

    title = (payload.title or f"Understanding {topic}").strip()[:300]
    payload_hash = compute_payload_hash(payload.model_dump(mode="json"))

    repo = LessonRepository(db)
    lesson = repo.create_topic_lesson(owner_user_id=user.id, topic=topic, title=title)
    job, created = enqueue_lesson_job(
        db=db,
        owner_user_id=user.id,
        lesson_id=lesson.id,
        job_type="topic_personalization",
        payload_hash=payload_hash,
        idempotency_key=idempotency_key,
        max_daily_quota=settings.max_daily_lessons_per_user,
    )
    if not created:
        # Discard orphan placeholder lesson created before idempotent replay hit.
        db.delete(lesson)
    db.commit()
    return job_to_response(job, api_prefix=settings.api_prefix)


@router.post(
    "/from-document", response_model=AsyncJobResponse, status_code=status.HTTP_202_ACCEPTED
)
async def create_document_lesson(
    payload: CreateDocumentLessonPayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=128)
    ] = None,
) -> AsyncJobResponse:
    """Mode B — Queue source-grounded lesson personalization from an uploaded document."""
    _validate_overrides(
        payload.preference_overrides.preferred_language if payload.preference_overrides else None
    )
    doc_repo = DocumentRepository(db)
    doc = doc_repo.get_owned_document(document_id=payload.document_id, owner_user_id=user.id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Document not found.")
    if doc.status != "ready":
        raise AppError(
            status_code=422,
            code="DOCUMENT_NOT_READY",
            message="Document extraction must complete before creating a lesson.",
        )

    sections = doc_repo.list_sections(
        document_id=doc.id, limit=200, section_ids=payload.section_ids
    )
    if not sections:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="No matching extracted sections found for this document.",
        )

    baseline_parts = []
    baseline_sections_json = []
    for idx, sec in enumerate(sections):
        heading = sec.heading or f"Section {idx + 1}"
        baseline_parts.append(f"## {heading}\n\n{sec.raw_text}")
        baseline_sections_json.append(
            {
                "section_index": idx,
                "heading": heading,
                "body_markdown": sec.raw_text,
                "source_section_index": sec.section_index,
                "source_page_start": sec.source_page_start,
                "source_page_end": sec.source_page_end,
            }
        )
    title = (payload.title or doc.original_filename.rsplit(".", 1)[0]).strip()[:300]
    baseline_md = f"# {title}\n\n" + "\n\n".join(baseline_parts)
    payload_hash = compute_payload_hash(payload.model_dump(mode="json"))

    lesson = doc_repo.create_document_lesson(
        owner_user_id=user.id,
        document_id=doc.id,
        title=title,
        baseline_content=baseline_md,
        baseline_sections_json=baseline_sections_json,
    )
    job, created = enqueue_lesson_job(
        db=db,
        owner_user_id=user.id,
        lesson_id=lesson.id,
        job_type="document_personalization",
        payload_hash=payload_hash,
        idempotency_key=idempotency_key,
        max_daily_quota=settings.max_daily_lessons_per_user,
    )
    if not created:
        db.delete(lesson)
    db.commit()
    return job_to_response(job, api_prefix=settings.api_prefix)


@router.get("", response_model=LessonPage)
async def list_lessons(
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    source_type: Annotated[Literal["topic", "document"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> LessonPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = LessonRepository(db)
    rows = repo.list_owned_lessons(
        owner_user_id=user.id, limit=limit, source_type=source_type, cursor=decoded
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return LessonPage(
        items=[_lesson_summary(item) for item in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.get("/{lesson_id}", response_model=LessonDetailDto)
async def get_lesson(
    lesson_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> LessonDetailDto:
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    latest_val = repo.get_latest_validation_for_lesson(lesson_id=lesson.id)
    return LessonDetailDto(
        **_lesson_summary(lesson).model_dump(),
        baseline_content=lesson.baseline_content,
        latest_validation_summary=_validation_summary(latest_val) if latest_val else None,
    )


@router.delete("/{lesson_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lesson(
    lesson_id: UUID,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
) -> Response:
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    repo.delete_owned_lesson(lesson=lesson)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{lesson_id}/status", response_model=AsyncJobResponse)
async def get_lesson_latest_job_status(
    lesson_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncJobResponse:
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    job = repo.get_latest_job_for_lesson(lesson_id=lesson.id, owner_user_id=user.id)
    if job is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="No job found for lesson.")
    return job_to_response(job, api_prefix=settings.api_prefix)


@router.post(
    "/{lesson_id}/personalize",
    response_model=AsyncJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def re_personalize_lesson(
    lesson_id: UUID,
    payload: RePersonalizePayload,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=128)
    ] = None,
) -> AsyncJobResponse:
    """Queue a new personalized version reusing the preserved immutable baseline snapshot."""
    _validate_overrides(
        payload.preference_overrides.preferred_language if payload.preference_overrides else None
    )
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    if not lesson.baseline_content:
        if lesson.source_document_deleted_at is not None:
            raise AppError(
                status_code=409,
                code="SOURCE_DOCUMENT_DELETED",
                message="Source document was deleted and no baseline snapshot exists.",
            )
        raise AppError(
            status_code=409,
            code="CONFLICT",
            message="Baseline snapshot is not available for re-personalization.",
        )
    payload_hash = compute_payload_hash(
        {"lesson_id": str(lesson.id), **payload.model_dump(mode="json")}
    )
    job, _ = enqueue_lesson_job(
        db=db,
        owner_user_id=user.id,
        lesson_id=lesson.id,
        job_type="re_personalization",
        payload_hash=payload_hash,
        idempotency_key=idempotency_key,
        max_daily_quota=settings.max_daily_lessons_per_user,
    )
    db.commit()
    return job_to_response(job, api_prefix=settings.api_prefix)


@router.get("/{lesson_id}/versions", response_model=VersionPage)
async def list_lesson_versions(
    lesson_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> VersionPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    rows = repo.list_lesson_versions(lesson_id=lesson.id, limit=limit, cursor=decoded)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return VersionPage(
        items=[_version_summary(v) for v in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.get("/{lesson_id}/versions/{version_id}", response_model=PersonalizedVersionDetailDto)
async def get_lesson_version(
    lesson_id: UUID,
    version_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> PersonalizedVersionDetailDto:
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")
    version = repo.get_lesson_version(lesson_id=lesson.id, version_id=version_id)
    if version is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson version not found.")
    vr = repo.get_validation_for_version(lesson_id=lesson.id, version_id=version.id)
    return PersonalizedVersionDetailDto(
        **_version_summary(version).model_dump(),
        content_markdown=version.content_markdown,
        structured_sections=list(version.structured_sections),
        validation_result=_validation_summary(vr) if vr else None,
    )


@router.get("/{lesson_id}/diff", response_model=DiffResponseDto)
async def get_lesson_diff(
    lesson_id: UUID,
    base: Annotated[str, Query(min_length=1)],
    target: Annotated[UUID, Query()],
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> DiffResponseDto:
    """Deterministic block + inline diff (baseline <-> version OR version <-> version)."""
    repo = LessonRepository(db)
    lesson = repo.get_owned_lesson(lesson_id=lesson_id, owner_user_id=user.id)
    if lesson is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Lesson not found.")

    target_ver = repo.get_lesson_version(lesson_id=lesson.id, version_id=target)
    if target_ver is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Target version not found.")

    if base == "baseline":
        if not lesson.baseline_content:
            raise AppError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="Baseline content is not available for this lesson.",
            )
        base_text = lesson.baseline_content
        base_meta: dict[str, object] = {"kind": "baseline", "label": "Baseline"}
    else:
        try:
            base_uuid = UUID(base)
        except ValueError as exc:
            raise AppError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="Query param 'base' must be 'baseline' or a version UUID.",
            ) from exc
        base_ver = repo.get_lesson_version(lesson_id=lesson.id, version_id=base_uuid)
        if base_ver is None:
            raise AppError(status_code=404, code="NOT_FOUND", message="Base version not found.")
        base_text = base_ver.content_markdown
        base_meta = {
            "kind": "version",
            "id": str(base_ver.id),
            "version_number": base_ver.version_number,
            "label": f"v{base_ver.version_number}",
        }

    computed = compute_text_diff(base_text, target_ver.content_markdown)
    vr = repo.get_validation_for_version(lesson_id=lesson.id, version_id=target_ver.id)
    val_status: Literal["passed", "passed_with_warnings", "failed"] = (
        vr.overall_status if vr is not None else "passed"  # type: ignore[assignment]
    )
    return DiffResponseDto(
        lesson_id=lesson.id,
        base=base_meta,
        target={
            "kind": "version",
            "id": str(target_ver.id),
            "version_number": target_ver.version_number,
            "label": f"v{target_ver.version_number}",
        },
        summary=DiffSummaryDto(
            added_blocks=computed.added_blocks,
            removed_blocks=computed.removed_blocks,
            modified_blocks=computed.modified_blocks,
        ),
        blocks=[
            DiffBlockDto(
                change_type=b.change_type,
                base_text=b.base_text,
                target_text=b.target_text,
                segments=[DiffSegmentDto(op=s.op, text=s.text) for s in b.segments],
            )
            for b in computed.blocks
        ],
        preference_snapshot=dict(target_ver.preference_snapshot),
        validation_status=val_status,
    )
