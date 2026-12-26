"""Least-privilege metadata-only admin endpoints (DEC-11 Option A)."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.dependencies import get_client_ip, require_admin, require_admin_csrf
from app.auth.security import decode_cursor, encode_cursor, hash_ip
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models.entities import User
from app.repositories.auth_repo import AuthRepository, LearnerRepository
from app.schemas.auth import (
    AdminAiProviderHealth,
    AdminAiUsageResponse,
    AdminHealthChecks,
    AdminHealthMetrics,
    AdminHealthResponse,
    AdminUserPage,
    AdminUserStatusUpdate,
    AdminUserSummaryDto,
    AgentUsageItem,
    AuditLogEntryDto,
    AuditLogPage,
    UserStatus,
)

router = APIRouter(prefix="/admin", tags=["Admin"])


def _req_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "req_unknown"))


def _admin_user_dto(user: User) -> AdminUserSummaryDto:
    return AdminUserSummaryDto(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,  # type: ignore[arg-type]
        status=user.status,  # type: ignore[arg-type]
        email_verified=user.email_verified_at is not None,
        status_reason=user.status_reason,
        created_at=user.created_at,
    )


@router.get(
    "/health",
    response_model=AdminHealthResponse,
    dependencies=[Depends(require_admin)],
)
async def admin_health(
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AdminHealthResponse:
    """Canonical admin health status without exposing secrets or hostnames."""
    db_status: Literal["ok", "unavailable"] = "ok"
    workflow_failures_24h = queued_jobs = stale_recovered_24h = 0
    try:
        db.execute(text("SELECT 1"))
        since = datetime.now(UTC) - timedelta(hours=24)
        workflow_failures_24h = int(
            db.execute(
                text(
                    "SELECT count(*) FROM workflow_jobs "
                    "WHERE status IN ('failed', 'timed_out') AND updated_at >= :since"
                ),
                {"since": since},
            ).scalar_one()
        )
        queued_jobs = int(
            db.execute(
                text(
                    "SELECT count(*) FROM workflow_jobs "
                    "WHERE status IN ('queued', 'retry_scheduled')"
                )
            ).scalar_one()
        )
        stale_recovered_24h = int(
            db.execute(
                text(
                    "SELECT coalesce(sum(recovered_count), 0) FROM workflow_jobs "
                    "WHERE updated_at >= :since"
                ),
                {"since": since},
            ).scalar_one()
        )
    except Exception:
        db_status = "unavailable"

    overall: Literal["ok", "degraded", "unavailable"] = (
        "unavailable" if db_status == "unavailable" else "ok"
    )
    if overall == "unavailable":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return AdminHealthResponse(
        status=overall,
        timestamp=datetime.now(UTC),
        checks=AdminHealthChecks(
            api="ok",
            database=db_status,
            object_storage="ok",
            job_worker="ok" if db_status == "ok" else "degraded",
            ai_provider=AdminAiProviderHealth(
                status="ok",
                configured=True,
                mode=settings.ai_provider,
            ),
        ),
        metrics=AdminHealthMetrics(
            workflow_failures_24h=workflow_failures_24h,
            queued_jobs=queued_jobs,
            stale_recovered_24h=stale_recovered_24h,
        ),
    )


@router.get(
    "/audit-logs",
    response_model=AuditLogPage,
    dependencies=[Depends(require_admin)],
)
async def list_audit_logs(
    db: Annotated[Session, Depends(get_db_session)],
    event_type: Annotated[str | None, Query()] = None,
    outcome: Annotated[Literal["success", "failure", "denied"] | None, Query()] = None,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="from")] = None,
    date_to: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> AuditLogPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = AuthRepository(db)
    rows = repo.list_audit_logs(
        limit=limit,
        cursor=decoded,
        event_type=event_type,
        outcome=outcome,
        actor_user_id=actor_user_id,
        date_from=date_from,
        date_to=date_to,
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].occurred_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    items = [
        AuditLogEntryDto(
            id=r.id,
            occurred_at=r.occurred_at,
            actor_user_id=r.actor_user_id,
            target_user_id=r.target_user_id,
            event_type=r.event_type,
            outcome=r.outcome,
            request_id=r.request_id,
            metadata=r.metadata_,
        )
        for r in page_rows
    ]
    return AuditLogPage(items=items, next_cursor=next_cursor, has_more=has_more, limit=limit)


@router.get(
    "/users",
    response_model=AdminUserPage,
    dependencies=[Depends(require_admin)],
)
async def list_users(
    db: Annotated[Session, Depends(get_db_session)],
    status_filter: Annotated[UserStatus | None, Query(alias="status")] = None,
    role: Annotated[Literal["learner", "admin"] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> AdminUserPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = AuthRepository(db)
    rows = repo.list_users_paginated(
        limit=limit, cursor=decoded, status=status_filter, role=role, search=search
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return AdminUserPage(
        items=[_admin_user_dto(u) for u in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.patch("/users/{user_id}/status", response_model=AdminUserSummaryDto)
async def update_user_status(
    request: Request,
    user_id: UUID,
    payload: AdminUserStatusUpdate,
    admin_user: Annotated[User, Depends(require_admin_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AdminUserSummaryDto:
    repo = AuthRepository(db)
    target = repo.get_user_by_id(user_id)
    if target is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="User not found.")

    if payload.status == "suspended":
        if target.id == admin_user.id:
            raise AppError(
                status_code=409,
                code="LAST_ADMIN_PROTECTED",
                message="Administrators cannot suspend their own account.",
            )
        if target.role == "admin" and repo.count_active_admins() <= 1:
            raise AppError(
                status_code=409,
                code="LAST_ADMIN_PROTECTED",
                message="Cannot suspend the last active administrator.",
            )

    now = datetime.now(UTC)
    target.status = payload.status
    target.status_reason = payload.reason.strip()
    target.updated_at = now
    revoked_count = 0
    if payload.status == "suspended":
        revoked_count = repo.revoke_all_user_sessions(user_id=target.id, now=now)
    repo.write_audit_log(
        event_type=f"admin.user_{payload.status}",
        outcome="success",
        actor_user_id=admin_user.id,
        target_user_id=target.id,
        request_id=_req_id(request),
        ip_hash=hash_ip(get_client_ip(request, settings)),
        user_agent=request.headers.get("User-Agent"),
        metadata={"revoked_sessions": revoked_count},
    )
    db.commit()
    return _admin_user_dto(target)


@router.get(
    "/ai-usage",
    response_model=AdminAiUsageResponse,
    dependencies=[Depends(require_admin)],
)
async def admin_ai_usage(
    db: Annotated[Session, Depends(get_db_session)],
    date_from: Annotated[datetime | None, Query(alias="from")] = None,
    date_to: Annotated[datetime | None, Query(alias="to")] = None,
) -> AdminAiUsageResponse:
    repo = LearnerRepository(db)
    total_runs, total_in, total_out, total_cost, by_agent = repo.get_ai_usage_summary(
        date_from=date_from, date_to=date_to
    )
    return AdminAiUsageResponse(
        total_runs=total_runs,
        input_tokens=total_in,
        output_tokens=total_out,
        estimated_cost_usd=total_cost,
        by_agent=[AgentUsageItem(**item) for item in by_agent],
    )
