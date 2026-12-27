"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.feedback import router as feedback_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.learner import router as learner_router
from app.api.lessons import router as lessons_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextAndSecurityHeadersMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct the FastAPI app with middleware, error envelope, and routers."""
    cfg = settings or get_settings()
    configure_logging("DEBUG" if cfg.app_debug else "INFO")

    app = FastAPI(
        title="Multi-Agent AI Content Personalization Engine API",
        version="0.1.0",
        docs_url="/docs" if cfg.app_env == "development" else None,
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID"],
    )
    app.add_middleware(RequestContextAndSecurityHeadersMiddleware, settings=cfg)

    register_exception_handlers(app)
    app.include_router(health_router, prefix=cfg.api_prefix)
    app.include_router(auth_router, prefix=cfg.api_prefix)
    app.include_router(learner_router, prefix=cfg.api_prefix)
    app.include_router(documents_router, prefix=cfg.api_prefix)
    app.include_router(lessons_router, prefix=cfg.api_prefix)
    app.include_router(feedback_router, prefix=cfg.api_prefix)
    app.include_router(jobs_router, prefix=cfg.api_prefix)
    app.include_router(admin_router, prefix=cfg.api_prefix)
    return app


app = create_app()
