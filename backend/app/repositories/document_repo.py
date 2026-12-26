"""Owner-scoped repository helpers for documents and document_sections."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, or_, select, text
from sqlalchemy.orm import Session

from app.models.entities import Document, DocumentSection, Lesson


class DocumentRepository:
    """Enforces owner_user_id isolation across all document queries and purges."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_document(
        self,
        *,
        document_id: UUID,
        owner_user_id: UUID,
        original_filename: str,
        storage_key: str,
        file_format: str,
        mime_type: str,
        file_size_bytes: int,
        sha256_checksum: str,
        status: str = "uploaded",
    ) -> Document:
        doc = Document(
            id=document_id,
            owner_user_id=owner_user_id,
            original_filename=original_filename[:255],
            storage_key=storage_key,
            file_format=file_format,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            sha256_checksum=sha256_checksum,
            status=status,
        )
        self._db.add(doc)
        self._db.flush()
        return doc

    def get_owned_document(
        self, *, document_id: UUID, owner_user_id: UUID, include_deleted: bool = False
    ) -> Document | None:
        stmt = select(Document).where(
            Document.id == document_id,
            Document.owner_user_id == owner_user_id,
        )
        if not include_deleted:
            stmt = stmt.where(Document.deleted_at.is_(None), Document.status != "deleted")
        return self._db.execute(stmt).scalar_one_or_none()

    def list_owned_documents(
        self,
        *,
        owner_user_id: UUID,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[Document]:
        stmt = select(Document).where(
            Document.owner_user_id == owner_user_id,
            Document.deleted_at.is_(None),
            Document.status != "deleted",
        )
        if cursor is not None:
            c_ts, c_id = cursor
            stmt = stmt.where(
                or_(
                    Document.created_at < c_ts,
                    and_(Document.created_at == c_ts, Document.id < c_id),
                )
            )
        stmt = stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit + 1)
        return list(self._db.execute(stmt).scalars().all())

    def replace_sections(
        self, *, document_id: UUID, sections: list[dict[str, Any]]
    ) -> list[DocumentSection]:
        self._db.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document_id)
        )
        created: list[DocumentSection] = []
        for item in sections:
            sec = DocumentSection(
                document_id=document_id,
                section_index=int(item["section_index"]),
                heading=item.get("heading"),
                heading_level=item.get("heading_level"),
                source_page_start=item.get("source_page_start"),
                source_page_end=item.get("source_page_end"),
                raw_text=str(item["raw_text"]),
                char_count=int(item["char_count"]),
            )
            self._db.add(sec)
            created.append(sec)
        self._db.flush()
        return created

    def list_sections(
        self,
        *,
        document_id: UUID,
        limit: int,
        section_ids: list[UUID] | None = None,
    ) -> list[DocumentSection]:
        stmt = select(DocumentSection).where(DocumentSection.document_id == document_id)
        if section_ids:
            stmt = stmt.where(DocumentSection.id.in_(section_ids))
        stmt = stmt.order_by(DocumentSection.section_index.asc()).limit(limit)
        return list(self._db.execute(stmt).scalars().all())

    def soft_delete_and_detach_lessons(
        self, *, doc: Document, now: datetime | None = None, purged: bool = False
    ) -> None:
        ref = now or datetime.now(UTC)
        # Cancel active extraction jobs targeting this document.
        self._db.execute(
            text(
                """
                UPDATE workflow_jobs
                SET status = CASE
                        WHEN status IN ('queued', 'retry_scheduled')
                        THEN CAST('cancelled' AS job_status)
                        ELSE status
                    END,
                    workflow_step = CASE
                        WHEN status IN ('queued', 'retry_scheduled') THEN 'cancelled'
                        ELSE workflow_step
                    END,
                    cancel_requested_at = COALESCE(cancel_requested_at, :now),
                    cancelled_at = CASE
                        WHEN status IN ('queued', 'retry_scheduled') THEN :now
                        ELSE cancelled_at
                    END,
                    completed_at = CASE
                        WHEN status IN ('queued', 'retry_scheduled') THEN :now
                        ELSE completed_at
                    END,
                    error_code = CASE
                        WHEN status IN ('queued', 'retry_scheduled') THEN 'DOCUMENT_DELETED'
                        ELSE error_code
                    END,
                    updated_at = :now
                WHERE document_id = :doc_id
                  AND status IN ('queued', 'retry_scheduled', 'running')
                """
            ),
            {"doc_id": doc.id, "now": ref},
        )
        # Purge extracted sections while preserving derived lesson snapshots!
        self._db.execute(
            delete(DocumentSection).where(DocumentSection.document_id == doc.id)
        )
        self._db.execute(
            text(
                """
                UPDATE lessons
                SET document_id = NULL,
                    source_document_deleted_at = COALESCE(source_document_deleted_at, :now),
                    updated_at = :now
                WHERE document_id = :doc_id
                """
            ),
            {"doc_id": doc.id, "now": ref},
        )
        doc.status = "deleted"
        doc.deleted_at = doc.deleted_at or ref
        if purged:
            doc.storage_purged_at = doc.storage_purged_at or ref
        doc.section_count = 0
        doc.updated_at = ref
        self._db.flush()

    def create_document_lesson(
        self,
        *,
        owner_user_id: UUID,
        document_id: UUID,
        title: str,
        baseline_content: str,
        baseline_sections_json: list[dict[str, Any]],
    ) -> Lesson:
        lesson = Lesson(
            owner_user_id=owner_user_id,
            source_type="document",
            document_id=document_id,
            title=title[:300],
            topic_input=None,
            baseline_content=baseline_content,
            baseline_sections_json=baseline_sections_json,
            workflow_status="pending",
            current_version_number=0,
        )
        self._db.add(lesson)
        self._db.flush()
        return lesson
