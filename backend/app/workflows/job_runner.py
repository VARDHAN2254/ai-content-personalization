"""Durable PostgreSQL-backed workflow_jobs runner (DEC-06 Option B)."""

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.entities import Lesson, PersonalizedVersion, ValidationResult, WorkflowJob

LEASE_SECONDS = 150
HEARTBEAT_INTERVAL_SECONDS = 30
IDEMPOTENCY_TTL_HOURS = 24
MAX_INFRA_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (5, 20)
TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "timed_out", "cancelled"})
LESSON_QUOTA_JOB_TYPES = (
    "topic_personalization",
    "document_personalization",
    "re_personalization",
)


@dataclass(frozen=True)
class ClaimedJob:
    """Snapshot of a workflow_job atomically claimed by a worker lease."""

    id: UUID
    workflow_run_id: UUID
    owner_user_id: UUID
    lesson_id: UUID | None
    document_id: UUID | None
    feedback_id: UUID | None
    job_type: str
    attempt_count: int
    max_attempts: int
    lease_token: UUID
    locked_by: str


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest for Idempotency-Key conflict detection."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc_now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(UTC)


def count_recent_lesson_jobs(
    *, db: Session, owner_user_id: UUID, now: datetime | None = None
) -> int:
    """Count non-cancelled lesson generation jobs in the trailing 24 hours for quota checks."""
    ref = _utc_now(now)
    since = ref - timedelta(hours=24)
    stmt = (
        select(func.count())
        .select_from(WorkflowJob)
        .where(
            WorkflowJob.owner_user_id == owner_user_id,
            WorkflowJob.job_type.in_(LESSON_QUOTA_JOB_TYPES),
            WorkflowJob.status != "cancelled",
            WorkflowJob.created_at >= since,
        )
    )
    return int(db.execute(stmt).scalar_one())


