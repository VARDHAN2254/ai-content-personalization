"""Worker executor for asynchronous document_extraction jobs (Mode B)."""

from datetime import UTC, datetime
from typing import cast

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.document_processing.extractor import extract_document_isolated
from app.document_processing.storage import ObjectStorageAdapter
from app.document_processing.validation import DocumentFormat
from app.models.entities import Document, WorkflowJob
from app.repositories.document_repo import DocumentRepository
from app.workflows.job_runner import ClaimedJob, claim_next_job, schedule_retry_or_fail


def execute_claimed_extraction_job(
    *,
    db_factory: sessionmaker[Session],
    job: ClaimedJob,
    storage: ObjectStorageAdapter,
    settings: Settings,
) -> str:
    """Extract PDF/DOCX/TXT in isolated subprocess and persist document_sections atomically."""
    if job.document_id is None:
        with db_factory() as db:
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="INVALID_JOB_TARGET",
                error_message="Extraction job missing document target.",
                retryable=False,
            )
        return "failed"

    doc_id = job.document_id
    with db_factory() as db:
        doc = db.get(Document, doc_id)
        if doc is None or doc.deleted_at is not None or doc.status == "deleted":
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="DOCUMENT_DELETED",
                error_message="Document was deleted before extraction completed.",
                retryable=False,
            )
            return "failed"
        storage_key = doc.storage_key
        file_format = cast(DocumentFormat, doc.file_format)
        doc.status = "processing"
        doc.updated_at = datetime.now(UTC)
        db.commit()

    try:
        raw_bytes = storage.get_bytes(key=storage_key)
        extracted = extract_document_isolated(
            data=raw_bytes,
            file_format=file_format,
            max_pages=settings.max_pdf_pages,
            max_chars=settings.max_extracted_chars,
            docx_max_uncompressed_bytes=settings.docx_max_uncompressed_bytes,
            docx_max_compression_ratio=settings.docx_max_compression_ratio,
            cpu_limit_s=settings.doc_parse_cpu_limit_s,
            memory_limit_mb=settings.doc_parse_memory_limit_mb,
            timeout_s=settings.doc_parse_timeout_s,
        )
    except AppError as exc:
        with db_factory() as db:
            doc = db.get(Document, doc_id)
            if doc is not None and doc.status != "deleted":
                doc.status = "failed"
                doc.error_code = exc.code[:64]
                doc.updated_at = datetime.now(UTC)
                db.commit()
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code=exc.code,
                error_message=exc.message,
                retryable=False,
            )
        return "failed"
    except Exception:
        with db_factory() as db:
            status = schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="EXTRACTION_FAILED",
                error_message="Temporary error during document extraction.",
                retryable=True,
            )
            if status == "failed":
                doc = db.get(Document, doc_id)
                if doc is not None and doc.status != "deleted":
                    doc.status = "failed"
                    doc.error_code = "EXTRACTION_FAILED"
                    doc.updated_at = datetime.now(UTC)
                    db.commit()
        return status or "lease_lost"

    now = datetime.now(UTC)
    with db_factory() as db:
        wf_job = db.get(WorkflowJob, job.id)
        if wf_job is None or wf_job.status != "running" or wf_job.lease_token != job.lease_token:
            return "lease_lost"
        doc = db.get(Document, doc_id)
        if doc is None or doc.deleted_at is not None or doc.status == "deleted":
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="DOCUMENT_DELETED",
                error_message="Document deleted during extraction.",
                retryable=False,
            )
            return "failed"
        repo = DocumentRepository(db)
        repo.replace_sections(document_id=doc.id, sections=extracted.sections)
        doc.page_count = extracted.page_count
        doc.section_count = len(extracted.sections)
        doc.char_count = extracted.char_count
        doc.status = "ready"
        doc.error_code = None
        doc.updated_at = now
        wf_job.status = "completed"
        wf_job.workflow_step = "completed"
        wf_job.completed_at = now
        wf_job.locked_by = None
        wf_job.lease_token = None
        wf_job.lease_expires_at = None
        wf_job.updated_at = now
        db.commit()
        db.expire_all()
    return "completed"


def run_extraction_worker_once(
    *,
    db_factory: sessionmaker[Session],
    worker_id: str,
    storage: ObjectStorageAdapter,
    settings: Settings,
) -> str | None:
    with db_factory() as db:
        claimed = claim_next_job(db=db, worker_id=worker_id)
    if claimed is None:
        return None
    if claimed.job_type != "document_extraction":
        with db_factory() as db:
            schedule_retry_or_fail(
                db=db,
                job_id=claimed.id,
                lease_token=claimed.lease_token,
                lesson_id=claimed.lesson_id,
                error_code="WRONG_WORKER_TYPE",
                error_message="Job claimed by incompatible worker.",
                retryable=True,
            )
        return "retry_scheduled"
    return execute_claimed_extraction_job(
        db_factory=db_factory, job=claimed, storage=storage, settings=settings
    )
