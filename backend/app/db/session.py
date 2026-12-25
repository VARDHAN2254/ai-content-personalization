"""SQLAlchemy engine and session factory reading DATABASE_URL from Settings."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def create_db_engine(database_url: str) -> Engine:
    """Create a pooled SQLAlchemy engine (Neon pooler compatible, pre-ping enabled)."""
    if not database_url:
        raise ValueError("DATABASE_URL must be configured before creating the database engine.")
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a session factory with explicit commit discipline."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@lru_cache(maxsize=1)
def _get_default_session_factory() -> sessionmaker[Session]:
    settings: Settings = get_settings()
    engine = create_db_engine(settings.database_url)
    return create_session_factory(engine)


def get_db_session() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped DB session and rolling back on error."""
    factory = _get_default_session_factory()
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ping_database(engine: Engine) -> bool:
    """Lightweight SELECT 1 readiness check without exposing credentials or hostnames."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
