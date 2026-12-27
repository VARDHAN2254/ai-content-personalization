"""Application settings loaded from environment variables (never hardcoded secrets)."""

import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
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
    csrf_preauth_ttl_seconds: int = Field(default=1800, ge=60)
    oidc_flow_ttl_seconds: int = Field(default=600, ge=60, le=900)

    # Database
    database_url: str = ""

    # Google OIDC (DEC-03 Option A — values injected via env/secret manager)
    google_oidc_client_id: str = ""
    google_oidc_client_secret: str = ""
    google_oidc_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"
    google_oidc_discovery_url: str = (
        "https://accounts.google.com/.well-known/openid-configuration"
    )

    # Email OTP & HMAC pepper key-ring (DEC-01)
    otp_active_hmac_key_id: str = "otp_k1"
    otp_hmac_keys_json: str = ""
    otp_ttl_seconds: int = Field(default=600, ge=60, le=1800)
    otp_max_attempts: int = Field(default=5, ge=1, le=10)
    otp_resend_cooldown_seconds: int = Field(default=60, ge=10, le=600)
    otp_email_limit_hourly: int = Field(default=5, ge=1, le=50)
    otp_email_limit_daily: int = Field(default=10, ge=1, le=100)
    otp_ip_request_limit_15m: int = Field(default=10, ge=1, le=200)
    otp_ip_verify_limit_15m: int = Field(default=20, ge=1, le=400)

    # Transactional email provider (DEC-05 staging: Resend; mailpit/memory offline defaults)
    email_provider: Literal["memory", "mailpit", "stub", "smtp", "resend"] = "mailpit"
    resend_api_key: str = ""
    email_from_address: str = "no-reply@example.com"
    smtp_host: str = "localhost"
    smtp_port: int = 1025

    # Rate-limit backend (DEC-16 Option A: PostgreSQL counters)
    rate_limit_backend: Literal["postgres"] = "postgres"

    # AI runtime defaults (DEC-02 staging: Gemini opt-in; mock client default for dev/CI)
    ai_provider: Literal["mock", "live"] = "mock"
    llm_provider: Literal["mock", "gemini"] = "mock"
    gemini_api_key: str = ""
    gemini_model_default: str = "gemini-3.8-flash"
    gemini_model_light: str = "gemini-3.8-flash-lite"
    gemini_timeout_seconds: int = Field(default=45, ge=5, le=120)
    ai_call_timeout_seconds: int = Field(default=45, ge=5, le=120)
    workflow_timeout_seconds: int = Field(default=120, ge=15, le=300)
    max_daily_lessons_per_user: int = Field(default=20, ge=1, le=500)

    # Document limits (DEC-07 approved defaults) & parser sandbox
    max_pdf_docx_bytes: int = Field(default=10_485_760, ge=1)
    max_txt_bytes: int = Field(default=2_097_152, ge=1)
    sync_txt_max_bytes: int = Field(default=262_144, ge=1)
    max_pdf_pages: int = Field(default=50, ge=1)
    max_extracted_chars: int = Field(default=200_000, ge=1)
    doc_parse_cpu_limit_s: int = Field(default=10, ge=1, le=60)
    doc_parse_memory_limit_mb: int = Field(default=512, ge=128, le=2048)
    doc_parse_timeout_s: int = Field(default=15, ge=2, le=60)
    docx_max_uncompressed_bytes: int = Field(default=52_428_800, ge=1)
    docx_max_compression_ratio: float = Field(default=25.0, ge=1.0)

    # Object storage adapter (DEC-04 staging: Neon Object Storage S3; local temp dir default)
    object_storage_backend: Literal["local"] = "local"
    object_storage_provider: Literal["local", "s3"] = "local"
    local_storage_root: str = ""
    s3_bucket: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "aws-us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse exact CORS allowlist origins; reject wildcards."""
        origins = [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' CORS origin is forbidden with credentialed cookies.")
        return origins

    @property
    def trusted_proxy_cidrs_list(self) -> list[str]:
        """Parse explicit CIDR allowlist for trusted reverse proxies."""
        return [c.strip() for c in self.trusted_proxy_cidrs.split(",") if c.strip()]

    @property
    def otp_hmac_keys(self) -> dict[str, str]:
        """Parse key-ring JSON mapping key_id -> secret pepper."""
        if not self.otp_hmac_keys_json.strip():
            return {}
        parsed = json.loads(self.otp_hmac_keys_json)
        if not isinstance(parsed, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and v for k, v in parsed.items()
        ):
            raise ValueError("OTP_HMAC_KEYS_JSON must be a JSON object of non-empty strings.")
        return parsed

    @property
    def allowed_redirect_uris(self) -> set[str]:
        """Exact redirect URI allowlist for OIDC callbacks."""
        return {self.google_oidc_redirect_uri.strip()}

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
            if self.email_provider in {"memory", "stub"}:
                raise ValueError(
                    f"EMAIL_PROVIDER cannot be '{self.email_provider}' in staging/production."
                )
            keys = self.otp_hmac_keys
            if self.otp_active_hmac_key_id not in keys:
                raise ValueError(
                    "OTP_ACTIVE_HMAC_KEY_ID must exist in OTP_HMAC_KEYS_JSON in staging/production."
                )

        # Fail-fast validation ONLY when an opt-in live vendor adapter is explicitly selected.
        if self.llm_provider == "gemini":
            if not self.gemini_api_key.strip():
                raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
            if not self.gemini_model_default.strip():
                raise ValueError("GEMINI_MODEL_DEFAULT is required when LLM_PROVIDER=gemini.")

        if self.object_storage_provider == "s3":
            missing_s3 = [
                name
                for name, value in (
                    ("S3_BUCKET", self.s3_bucket),
                    ("AWS_ENDPOINT_URL_S3", self.aws_endpoint_url_s3),
                    ("AWS_REGION", self.aws_region),
                    ("AWS_ACCESS_KEY_ID", self.aws_access_key_id),
                    ("AWS_SECRET_ACCESS_KEY", self.aws_secret_access_key),
                )
                if not value.strip()
            ]
            if missing_s3:
                raise ValueError(
                    "Missing required S3 configuration when OBJECT_STORAGE_PROVIDER=s3: "
                    + ", ".join(missing_s3)
                )
            if self.app_env in {"staging", "production"} and not (
                self.aws_endpoint_url_s3.strip().startswith("https://")
            ):
                raise ValueError("AWS_ENDPOINT_URL_S3 must use HTTPS in staging/production.")

        if self.email_provider == "resend":
            if not self.resend_api_key.strip():
                raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend.")
            if not self.email_from_address.strip():
                raise ValueError("EMAIL_FROM_ADDRESS is required when EMAIL_PROVIDER=resend.")

        _ = self.cors_origins_list
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance (clear cache in tests if mutating env)."""
    return Settings()
