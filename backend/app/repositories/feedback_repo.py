"""Owner-scoped repository helpers for learner feedback entries."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Feedback


class FeedbackRepository:
    """Enforces user_id ownership on all feedback reads and updates."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_feedback(
        self,
        *,
        user_id: UUID,
        lesson_id: UUID,
        personalized_version_id: UUID,
        difficulty_rating: int,
        clarity_rating: int,
        usefulness_rating: int,
        written_feedback: str | None,
    ) -> Feedback:
        fb = Feedback(
            user_id=user_id,
            lesson_id=lesson_id,
            personalized_version_id=personalized_version_id,
            difficulty_rating=difficulty_rating,
            clarity_rating=clarity_rating,
            usefulness_rating=usefulness_rating,
            written_feedback=written_feedback,
            recommended_changes=None,
            recommendation_status="none",
            recommendation_responded_at=None,
        )
        self._db.add(fb)
        self._db.flush()
        return fb

    def list_lesson_feedback(
        self,
        *,
        user_id: UUID,
        lesson_id: UUID,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[Feedback]:
        stmt = select(Feedback).where(
            Feedback.user_id == user_id,
            Feedback.lesson_id == lesson_id,
        )
        if cursor is not None:
            ts, item_id = cursor
            stmt = stmt.where(
                or_(
                    Feedback.created_at < ts,
                    and_(Feedback.created_at == ts, Feedback.id < item_id),
                )
            )
        stmt = stmt.order_by(Feedback.created_at.desc(), Feedback.id.desc()).limit(limit + 1)
        return list(self._db.execute(stmt).scalars().all())

    def get_owned_feedback_for_update(
        self, *, feedback_id: UUID, user_id: UUID
    ) -> Feedback | None:
        return self._db.execute(
            select(Feedback)
            .where(Feedback.id == feedback_id, Feedback.user_id == user_id)
            .with_for_update()
        ).scalar_one_or_none()
