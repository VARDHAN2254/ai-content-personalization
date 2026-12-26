"""Owner-scoped asynchronous workflow job polling and cancellation endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.lessons import job_to_response
from app.auth.dependencies import require_verified_user, require_verified_user_csrf
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import User
from app.repositories.lesson_repo import LessonRepository
from app.schemas.lessons import AsyncJobResponse
from app.workflows.job_runner import request_cancel_job

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("/{job_id}", response_model=AsyncJobResponse)
async def get_job_status(
    job_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncJobResponse:
    repo = LessonRepository(db)
    job = repo.get_owned_job(job_id=job_id, owner_user_id=user.id)
    if job is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Job not found.")
    return job_to_response(job, api_prefix=settings.api_prefix)


@router.post("/{job_id}/cancel", response_model=AsyncJobResponse)
async def cancel_job(
    job_id: UUID,
    response: Response,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncJobResponse:
    job, accepted_async = request_cancel_job(
        db=db, job_id=job_id, owner_user_id=user.id
    )
    response.status_code = status.HTTP_202_ACCEPTED if accepted_async else status.HTTP_200_OK
    return job_to_response(job, api_prefix=settings.api_prefix)
