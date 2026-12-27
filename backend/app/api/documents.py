"""Mode B document upload, listing, section inspection, and secure deletion endpoints."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.lessons import job_to_response
from app.auth.dependencies import require_verified_user, require_verified_user_csrf
from app.auth.security import decode_cursor, encode_cursor
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.document_processing.extractor import extract_document_isolated
from app.document_processing.s3_storage import S3ObjectStorageAdapter
from app.document_processing.storage import LocalObjectStorageAdapter, ObjectStorageAdapter
from app.document_processing.validation import generate_storage_key, validate_upload_bytes
from app.models.entities import Document, DocumentSection, User
from app.repositories.document_repo import DocumentRepository
from app.schemas.auth import DocumentSummaryDto
from app.schemas.documents import DocumentPage, DocumentSectionDto, DocumentSectionPage
from app.schemas.lessons import AsyncJobResponse
from app.workflows.job_runner import compute_payload_hash, enqueue_document_extraction_job

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_object_storage(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ObjectStorageAdapter:
    if settings.object_storage_provider == "s3":
        return S3ObjectStorageAdapter(
            bucket=settings.s3_bucket,
            endpoint_url=settings.aws_endpoint_url_s3,
            region=settings.aws_region,
            access_key_id=settings.aws_access_key_id,
            secret_access_key=settings.aws_secret_access_key,
        )
    return LocalObjectStorageAdapter(settings.local_storage_root or None)


def _doc_summary(doc: Document) -> DocumentSummaryDto:
    # NEVER expose storage_key or bucket names in API responses!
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


def _section_dto(sec: DocumentSection) -> DocumentSectionDto:
    return DocumentSectionDto(
        id=sec.id,
        section_index=sec.section_index,
        heading=sec.heading,
        heading_level=sec.heading_level,
        source_page_start=sec.source_page_start,
        source_page_end=sec.source_page_end,
        raw_text=sec.raw_text,
        char_count=sec.char_count,
    )


@router.post(
    "",
    responses={
        201: {"model": DocumentSummaryDto},
        202: {"model": AsyncJobResponse},
    },
)
async def upload_document(
    file: Annotated[UploadFile, File(...)],
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    storage: Annotated[ObjectStorageAdapter, Depends(get_object_storage)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", max_length=128)
    ] = None,
) -> JSONResponse:
    """Upload PDF/DOCX/TXT (201 sync for TXT <= 256 KB; 202 async job otherwise)."""
    # Early bounded read: cap at max_pdf_docx_bytes + 1 so oversized streams never exhaust RAM.
    max_stream_bytes = max(settings.max_pdf_docx_bytes, settings.max_txt_bytes)
    data = await file.read(max_stream_bytes + 1)
    if len(data) > max_stream_bytes:
        raise AppError(
            status_code=413,
            code="FILE_TOO_LARGE",
            message=f"File exceeds maximum allowed size of {max_stream_bytes} bytes.",
        )

    validated = validate_upload_bytes(
        raw_filename=file.filename,
        data=data,
        max_pdf_docx_bytes=settings.max_pdf_docx_bytes,
        max_txt_bytes=settings.max_txt_bytes,
        docx_max_uncompressed_bytes=settings.docx_max_uncompressed_bytes,
        docx_max_compression_ratio=settings.docx_max_compression_ratio,
    )

    doc_id = uuid4()
    storage_key = generate_storage_key(
        owner_user_id=user.id, document_id=doc_id, file_format=validated.file_format
    )
    storage.put_bytes(key=storage_key, data=data, content_type=validated.mime_type)

    repo = DocumentRepository(db)
    is_sync_txt = (
        validated.file_format == "txt" and validated.size_bytes <= settings.sync_txt_max_bytes
    )

    try:
        doc = repo.create_document(
            document_id=doc_id,
            owner_user_id=user.id,
            original_filename=validated.safe_filename,
            storage_key=storage_key,
            file_format=validated.file_format,
            mime_type=validated.mime_type,
            file_size_bytes=validated.size_bytes,
            sha256_checksum=validated.sha256_checksum,
            status="processing" if is_sync_txt else "uploaded",
        )

        if is_sync_txt:
            extracted = extract_document_isolated(
                data=data,
                file_format="txt",
                max_pages=settings.max_pdf_pages,
                max_chars=settings.max_extracted_chars,
                cpu_limit_s=settings.doc_parse_cpu_limit_s,
                memory_limit_mb=settings.doc_parse_memory_limit_mb,
                timeout_s=settings.doc_parse_timeout_s,
            )
            repo.replace_sections(document_id=doc.id, sections=extracted.sections)
            doc.page_count = extracted.page_count
            doc.section_count = len(extracted.sections)
            doc.char_count = extracted.char_count
            doc.status = "ready"
            doc.updated_at = datetime.now(UTC)
            db.commit()
            return JSONResponse(
                status_code=status.HTTP_201_CREATED,
                content=_doc_summary(doc).model_dump(mode="json"),
            )

        payload_hash = compute_payload_hash(
            {
                "filename": validated.safe_filename,
                "sha256": validated.sha256_checksum,
                "size": validated.size_bytes,
            }
        )
        job, created = enqueue_document_extraction_job(
            db=db,
            owner_user_id=user.id,
            document_id=doc.id,
            payload_hash=payload_hash,
            idempotency_key=idempotency_key,
        )
        if not created:
            db.delete(doc)
            storage.delete_object(key=storage_key)
        db.commit()
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=job_to_response(job, api_prefix=settings.api_prefix).model_dump(mode="json"),
        )
    except Exception:
        db.rollback()
        storage.delete_object(key=storage_key)
        raise


@router.get("", response_model=DocumentPage)
async def list_documents(
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> DocumentPage:
    decoded = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise AppError(status_code=422, code="INVALID_CURSOR", message=str(exc)) from exc
    repo = DocumentRepository(db)
    rows = repo.list_owned_documents(owner_user_id=user.id, limit=limit, cursor=decoded)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return DocumentPage(
        items=[_doc_summary(d) for d in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.get("/{document_id}", response_model=DocumentSummaryDto)
async def get_document(
    document_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
) -> DocumentSummaryDto:
    repo = DocumentRepository(db)
    doc = repo.get_owned_document(document_id=document_id, owner_user_id=user.id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Document not found.")
    return _doc_summary(doc)


@router.get("/{document_id}/sections", response_model=DocumentSectionPage)
async def list_document_sections(
    document_id: UUID,
    user: Annotated[User, Depends(require_verified_user)],
    db: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> DocumentSectionPage:
    _ = cursor  # Offset/cursor handled simply by section_index ordering for bounded 200k docs.
    repo = DocumentRepository(db)
    doc = repo.get_owned_document(document_id=document_id, owner_user_id=user.id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Document not found.")
    rows = repo.list_sections(document_id=doc.id, limit=limit + 1)
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        encode_cursor(created_at=page_rows[-1].created_at, item_id=page_rows[-1].id)
        if has_more and page_rows
        else None
    )
    return DocumentSectionPage(
        items=[_section_dto(s) for s in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
        limit=limit,
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    user: Annotated[User, Depends(require_verified_user_csrf)],
    db: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[ObjectStorageAdapter, Depends(get_object_storage)],
) -> Response:
    """Soft-delete document, purge binary & sections, preserve lesson baseline snapshots."""
    repo = DocumentRepository(db)
    doc = repo.get_owned_document(document_id=document_id, owner_user_id=user.id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Document not found.")

    storage_deleted = storage.delete_object(key=doc.storage_key)
    repo.soft_delete_and_detach_lessons(
        doc=doc,
        now=datetime.now(UTC),
        purged=storage_deleted or not storage.exists(key=doc.storage_key),
    )
    db.commit()
    db.expire_all()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
