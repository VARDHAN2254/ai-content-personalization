"""Application settings loaded from environment variables (never hardcoded secrets)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration validated at startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_debug: bool = False
    api_prefix: str = "/api/v1"
    frontend_origin: str = "http://localhost:5173"
    cors_allowed_origins: str = "http://localhost:5173"
    trusted_proxy_cidrs: str = ""

    # Cookie & session defaults (staging/prod enforce __Host- + Secure)
    session_cookie_name: str = "dev_session"
    csrf_cookie_name: str = "csrf_token"
    oidc_flow_cookie_name: str = "oidc_flow"
    cookie_secure: bool = False
    session_idle_timeout_seconds: int = Field(default=86400, ge=300)
    session_absolute_timeout_seconds: int = Field(default=604800, ge=3600)
    session_rotation_seconds: int = Field(default=43200, ge=300)

    # Database placeholder (Neon PostgreSQL added in BACK-04)
    database_url: str = ""

    # AI runtime defaults (mock client for offline dev/CI)
    ai_provider: Literal["mock", "live"] = "mock"
    ai_call_timeout_seconds: int = Field(default=45, ge=5, le=120)
    workflow_timeout_seconds: int = Field(default=120, ge=15, le=300)
    max_daily_lessons_per_user: int = Field(default=20, ge=1, le=500)

    # Document limits (DEC-07 approved defaults)
    max_pdf_docx_bytes: int = Field(default=10_485_760, ge=1)
    max_txt_bytes: int = Field(default=2_097_152, ge=1)
    sync_txt_max_bytes: int = Field(default=262_144, ge=1)
    max_pdf_pages: int = Field(default=50, ge=1)
    max_extracted_chars: int = Field(default=200_000, ge=1)

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse exact CORS allowlist origins; reject wildcards."""
        origins = [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' CORS origin is forbidden with credentialed cookies.")
        return origins

    @field_validator("app_debug")
    @classmethod
    def disallow_debug_in_prod(cls, value: bool) -> bool:
        return value

    @model_validator(mode="after")
    def enforce_non_dev_security_defaults(self) -> "Settings":
        if self.app_env in {"staging", "production"}:
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in staging/production.")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in staging/production.")
            for cookie_name in (
                self.session_cookie_name,
                self.csrf_cookie_name,
                self.oidc_flow_cookie_name,
            ):
                if not cookie_name.startswith("__Host-"):
                    raise ValueError(
                        f"Cookie '{cookie_name}' must use '__Host-' prefix in {self.app_env}."
                    )
        _ = self.cors_origins_list
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance (clear cache in tests if mutating env)."""
    return Settings()
