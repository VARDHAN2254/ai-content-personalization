"""Owner-scoped repository helpers for lessons, versions, validations, and workflow_jobs."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Lesson, PersonalizedVersion, ValidationResult, WorkflowJob


class LessonRepository:
    """Enforces owner_user_id predicates on every lesson/version/job query."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_topic_lesson(
        self,
        *,
        owner_user_id: UUID,
        topic: str,
        title: str,
    ) -> Lesson:
        lesson = Lesson(
            owner_user_id=owner_user_id,
            source_type="topic",
            title=title[:300],
            topic_input=topic,
            workflow_status="pending",
            current_version_number=0,
        )
        self._db.add(lesson)
        self._db.flush()
        return lesson

    def get_owned_lesson(self, *, lesson_id: UUID, owner_user_id: UUID) -> Lesson | None:
        return self._db.execute(
            select(Lesson).where(
                Lesson.id == lesson_id,
                Lesson.owner_user_id == owner_user_id,
                Lesson.deleted_at.is_(None),
            )
        ).scalar_one_or_none()

    def list_owned_lessons(
        self,
        *,
        owner_user_id: UUID,
        limit: int,
        source_type: str | None = None,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[Lesson]:
        stmt = select(Lesson).where(
            Lesson.owner_user_id == owner_user_id,
            Lesson.deleted_at.is_(None),
        )
        if source_type is not None:
            stmt = stmt.where(Lesson.source_type == source_type)
        if cursor is not None:
            c_ts, c_id = cursor
            stmt = stmt.where(
                or_(
                    Lesson.created_at < c_ts,
                    and_(Lesson.created_at == c_ts, Lesson.id < c_id),
                )
            )
        stmt = stmt.order_by(Lesson.created_at.desc(), Lesson.id.desc()).limit(limit + 1)
        return list(self._db.execute(stmt).scalars().all())

    def delete_owned_lesson(self, *, lesson: Lesson) -> None:
        self._db.delete(lesson)

    def list_lesson_versions(
        self,
        *,
        lesson_id: UUID,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[PersonalizedVersion]:
        stmt = select(PersonalizedVersion).where(PersonalizedVersion.lesson_id == lesson_id)
        if cursor is not None:
            c_ts, c_id = cursor
            stmt = stmt.where(
                or_(
                    PersonalizedVersion.created_at < c_ts,
                    and_(PersonalizedVersion.created_at == c_ts, PersonalizedVersion.id < c_id),
                )
            )
        stmt = stmt.order_by(
            PersonalizedVersion.created_at.desc(), PersonalizedVersion.id.desc()
        ).limit(limit + 1)
        return list(self._db.execute(stmt).scalars().all())

    def get_lesson_version(
        self, *, lesson_id: UUID, version_id: UUID
    ) -> PersonalizedVersion | None:
        return self._db.execute(
            select(PersonalizedVersion).where(
                PersonalizedVersion.id == version_id,
                PersonalizedVersion.lesson_id == lesson_id,
            )
        ).scalar_one_or_none()

    def get_validation_for_version(
        self, *, lesson_id: UUID, version_id: UUID
    ) -> ValidationResult | None:
        return self._db.execute(
            select(ValidationResult)
            .where(
                ValidationResult.lesson_id == lesson_id,
                ValidationResult.personalized_version_id == version_id,
            )
            .order_by(ValidationResult.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def get_latest_validation_for_lesson(self, *, lesson_id: UUID) -> ValidationResult | None:
        return self._db.execute(
            select(ValidationResult)
            .where(ValidationResult.lesson_id == lesson_id)
            .order_by(ValidationResult.created_at.desc(), ValidationResult.attempt_number.desc())
            .limit(1)
        ).scalar_one_or_none()

    def get_owned_job(self, *, job_id: UUID, owner_user_id: UUID) -> WorkflowJob | None:
        return self._db.execute(
            select(WorkflowJob).where(
                WorkflowJob.id == job_id,
                WorkflowJob.owner_user_id == owner_user_id,
            )
        ).scalar_one_or_none()

    def get_latest_job_for_lesson(
        self, *, lesson_id: UUID, owner_user_id: UUID
    ) -> WorkflowJob | None:
        return self._db.execute(
            select(WorkflowJob)
            .where(
                WorkflowJob.lesson_id == lesson_id,
                WorkflowJob.owner_user_id == owner_user_id,
            )
            .order_by(WorkflowJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
