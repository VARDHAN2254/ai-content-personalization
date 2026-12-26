"""Repositories for auth, sessions, OTP challenges, audit logs, learner profile, and admin."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.orm import Session

from app.auth.security import canonicalize_email
from app.models.entities import (
    AgentRun,
    AuthAccount,
    AuthAuditLog,
    Document,
    EmailOtpChallenge,
    Feedback,
    LearnerProfile,
    LearningProgress,
    Lesson,
    SessionRecord,
    User,
)


class AuthRepository:
    """Parameterized persistence for users, auth accounts, sessions, OTPs, and audit logs."""

    def __init__(self, db: Session) -> None:
        self._db = db

    # --- Users ---
    def get_user_by_id(self, user_id: UUID) -> User | None:
        return self._db.execute(
            select(User).where(User.id == user_id, User.deleted_at.is_(None))
        ).scalar_one_or_none()

    def get_user_by_email(self, email: str) -> User | None:
        canonical = canonicalize_email(email)
        return self._db.execute(select(User).where(User.email == canonical)).scalar_one_or_none()

    def create_user(
        self,
        *,
        email: str,
        display_name: str,
        email_verified_at: datetime | None = None,
        role: str = "learner",
        status: str = "pending_verification",
    ) -> User:
        user = User(
            email=canonicalize_email(email),
            display_name=display_name[:120],
            email_verified_at=email_verified_at,
            role=role,
            status=status,
        )
        self._db.add(user)
        self._db.flush()
        # Ensure learner_profiles row exists atomically for every new user.
        self._db.add(LearnerProfile(user_id=user.id))
        self._db.flush()
        return user

    def count_active_admins(self) -> int:
        val = self._db.execute(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.status == "active",
                User.deleted_at.is_(None),
            )
        ).scalar_one()
        return int(val)

    def list_users_paginated(
        self,
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
        status: str | None = None,
        role: str | None = None,
        search: str | None = None,
    ) -> list[User]:
        stmt = select(User).where(User.deleted_at.is_(None))
        if status:
            stmt = stmt.where(User.status == status)
        if role:
            stmt = stmt.where(User.role == role)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(User.email.ilike(pattern), User.display_name.ilike(pattern))
            )
        if cursor is not None:
            ts, item_id = cursor
            stmt = stmt.where(
                or_(User.created_at < ts, and_(User.created_at == ts, User.id < item_id))
            )
        stmt = stmt.order_by(User.created_at.desc(), User.id.desc()).limit(limit + 1)
        return list(self._db.execute(stmt).scalars().all())

    # --- Auth Accounts ---
    def get_auth_account(self, *, provider: str, provider_subject: str) -> AuthAccount | None:
        subject = (
            canonicalize_email(provider_subject) if provider == "email_otp" else provider_subject
        )
        return self._db.execute(
            select(AuthAccount).where(
                AuthAccount.provider == provider, AuthAccount.provider_subject == subject
            )
        ).scalar_one_or_none()

    def list_linked_providers(self, user_id: UUID) -> list[str]:
        rows = self._db.execute(
            select(AuthAccount.provider)
            .where(AuthAccount.user_id == user_id)
            .order_by(AuthAccount.linked_at.asc())
        ).scalars()
        return list(rows)

    def create_auth_account(
        self, *, user_id: UUID, provider: str, provider_subject: str
    ) -> AuthAccount:
        subject = (
            canonicalize_email(provider_subject) if provider == "email_otp" else provider_subject
        )
        acct = AuthAccount(
            user_id=user_id,
            provider=provider,
            provider_subject=subject,
            last_used_at=datetime.now(UTC),
        )
        self._db.add(acct)
        self._db.flush()
        return acct

    # --- Sessions ---
    def create_session(
        self,
        *,
        user_id: UUID,
        token_hash: str,
        csrf_token_hash: str,
        idle_expires_at: datetime,
        absolute_expires_at: datetime,
        user_agent: str | None,
        ip_hash: str | None,
    ) -> SessionRecord:
        record = SessionRecord(
            user_id=user_id,
            token_hash=token_hash,
            csrf_token_hash=csrf_token_hash,
            idle_expires_at=idle_expires_at,
            absolute_expires_at=absolute_expires_at,
            user_agent=user_agent[:512] if user_agent else None,
            ip_hash=ip_hash,
        )
        self._db.add(record)
        self._db.flush()
        return record

    def get_session_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        return self._db.execute(
            select(SessionRecord).where(SessionRecord.token_hash == token_hash)
        ).scalar_one_or_none()

    def list_active_sessions(
        self,
        *,
        user_id: UUID,
        now: datetime,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[SessionRecord]:
        stmt = select(SessionRecord).where(
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.idle_expires_at > now,
            SessionRecord.absolute_expires_at > now,
        )
        if cursor is not None:
            ts, item_id = cursor
            stmt = stmt.where(
                or_(
                    SessionRecord.created_at < ts,
                    and_(SessionRecord.created_at == ts, SessionRecord.id < item_id),
                )
            )
        stmt = stmt.order_by(SessionRecord.created_at.desc(), SessionRecord.id.desc()).limit(
            limit + 1
        )
        return list(self._db.execute(stmt).scalars().all())

    def revoke_session_by_id(self, *, session_id: UUID, user_id: UUID, now: datetime) -> bool:
        result = self._db.execute(
            update(SessionRecord)
            .where(
                SessionRecord.id == session_id,
                SessionRecord.user_id == user_id,
                SessionRecord.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return int(getattr(result, "rowcount", 0) or 0) > 0

    def revoke_all_user_sessions(
        self, *, user_id: UUID, now: datetime, keep_session_id: UUID | None = None
    ) -> int:
        stmt = update(SessionRecord).where(
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
        )
        if keep_session_id is not None:
            stmt = stmt.where(SessionRecord.id != keep_session_id)
        result = self._db.execute(stmt.values(revoked_at=now))
        return int(getattr(result, "rowcount", 0) or 0)

    # --- Email OTP Challenges ---
    def get_latest_otp_challenge(
        self, *, email: str, purpose: str
    ) -> EmailOtpChallenge | None:
        canonical = canonicalize_email(email)
        return self._db.execute(
            select(EmailOtpChallenge)
            .where(EmailOtpChallenge.email == canonical, EmailOtpChallenge.purpose == purpose)
            .order_by(EmailOtpChallenge.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def get_active_otp_for_update(
        self, *, email: str, purpose: str
    ) -> EmailOtpChallenge | None:
        canonical = canonicalize_email(email)
        return self._db.execute(
            select(EmailOtpChallenge)
            .where(
                EmailOtpChallenge.email == canonical,
                EmailOtpChallenge.purpose == purpose,
                EmailOtpChallenge.consumed_at.is_(None),
                EmailOtpChallenge.invalidated_at.is_(None),
            )
            .with_for_update()
            .limit(1)
        ).scalar_one_or_none()

    def invalidate_active_otp_challenges(
        self, *, email: str, purpose: str, reason: str, now: datetime
    ) -> int:
        canonical = canonicalize_email(email)
        result = self._db.execute(
            update(EmailOtpChallenge)
            .where(
                EmailOtpChallenge.email == canonical,
                EmailOtpChallenge.purpose == purpose,
                EmailOtpChallenge.consumed_at.is_(None),
                EmailOtpChallenge.invalidated_at.is_(None),
            )
            .values(invalidated_at=now, invalidation_reason=reason)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    def create_otp_challenge(
        self,
        *,
        email: str,
        purpose: str,
        hmac_key_id: str,
        code_hmac: str,
        max_attempts: int,
        expires_at: datetime,
        request_ip_hash: str | None,
    ) -> EmailOtpChallenge:
        challenge = EmailOtpChallenge(
            email=canonicalize_email(email),
            purpose=purpose,
            hmac_key_id=hmac_key_id,
            hmac_algorithm="hmac-sha256",
            code_hmac=code_hmac,
            max_attempts=max_attempts,
            expires_at=expires_at,
            request_ip_hash=request_ip_hash,
        )
        self._db.add(challenge)
        self._db.flush()
        return challenge

    def atomic_consume_otp(self, *, challenge_id: UUID, now: datetime) -> bool:
        row = self._db.execute(
            text(
                """
                UPDATE email_otp_challenges
                SET consumed_at = :now, last_attempt_at = :now
                WHERE id = :cid
                  AND consumed_at IS NULL
                  AND invalidated_at IS NULL
                  AND expires_at > :now
                  AND attempts < max_attempts
                RETURNING id
                """
            ),
            {"cid": challenge_id, "now": now},
        ).scalar_one_or_none()
        return row is not None

    def record_failed_otp_attempt(self, *, challenge_id: UUID, now: datetime) -> None:
        self._db.execute(
            text(
                """
                UPDATE email_otp_challenges
                SET attempts = attempts + 1,
                    last_attempt_at = :now,
                    invalidated_at = CASE
                        WHEN attempts + 1 >= max_attempts THEN :now
                        ELSE invalidated_at
                    END,
                    invalidation_reason = CASE
                        WHEN attempts + 1 >= max_attempts THEN 'max_attempts'
                        ELSE invalidation_reason
                    END
                WHERE id = :cid
                  AND consumed_at IS NULL
                  AND invalidated_at IS NULL
                  AND attempts < max_attempts
                """
            ),
            {"cid": challenge_id, "now": now},
        )

    # --- Append-Only Audit Logs ---
    def write_audit_log(
        self,
        *,
        event_type: str,
        outcome: str,
        actor_user_id: UUID | None = None,
        target_user_id: UUID | None = None,
        request_id: str | None = None,
        ip_hash: str | None = None,
        user_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuthAuditLog:
        entry = AuthAuditLog(
            event_type=event_type[:80],
            outcome=outcome,
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
            request_id=request_id[:64] if request_id else None,
            ip_hash=ip_hash,
            user_agent=user_agent[:256] if user_agent else None,
            metadata_=metadata or {},
        )
        self._db.add(entry)
        self._db.flush()
        return entry

    def list_audit_logs(
        self,
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
        event_type: str | None = None,
        outcome: str | None = None,
        actor_user_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[AuthAuditLog]:
        stmt = select(AuthAuditLog)
        if event_type:
            stmt = stmt.where(AuthAuditLog.event_type == event_type)
        if outcome:
            stmt = stmt.where(AuthAuditLog.outcome == outcome)
        if actor_user_id:
            stmt = stmt.where(AuthAuditLog.actor_user_id == actor_user_id)
        if date_from:
            stmt = stmt.where(AuthAuditLog.occurred_at >= date_from)
        if date_to:
            stmt = stmt.where(AuthAuditLog.occurred_at <= date_to)
        if cursor is not None:
            ts, item_id = cursor
            stmt = stmt.where(
                or_(
                    AuthAuditLog.occurred_at < ts,
                    and_(AuthAuditLog.occurred_at == ts, AuthAuditLog.id < item_id),
                )
            )
        stmt = stmt.order_by(AuthAuditLog.occurred_at.desc(), AuthAuditLog.id.desc()).limit(
            limit + 1
        )
        return list(self._db.execute(stmt).scalars().all())


class LearnerRepository:
    """Strictly owner-scoped persistence for profiles, dashboard, history, and progress."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_or_create_profile(self, user_id: UUID) -> LearnerProfile:
        profile = self._db.execute(
            select(LearnerProfile).where(LearnerProfile.user_id == user_id)
        ).scalar_one_or_none()
        if profile is None:
            profile = LearnerProfile(user_id=user_id)
            self._db.add(profile)
            self._db.flush()
        return profile

    def get_owned_lesson(self, *, lesson_id: UUID, owner_user_id: UUID) -> Lesson | None:
        return self._db.execute(
            select(Lesson).where(
                Lesson.id == lesson_id,
                Lesson.owner_user_id == owner_user_id,
                Lesson.deleted_at.is_(None),
            )
        ).scalar_one_or_none()

    def get_recent_lessons(self, *, owner_user_id: UUID, limit: int = 5) -> list[Lesson]:
        return list(
            self._db.execute(
                select(Lesson)
                .where(Lesson.owner_user_id == owner_user_id, Lesson.deleted_at.is_(None))
                .order_by(Lesson.created_at.desc(), Lesson.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )

    def get_recent_documents(self, *, owner_user_id: UUID, limit: int = 5) -> list[Document]:
        return list(
            self._db.execute(
                select(Document)
                .where(
                    Document.owner_user_id == owner_user_id,
                    Document.deleted_at.is_(None),
                    Document.status != "deleted",
                )
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )

    def get_pending_recommendations(self, *, user_id: UUID, limit: int = 5) -> list[Feedback]:
        return list(
            self._db.execute(
                select(Feedback)
                .where(
                    Feedback.user_id == user_id,
                    Feedback.recommendation_status == "pending_review",
                )
                .order_by(Feedback.created_at.desc(), Feedback.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )

    def get_dashboard_stats(self, *, owner_user_id: UUID) -> dict[str, int]:
        total_lessons = int(
            self._db.execute(
                select(func.count(Lesson.id)).where(
                    Lesson.owner_user_id == owner_user_id, Lesson.deleted_at.is_(None)
                )
            ).scalar_one()
        )
        completed_lessons = int(
            self._db.execute(
                select(func.count(LearningProgress.id)).where(
                    LearningProgress.user_id == owner_user_id,
                    LearningProgress.status == "completed",
                )
            ).scalar_one()
        )
        total_documents = int(
            self._db.execute(
                select(func.count(Document.id)).where(
                    Document.owner_user_id == owner_user_id,
                    Document.deleted_at.is_(None),
                    Document.status != "deleted",
                )
            ).scalar_one()
        )
        return {
            "total_lessons": total_lessons,
            "completed_lessons": completed_lessons,
            "total_documents": total_documents,
        }

    def list_history(
        self,
        *,
        owner_user_id: UUID,
        limit: int,
        status: str | None = None,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[tuple[Lesson, LearningProgress | None]]:
        stmt = (
            select(Lesson, LearningProgress)
            .outerjoin(
                LearningProgress,
                and_(
                    LearningProgress.lesson_id == Lesson.id,
                    LearningProgress.user_id == owner_user_id,
                ),
            )
            .where(Lesson.owner_user_id == owner_user_id, Lesson.deleted_at.is_(None))
        )
        if status == "not_started":
            stmt = stmt.where(
                or_(LearningProgress.id.is_(None), LearningProgress.status == "not_started")
            )
        elif status is not None:
            stmt = stmt.where(LearningProgress.status == status)
        if cursor is not None:
            ts, item_id = cursor
            stmt = stmt.where(
                or_(Lesson.created_at < ts, and_(Lesson.created_at == ts, Lesson.id < item_id))
            )
        stmt = stmt.order_by(Lesson.created_at.desc(), Lesson.id.desc()).limit(limit + 1)
        return [(row[0], row[1]) for row in self._db.execute(stmt).all()]

    def upsert_progress(
        self,
        *,
        user_id: UUID,
        lesson_id: UUID,
        status: str,
        progress_percent: int,
        last_viewed_version_id: UUID | None,
    ) -> LearningProgress:
        now = datetime.now(UTC)
        rec = self._db.execute(
            select(LearningProgress).where(
                LearningProgress.user_id == user_id, LearningProgress.lesson_id == lesson_id
            )
        ).scalar_one_or_none()
        effective_percent = 100 if status == "completed" else progress_percent
        if rec is None:
            rec = LearningProgress(
                user_id=user_id,
                lesson_id=lesson_id,
                status=status,
                progress_percent=effective_percent,
                last_viewed_version_id=last_viewed_version_id,
                started_at=now if status in {"in_progress", "completed"} else None,
                completed_at=now if status == "completed" else None,
                updated_at=now,
            )
            self._db.add(rec)
        else:
            rec.status = status
            rec.progress_percent = effective_percent
            rec.last_viewed_version_id = last_viewed_version_id
            if status in {"in_progress", "completed"} and rec.started_at is None:
                rec.started_at = now
            rec.completed_at = (
                (rec.completed_at or now) if status == "completed" else None
            )
            rec.updated_at = now
        self._db.flush()
        return rec

    def get_ai_usage_summary(
        self, *, date_from: datetime | None = None, date_to: datetime | None = None
    ) -> tuple[int, int, int, float, list[dict[str, Any]]]:
        stmt = select(
            AgentRun.agent_name,
            func.count(AgentRun.id),
            func.coalesce(func.sum(AgentRun.input_tokens), 0),
            func.coalesce(func.sum(AgentRun.output_tokens), 0),
            func.coalesce(func.sum(AgentRun.estimated_cost_usd), 0),
        )
        if date_from:
            stmt = stmt.where(AgentRun.started_at >= date_from)
        if date_to:
            stmt = stmt.where(AgentRun.started_at <= date_to)
        stmt = stmt.group_by(AgentRun.agent_name)
        rows = self._db.execute(stmt).all()
        total_runs = total_in = total_out = 0
        total_cost = 0.0
        by_agent: list[dict[str, Any]] = []
        for name, runs, tok_in, tok_out, cost in rows:
            r_i, i_i, o_i, c_f = int(runs), int(tok_in), int(tok_out), float(cost)
            total_runs += r_i
            total_in += i_i
            total_out += o_i
            total_cost += c_f
            by_agent.append(
                {
                    "agent_name": name,
                    "runs": r_i,
                    "input_tokens": i_i,
                    "output_tokens": o_i,
                    "estimated_cost_usd": round(c_f, 6),
                }
            )
        return total_runs, total_in, total_out, round(total_cost, 6), by_agent
