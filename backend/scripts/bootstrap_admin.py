"""One-time CLI bootstrap for the initial administrator account (DEC-11 Option A).

Usage (requires DATABASE_URL or DATABASE_MIGRATION_URL in environment):
    python -m scripts.bootstrap_admin --email admin@example.com --display-name "Platform Admin"
"""

import argparse
from datetime import UTC, datetime

from app.auth.security import canonicalize_email
from app.core.config import get_settings
from app.db.session import create_db_engine, create_session_factory
from app.repositories.auth_repo import AuthRepository


def bootstrap_first_admin(*, email: str, display_name: str, database_url: str) -> None:
    """Create or promote the first admin account safely; refuses if an admin already exists."""
    canonical = canonicalize_email(email)
    engine = create_db_engine(database_url)
    factory = create_session_factory(engine)
    with factory() as db:
        repo = AuthRepository(db)
        if repo.count_active_admins() > 0:
            raise RuntimeError(
                "An active administrator already exists; bootstrap is one-time only."
            )
        user = repo.get_user_by_email(canonical)
        now = datetime.now(UTC)
        if user is None:
            user = repo.create_user(
                email=canonical,
                display_name=display_name,
                email_verified_at=now,
                role="admin",
                status="active",
            )
            repo.create_auth_account(
                user_id=user.id, provider="email_otp", provider_subject=canonical
            )
        else:
            user.role = "admin"
            user.status = "active"
            user.email_verified_at = user.email_verified_at or now
            user.updated_at = now
        repo.write_audit_log(
            event_type="admin.bootstrap_created",
            outcome="success",
            target_user_id=user.id,
            metadata={"bootstrap": True},
        )
        db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap the first administrator account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name", default="Platform Admin")
    args = parser.parse_args()
    settings = get_settings()
    bootstrap_first_admin(
        email=args.email,
        display_name=args.display_name,
        database_url=settings.database_url,
    )
    print("First administrator account bootstrapped successfully.")


if __name__ == "__main__":
    main()