def _find_idempotent_job(
    *, db: Session, owner_user_id: UUID, job_type: str, idempotency_key: str
) -> WorkflowJob | None:
    return db.execute(
        select(WorkflowJob).where(
            WorkflowJob.owner_user_id == owner_user_id,
            WorkflowJob.job_type == job_type,
            WorkflowJob.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()


def _clear_expired_idempotency(
    *, db: Session, job_id: UUID, now: datetime
) -> int:
    result = db.execute(
        text(
            """
            UPDATE workflow_jobs
            SET idempotency_key = NULL,
                request_payload_hash = NULL,
                idempotency_expires_at = NULL,
                updated_at = :now
            WHERE id = :job_id
              AND idempotency_expires_at IS NOT NULL
              AND idempotency_expires_at <= :now
            """
        ),
        {"job_id": job_id, "now": now},
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def enqueue_lesson_job(
    *,
    db: Session,
    owner_user_id: UUID,
    lesson_id: UUID,
    job_type: str,
    payload_hash: str,
    idempotency_key: str | None = None,
    max_attempts: int = MAX_INFRA_ATTEMPTS,
    max_daily_quota: int = 20,
    now: datetime | None = None,
) -> tuple[WorkflowJob, bool]:
    """Enqueue a lesson generation job with daily quota, cooperative 24h idempotency & CAS.

    Returns ``(job, created)``. When an unexpired matching Idempotency-Key exists,
    returns ``(existing_job, False)`` without consuming extra quota.
    """
    ref = _utc_now(now)
    clean_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    if clean_key is not None:
        existing = _find_idempotent_job(
            db=db, owner_user_id=owner_user_id, job_type=job_type, idempotency_key=clean_key
        )
        if existing is not None:
            if existing.idempotency_expires_at is None or existing.idempotency_expires_at > ref:
                if existing.request_payload_hash != payload_hash:
                    raise AppError(
                        status_code=422,
                        code="IDEMPOTENCY_KEY_CONFLICT",
                        message=(
                            "Idempotency-Key was already used with a different request payload."
                        ),
                    )
                return existing, False
            _clear_expired_idempotency(db=db, job_id=existing.id, now=ref)
            db.flush()

    used = count_recent_lesson_jobs(db=db, owner_user_id=owner_user_id, now=ref)
    if used >= max_daily_quota:
        raise AppError(
            status_code=429,
            code="QUOTA_EXCEEDED",
            message="Daily lesson generation quota exceeded.",
        )

    expires_at = ref + timedelta(hours=IDEMPOTENCY_TTL_HOURS) if clean_key else None
    for attempt in range(2):
        job = WorkflowJob(
            workflow_run_id=uuid4(),
            owner_user_id=owner_user_id,
            lesson_id=lesson_id,
            job_type=job_type,
            status="queued",
            workflow_step="pending",
            idempotency_key=clean_key,
            request_payload_hash=payload_hash if clean_key else None,
            idempotency_expires_at=expires_at,
            attempt_count=0,
            max_attempts=max_attempts,
            run_after=ref,
            created_at=ref,
            updated_at=ref,
        )
        try:
            with db.begin_nested():
                db.add(job)
                db.flush()
            return job, True
        except IntegrityError as exc:
            err_text = str(exc.orig).lower()
            if "uq_workflow_jobs_idempotency" in err_text and clean_key is not None:
                existing = _find_idempotent_job(
                    db=db,
                    owner_user_id=owner_user_id,
                    job_type=job_type,
                    idempotency_key=clean_key,
                )
                if existing is not None:
                    if (
                        existing.idempotency_expires_at is None
                        or existing.idempotency_expires_at > ref
                    ):
                        if existing.request_payload_hash != payload_hash:
                            raise AppError(
                                status_code=422,
                                code="IDEMPOTENCY_KEY_CONFLICT",
                                message=(
                                    "Idempotency-Key was already used with a "
                                    "different request payload."
                                ),
                            ) from exc
                        return existing, False
                    if attempt == 0:
                        _clear_expired_idempotency(db=db, job_id=existing.id, now=ref)
                        db.flush()
                        continue
            if "uq_workflow_jobs_active_lesson" in err_text:
                raise AppError(
                    status_code=409,
                    code="CONFLICT",
                    message="An active personalization job is already running for this lesson.",
                ) from exc
            raise

    raise AppError(
        status_code=409,
        code="CONFLICT",
        message="Unable to enqueue job due to concurrent idempotency collision.",
    )


def enqueue_document_extraction_job(
    *,
    db: Session,
    owner_user_id: UUID,
    document_id: UUID,
    payload_hash: str,
    idempotency_key: str | None = None,
    max_attempts: int = MAX_INFRA_ATTEMPTS,
    now: datetime | None = None,
) -> tuple[WorkflowJob, bool]:
    """Enqueue an async document_extraction job using exclusive-arc document_id FK."""
    ref = _utc_now(now)
    clean_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    if clean_key is not None:
        existing = _find_idempotent_job(
            db=db,
            owner_user_id=owner_user_id,
            job_type="document_extraction",
            idempotency_key=clean_key,
        )
        if existing is not None:
            if existing.idempotency_expires_at is None or existing.idempotency_expires_at > ref:
                if existing.request_payload_hash != payload_hash:
                    raise AppError(
                        status_code=422,
                        code="IDEMPOTENCY_KEY_CONFLICT",
                        message=(
                            "Idempotency-Key was already used with a different request payload."
                        ),
                    )
                return existing, False
            _clear_expired_idempotency(db=db, job_id=existing.id, now=ref)
            db.flush()

    expires_at = ref + timedelta(hours=IDEMPOTENCY_TTL_HOURS) if clean_key else None
    job = WorkflowJob(
        workflow_run_id=uuid4(),
        owner_user_id=owner_user_id,
        document_id=document_id,
        job_type="document_extraction",
        status="queued",
        workflow_step="pending",
        idempotency_key=clean_key,
        request_payload_hash=payload_hash if clean_key else None,
        idempotency_expires_at=expires_at,
        attempt_count=0,
        max_attempts=max_attempts,
        run_after=ref,
        created_at=ref,
        updated_at=ref,
    )
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
        return job, True
    except IntegrityError as exc:
        err_text = str(exc.orig).lower()
        if "uq_workflow_jobs_active_document" in err_text:
            raise AppError(
                status_code=409,
                code="CONFLICT",
                message="An extraction job is already active for this document.",
            ) from exc
        raise


def enqueue_feedback_analysis_job(
    *,
    db: Session,
    owner_user_id: UUID,
    feedback_id: UUID,
    payload_hash: str,
    idempotency_key: str | None = None,
    max_attempts: int = MAX_INFRA_ATTEMPTS,
    now: datetime | None = None,
) -> tuple[WorkflowJob, bool]:
    """Enqueue an async feedback_analysis job using exclusive-arc feedback_id FK."""
    ref = _utc_now(now)
    clean_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    if clean_key is not None:
        existing = _find_idempotent_job(
            db=db,
            owner_user_id=owner_user_id,
            job_type="feedback_analysis",
            idempotency_key=clean_key,
        )
        if existing is not None:
            if existing.idempotency_expires_at is None or existing.idempotency_expires_at > ref:
                if existing.request_payload_hash != payload_hash:
                    raise AppError(
                        status_code=422,
                        code="IDEMPOTENCY_KEY_CONFLICT",
                        message=(
                            "Idempotency-Key was already used with a different request payload."
                        ),
                    )
                return existing, False
            _clear_expired_idempotency(db=db, job_id=existing.id, now=ref)
            db.flush()

    expires_at = ref + timedelta(hours=IDEMPOTENCY_TTL_HOURS) if clean_key else None
    job = WorkflowJob(
        workflow_run_id=uuid4(),
        owner_user_id=owner_user_id,
        feedback_id=feedback_id,
        job_type="feedback_analysis",
        status="queued",
        workflow_step="pending",
        idempotency_key=clean_key,
        request_payload_hash=payload_hash if clean_key else None,
        idempotency_expires_at=expires_at,
        attempt_count=0,
        max_attempts=max_attempts,
        run_after=ref,
        created_at=ref,
        updated_at=ref,
    )
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
        return job, True
    except IntegrityError as exc:
        err_text = str(exc.orig).lower()
        if "uq_workflow_jobs_active_feedback" in err_text:
            raise AppError(
                status_code=409,
                code="CONFLICT",
                message="Feedback analysis is already queued for this feedback entry.",
            ) from exc
        raise


def claim_next_job(
    *,
    db: Session,
    worker_id: str,
    now: datetime | None = None,
    lease_seconds: int = LEASE_SECONDS,
) -> ClaimedJob | None:
    """Atomically claim one eligible job using SELECT ... FOR UPDATE SKIP LOCKED."""
    ref = _utc_now(now)
    lease_token = uuid4()
    lease_expires_at = ref + timedelta(seconds=lease_seconds)

    row = db.execute(
        text(
            """
            WITH candidate AS (
                SELECT id
                FROM workflow_jobs
                WHERE status IN ('queued', 'retry_scheduled')
                  AND run_after <= :now
                ORDER BY run_after ASC, created_at ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE workflow_jobs AS j
            SET status = 'running',
                locked_by = :worker_id,
                lease_token = :lease_token,
                lease_expires_at = :lease_expires_at,
                heartbeat_at = :now,
                attempt_count = j.attempt_count + 1,
                updated_at = :now
            FROM candidate
            WHERE j.id = candidate.id
            RETURNING
                j.id,
                j.workflow_run_id,
                j.owner_user_id,
                j.lesson_id,
                j.document_id,
                j.feedback_id,
                j.job_type,
                j.attempt_count,
                j.max_attempts,
                j.lease_token,
                j.locked_by
            """
        ),
        {
            "now": ref,
            "worker_id": worker_id[:128],
            "lease_token": lease_token,
            "lease_expires_at": lease_expires_at,
        },
    ).mappings().first()
    if row is None:
        return None
    claimed = ClaimedJob(
        id=row["id"],
        workflow_run_id=row["workflow_run_id"],
        owner_user_id=row["owner_user_id"],
        lesson_id=row["lesson_id"],
        document_id=row["document_id"],
        feedback_id=row["feedback_id"],
        job_type=str(row["job_type"]),
        attempt_count=int(row["attempt_count"]),
        max_attempts=int(row["max_attempts"]),
        lease_token=row["lease_token"],
        locked_by=str(row["locked_by"]),
    )
    db.commit()
    db.expire_all()
    return claimed


def renew_lease(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    now: datetime | None = None,
    lease_seconds: int = LEASE_SECONDS,
) -> bool:
    """Extend heartbeat and lease expiry using CAS on lease_token."""
    ref = _utc_now(now)
    result = db.execute(
        text(
            """
            UPDATE workflow_jobs
            SET heartbeat_at = :now,
                lease_expires_at = :lease_expires_at,
                updated_at = :now
            WHERE id = :job_id
              AND status = 'running'
              AND lease_token = :lease_token
            """
        ),
        {
            "job_id": job_id,
            "lease_token": lease_token,
            "now": ref,
            "lease_expires_at": ref + timedelta(seconds=lease_seconds),
        },
    )
    ok = int(result.rowcount or 0) == 1  # type: ignore[attr-defined]
    db.commit()
    db.expire_all()
    return ok


def update_job_step(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    workflow_step: str,
    lesson_id: UUID | None = None,
    now: datetime | None = None,
) -> bool:
    """Advance job & lesson workflow_step guarded by lease_token CAS."""
    ref = _utc_now(now)
    result = db.execute(
        text(
            """
            UPDATE workflow_jobs
            SET workflow_step = :step,
                heartbeat_at = :now,
                updated_at = :now
            WHERE id = :job_id
              AND status = 'running'
              AND lease_token = :lease_token
            """
        ),
        {"job_id": job_id, "lease_token": lease_token, "step": workflow_step, "now": ref},
    )
    if int(result.rowcount or 0) != 1:  # type: ignore[attr-defined]
        db.rollback()
        return False
    if lesson_id is not None:
        db.execute(
            text(
                """
                UPDATE lessons
                SET workflow_status = CAST(:step AS workflow_status),
                    updated_at = :now
                WHERE id = :lesson_id
                """
            ),
            {"lesson_id": lesson_id, "step": workflow_step, "now": ref},
        )
    db.commit()
    db.expire_all()
    return True


def is_cancel_requested(*, db: Session, job_id: UUID, lease_token: UUID) -> bool:
    """Check whether the owning user requested cancellation on the active lease."""
    val = db.execute(
        text(
            """
            SELECT cancel_requested_at
            FROM workflow_jobs
            WHERE id = :job_id
              AND status = 'running'
              AND lease_token = :lease_token
            """
        ),
        {"job_id": job_id, "lease_token": lease_token},
    ).scalar_one_or_none()
    return val is not None


def mark_job_cancelled(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    lesson_id: UUID | None = None,
    now: datetime | None = None,
) -> bool:
    """Finalize cooperative cancellation guarded by lease_token CAS (no partial versions)."""
    ref = _utc_now(now)
    result = db.execute(
        text(
            """
            UPDATE workflow_jobs
            SET status = 'cancelled',
                workflow_step = 'cancelled',
                cancelled_at = COALESCE(cancelled_at, :now),
                completed_at = :now,
                locked_by = NULL,
                lease_token = NULL,
                lease_expires_at = NULL,
                error_code = 'CANCELLED_BY_USER',
                error_message = 'Job cancelled by user.',
                updated_at = :now
            WHERE id = :job_id
              AND status = 'running'
              AND lease_token = :lease_token
            """
        ),
        {"job_id": job_id, "lease_token": lease_token, "now": ref},
    )
    if int(result.rowcount or 0) != 1:  # type: ignore[attr-defined]
        db.rollback()
        return False
    if lesson_id is not None:
        db.execute(
            text(
                """
                UPDATE lessons
                SET workflow_status = 'cancelled',
                    workflow_error_code = NULL,
                    workflow_error_message = NULL,
                    updated_at = :now
                WHERE id = :lesson_id
                """
            ),
            {"lesson_id": lesson_id, "now": ref},
        )
    db.commit()
    return True


def _backoff_delay(attempt_count: int) -> timedelta:
    idx = max(0, min(attempt_count - 1, len(RETRY_BACKOFF_SECONDS) - 1))
    base = RETRY_BACKOFF_SECONDS[idx]
    jitter = secrets.randbelow(4)  # 0..3s jitter
    return timedelta(seconds=base + jitter)


def schedule_retry_or_fail(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    lesson_id: UUID | None,
    error_code: str,
    error_message: str,
    retryable: bool,
    terminal_status: str = "failed",
    now: datetime | None = None,
) -> str | None:
    """Retry transient failures with backoff or terminate the job (CAS on lease_token)."""
    ref = _utc_now(now)
    row = db.execute(
        text(
            """
            SELECT attempt_count, max_attempts
            FROM workflow_jobs
            WHERE id = :job_id
              AND status = 'running'
              AND lease_token = :lease_token
            FOR UPDATE
            """
        ),
        {"job_id": job_id, "lease_token": lease_token},
    ).mappings().first()
    if row is None:
        db.rollback()
        return None

    attempt_count = int(row["attempt_count"])
    max_attempts = int(row["max_attempts"])
    safe_code = error_code[:64]
    safe_msg = error_message[:300]

    if retryable and attempt_count < max_attempts:
        run_after = ref + _backoff_delay(attempt_count)
        db.execute(
            text(
                """
                UPDATE workflow_jobs
                SET status = 'retry_scheduled',
                    workflow_step = 'pending',
                    run_after = :run_after,
                    locked_by = NULL,
                    lease_token = NULL,
                    lease_expires_at = NULL,
                    error_code = :err_code,
                    error_message = :err_msg,
                    updated_at = :now
                WHERE id = :job_id
                  AND lease_token = :lease_token
                """
            ),
            {
                "job_id": job_id,
                "lease_token": lease_token,
                "run_after": run_after,
                "err_code": safe_code,
                "err_msg": safe_msg,
                "now": ref,
            },
        )
        db.commit()
        db.expire_all()
        return "retry_scheduled"

    final_state = "timed_out" if terminal_status == "timed_out" else "failed"
    db.execute(
        text(
            """
            UPDATE workflow_jobs
            SET status = CAST(:final_state AS job_status),
                workflow_step = :final_state,
                completed_at = :now,
                locked_by = NULL,
                lease_token = NULL,
                lease_expires_at = NULL,
                error_code = :err_code,
                error_message = :err_msg,
                updated_at = :now
            WHERE id = :job_id
              AND lease_token = :lease_token
            """
        ),
        {
            "job_id": job_id,
            "lease_token": lease_token,
            "final_state": final_state,
            "err_code": safe_code,
            "err_msg": safe_msg,
            "now": ref,
        },
    )
    if lesson_id is not None:
        db.execute(
            text(
                """
                UPDATE lessons
                SET workflow_status = CAST(:final_state AS workflow_status),
                    workflow_error_code = :err_code,
                    workflow_error_message = :err_msg,
                    updated_at = :now
                WHERE id = :lesson_id
                """
            ),
            {
                "lesson_id": lesson_id,
                "final_state": final_state,
                "err_code": safe_code,
                "err_msg": safe_msg,
                "now": ref,
            },
        )
    db.commit()
    db.expire_all()
    return final_state


def sweep_expired_leases(
    *, db: Session, now: datetime | None = None, limit: int = 50
) -> int:
    """Recover crashed workers whose leases expired (retry or terminate cleanly)."""
    ref = _utc_now(now)
    rows = db.execute(
        text(
            """
            SELECT id, lesson_id, attempt_count, max_attempts
            FROM workflow_jobs
            WHERE status = 'running'
              AND lease_expires_at < :now
            ORDER BY lease_expires_at ASC
            LIMIT :limit
            FOR UPDATE SKIP LOCKED
            """
        ),
        {"now": ref, "limit": limit},
    ).mappings().all()

    recovered = 0
    for row in rows:
        job_id = row["id"]
        lesson_id = row["lesson_id"]
        attempt_count = int(row["attempt_count"])
        max_attempts = int(row["max_attempts"])
        if attempt_count < max_attempts:
            db.execute(
                text(
                    """
                    UPDATE workflow_jobs
                    SET status = 'retry_scheduled',
                        workflow_step = 'pending',
                        recovered_count = recovered_count + 1,
                        run_after = :now,
                        locked_by = NULL,
                        lease_token = NULL,
                        lease_expires_at = NULL,
                        error_code = 'WORKER_LEASE_EXPIRED',
                        error_message = 'Worker lease expired; job rescheduled for recovery.',
                        updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"job_id": job_id, "now": ref},
            )
        else:
            db.execute(
                text(
                    """
                    UPDATE workflow_jobs
                    SET status = 'timed_out',
                        workflow_step = 'timed_out',
                        recovered_count = recovered_count + 1,
                        completed_at = :now,
                        locked_by = NULL,
                        lease_token = NULL,
                        lease_expires_at = NULL,
                        error_code = 'WORKER_LEASE_EXPIRED',
                        error_message = 'Worker lease expired after maximum retry attempts.',
                        updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"job_id": job_id, "now": ref},
            )
            if lesson_id is not None:
                db.execute(
                    text(
                        """
                        UPDATE lessons
                        SET workflow_status = 'timed_out',
                            workflow_error_code = 'WORKER_LEASE_EXPIRED',
                            workflow_error_message =
                                'Worker lease expired after maximum retry attempts.',
                            updated_at = :now
                        WHERE id = :lesson_id
                        """
                    ),
                    {"lesson_id": lesson_id, "now": ref},
                )
        recovered += 1
    db.commit()
    db.expire_all()
    return recovered


def purge_expired_idempotency_keys(
    *, db: Session, now: datetime | None = None, batch_size: int = 500
) -> int:
    """Clear expired Idempotency-Key fields in bounded batches for retention hygiene."""
    ref = _utc_now(now)
    result = db.execute(
        text(
            """
            WITH expired AS (
                SELECT id
                FROM workflow_jobs
                WHERE idempotency_key IS NOT NULL
                  AND idempotency_expires_at IS NOT NULL
                  AND idempotency_expires_at <= :now
                LIMIT :batch_size
            )
            UPDATE workflow_jobs AS j
            SET idempotency_key = NULL,
                request_payload_hash = NULL,
                idempotency_expires_at = NULL,
                updated_at = :now
            FROM expired
            WHERE j.id = expired.id
            """
        ),
        {"now": ref, "batch_size": batch_size},
    )
    count = int(result.rowcount or 0)  # type: ignore[attr-defined]
    db.commit()
    return count


def request_cancel_job(
    *,
    db: Session,
    job_id: UUID,
    owner_user_id: UUID,
    now: datetime | None = None,
) -> tuple[WorkflowJob, bool]:
    """Cancel an owned job. Returns ``(job, accepted_async)`` (False => 200, True => 202)."""
    ref = _utc_now(now)
    job = db.execute(
        select(WorkflowJob)
        .where(WorkflowJob.id == job_id, WorkflowJob.owner_user_id == owner_user_id)
        .with_for_update()
    ).scalar_one_or_none()
    if job is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Job not found.")

    if job.status in TERMINAL_JOB_STATUSES:
        return job, False

    if job.status in {"queued", "retry_scheduled"}:
        job.status = "cancelled"
        job.workflow_step = "cancelled"
        job.cancel_requested_at = job.cancel_requested_at or ref
        job.cancelled_at = ref
        job.completed_at = ref
        job.locked_by = None
        job.lease_token = None
        job.lease_expires_at = None
        job.error_code = "CANCELLED_BY_USER"
        job.error_message = "Job cancelled by user."
        job.updated_at = ref
        if job.lesson_id is not None:
            lesson = db.get(Lesson, job.lesson_id)
            if lesson is not None:
                lesson.workflow_status = "cancelled"
                lesson.workflow_error_code = None
                lesson.workflow_error_message = None
                lesson.updated_at = ref
        db.commit()
        return job, False

    job.cancel_requested_at = job.cancel_requested_at or ref
    job.updated_at = ref
    db.commit()
    return job, True


def persist_completed_lesson_tx(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    lesson_id: UUID,
    workflow_run_id: UUID,
    lesson_title: str,
    baseline_content: str | None,
    baseline_sections_json: Any | None,
    content_markdown: str,
    structured_sections: list[dict[str, Any]],
    preference_snapshot: dict[str, Any],
    revision_count: int,
    delivery_agent_run_id: UUID | None,
    validation_agent_run_id: UUID | None,
    validation_attempt_number: int,
    validation_overall_status: str,
    objective_coverage_score: float | None,
    source_consistency_score: float | None,
    difficulty_alignment_score: float | None,
    validation_checks: list[dict[str, Any]],
    unsupported_claims: list[dict[str, Any]],
    disclaimer: str,
    now: datetime | None = None,
) -> PersonalizedVersion | None:
    """Atomically persist version, validation, lesson & job completion (CAS + cancel guard)."""
    if validation_overall_status == "failed":
        raise ValueError("Refusing to persist personalized_version for failed validation.")

    ref = _utc_now(now)
    job = db.execute(
        select(WorkflowJob)
        .where(
            WorkflowJob.id == job_id,
            WorkflowJob.status == "running",
            WorkflowJob.lease_token == lease_token,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if job is None:
        db.rollback()
        return None
    if job.cancel_requested_at is not None:
        db.rollback()
        mark_job_cancelled(
            db=db, job_id=job_id, lease_token=lease_token, lesson_id=lesson_id, now=ref
        )
        return None

    lesson = db.execute(
        select(Lesson).where(Lesson.id == lesson_id).with_for_update()
    ).scalar_one()

    max_ver = int(
        db.execute(
            select(func.coalesce(func.max(PersonalizedVersion.version_number), 0)).where(
                PersonalizedVersion.lesson_id == lesson_id
            )
        ).scalar_one()
    )
    next_version_number = max_ver + 1

    pv = PersonalizedVersion(
        lesson_id=lesson_id,
        version_number=next_version_number,
        preference_snapshot=preference_snapshot,
        content_markdown=content_markdown,
        structured_sections=structured_sections,
        revision_count=revision_count,
        created_by_agent_run_id=delivery_agent_run_id,
        created_at=ref,
    )
    db.add(pv)
    db.flush()

    vr = ValidationResult(
        workflow_run_id=workflow_run_id,
        attempt_number=validation_attempt_number,
        personalized_version_id=pv.id,
        lesson_id=lesson_id,
        agent_run_id=validation_agent_run_id,
        overall_status=validation_overall_status,
        objective_coverage_score=(
            Decimal(f"{objective_coverage_score:.3f}")
            if objective_coverage_score is not None
            else None
        ),
        source_consistency_score=(
            Decimal(f"{source_consistency_score:.3f}")
            if source_consistency_score is not None
            else None
        ),
        difficulty_alignment_score=(
            Decimal(f"{difficulty_alignment_score:.3f}")
            if difficulty_alignment_score is not None
            else None
        ),
        checks=validation_checks,
        unsupported_claims=unsupported_claims,
        disclaimer=disclaimer[:300],
        created_at=ref,
    )
    db.add(vr)

    lesson.title = lesson_title[:300]
    if lesson.baseline_content is None and baseline_content is not None:
        lesson.baseline_content = baseline_content
    if lesson.baseline_sections_json is None and baseline_sections_json is not None:
        lesson.baseline_sections_json = baseline_sections_json
    lesson.workflow_status = "completed"
    lesson.workflow_error_code = None
    lesson.workflow_error_message = None
    lesson.current_version_number = next_version_number
    lesson.updated_at = ref

    job.status = "completed"
    job.workflow_step = "completed"
    job.result_version_id = pv.id
    job.completed_at = ref
    job.locked_by = None
    job.lease_token = None
    job.lease_expires_at = None
    job.error_code = None
    job.error_message = None
    job.updated_at = ref

    db.commit()
    return pv


def persist_failed_validation_tx(
    *,
    db: Session,
    job_id: UUID,
    lease_token: UUID,
    lesson_id: UUID,
    workflow_run_id: UUID,
    validation_agent_run_id: UUID | None,
    validation_attempt_number: int,
    objective_coverage_score: float | None,
    source_consistency_score: float | None,
    difficulty_alignment_score: float | None,
    validation_checks: list[dict[str, Any]],
    unsupported_claims: list[dict[str, Any]],
    disclaimer: str,
    error_code: str = "VALIDATION_FAILED",
    error_message: str = "Generated content did not pass safety and quality validation.",
    now: datetime | None = None,
) -> bool:
    """Persist blocking validation diagnostics with result_version_id=None (zero draft leak)."""
    ref = _utc_now(now)
    job = db.execute(
        select(WorkflowJob)
        .where(
            WorkflowJob.id == job_id,
            WorkflowJob.status == "running",
            WorkflowJob.lease_token == lease_token,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if job is None:
        db.rollback()
        return False

    vr = ValidationResult(
        workflow_run_id=workflow_run_id,
        attempt_number=validation_attempt_number,
        personalized_version_id=None,
        lesson_id=lesson_id,
        agent_run_id=validation_agent_run_id,
        overall_status="failed",
        objective_coverage_score=(
            Decimal(f"{objective_coverage_score:.3f}")
            if objective_coverage_score is not None
            else None
        ),
        source_consistency_score=(
            Decimal(f"{source_consistency_score:.3f}")
            if source_consistency_score is not None
            else None
        ),
        difficulty_alignment_score=(
            Decimal(f"{difficulty_alignment_score:.3f}")
            if difficulty_alignment_score is not None
            else None
        ),
        checks=validation_checks,
        unsupported_claims=unsupported_claims,
        disclaimer=disclaimer[:300],
        created_at=ref,
    )
    db.add(vr)

    lesson = db.execute(
        select(Lesson).where(Lesson.id == lesson_id).with_for_update()
    ).scalar_one()
    lesson.workflow_status = "failed"
    lesson.workflow_error_code = error_code[:64]
    lesson.workflow_error_message = error_message[:300]
    lesson.updated_at = ref

    job.status = "failed"
    job.workflow_step = "failed"
    job.result_version_id = None
    job.completed_at = ref
    job.locked_by = None
    job.lease_token = None
    job.lease_expires_at = None
    job.error_code = error_code[:64]
    job.error_message = error_message[:300]
    job.updated_at = ref

    db.commit()
    return True
