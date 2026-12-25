"""Versioned health endpoints implementing contracts/openapi.yaml."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

router = APIRouter(prefix="/health", tags=["Health"])


class HealthLiveResponse(BaseModel):
    status: Literal["ok"]
    timestamp: datetime


class ReadyChecks(BaseModel):
    database: Literal["ok", "unavailable"]


class HealthReadyResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    timestamp: datetime
    checks: ReadyChecks


def default_db_health_check() -> bool:
    """Stub DB readiness probe replaced by Neon SQLAlchemy ping in BACK-04."""
    return True


def get_db_health_check() -> Callable[[], bool]:
    """Dependency-injectable DB probe so tests and BACK-04 swap cleanly."""
    return default_db_health_check


@router.get("/live", response_model=HealthLiveResponse)
async def health_live() -> HealthLiveResponse:
    """Process liveness check with zero dependency calls."""
    return HealthLiveResponse(status="ok", timestamp=datetime.now(UTC))


@router.get("/ready", response_model=HealthReadyResponse)
async def health_ready(
    response: Response,
    db_check: Annotated[Callable[[], bool], Depends(get_db_health_check)],
) -> HealthReadyResponse:
    """Dependency readiness check (database only; zero secret/host leakage)."""
    db_ok = False
    try:
        db_ok = bool(db_check())
    except Exception:
        db_ok = False

    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthReadyResponse(
            status="unavailable",
            timestamp=datetime.now(UTC),
            checks=ReadyChecks(database="unavailable"),
        )

    return HealthReadyResponse(
        status="ok",
        timestamp=datetime.now(UTC),
        checks=ReadyChecks(database="ok"),
    )
