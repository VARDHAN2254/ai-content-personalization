"""Pydantic v2 DTOs for Mode B documents, sections, and document-based lessons."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import DocumentSummaryDto
from app.schemas.lessons import PreferenceOverrides


class DocumentPage(BaseModel):
    items: list[DocumentSummaryDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class DocumentSectionDto(BaseModel):
    id: UUID
    section_index: int = Field(ge=0)
    heading: str | None = None
    heading_level: int | None = Field(default=None, ge=1, le=6)
    source_page_start: int | None = None
    source_page_end: int | None = None
    raw_text: str
    char_count: int = Field(ge=0)


class DocumentSectionPage(BaseModel):
    items: list[DocumentSectionDto]
    next_cursor: str | None
    has_more: bool
    limit: int


class CreateDocumentLessonPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=300)
    section_ids: list[UUID] | None = None
    preference_overrides: PreferenceOverrides | None = None
