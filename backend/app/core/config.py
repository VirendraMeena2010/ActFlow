"""Application configuration.

All values are supplied through environment variables (or a local .env file).
Secrets have no defaults so a missing production secret fails startup.
"""

import os
import re
from functools import lru_cache
from typing import Self
from urllib.parse import urlsplit

from pydantic import (
    Field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings.

    Secrets (database URL, JWT signing key, LLM key, Google credentials,
    integration encryption key) have no usable defaults. Production validation
    below rejects a missing or placeholder secret so the process fails at
    startup instead of degrading silently. Operational tuning values have
    documented defaults so local development and tests do not need a full
    environment.
    """

    # Application
    application_name: str = "ActFlow API"
    application_version: str = "0.1.0"
    environment: str = "development"
    api_prefix: str = "/api/v1"

    # Database (secret: no default value that could connect anywhere)
    database_url: str = Field(default="", repr=False)
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=5, ge=0, le=100)
    database_pool_timeout: float = Field(default=5, gt=0, le=60)
    database_pool_recycle: int = Field(default=1800, ge=60)
    database_connect_timeout: float = Field(default=50, gt=0, le=60)
    database_command_timeout: float = Field(default=30, gt=0, le=300)
    health_check_timeout: float = Field(default=20, gt=0, le=50)

    # Redis
    redis_url: str = Field(default="", repr=False)
    redis_enabled: bool =True
    redis_required: bool = False
    redis_max_connections: int = Field(default=10, ge=1, le=100)
    redis_socket_timeout: float = Field(default=2, gt=0, le=30)

    # Authentication (secret: no default)
    jwt_secret_key: str = Field(min_length=32, repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)

    # Frontend / CORS
    frontend_origin: str = "http://localhost:5173"

    # Testing
    testing: bool = False

    # Background jobs
    background_jobs_enabled: bool = False
    background_jobs_required: bool = False
    background_max_jobs: int = Field(default=2, ge=1, le=20)
    background_job_timeout: float = Field(default=60, gt=0, le=600)
    background_max_tries: int = Field(default=3, ge=1, le=10)
    background_result_ttl: int = Field(default=3600, ge=60, le=86400)

    # LLM
    llm_openai_api_key: str | None = Field(default=None, repr=False)
    llm_openai_base_url: str | None = Field(default=None, repr=False)
    llm_openai_model: str = "gpt-4o-mini"

    llm_timeout_seconds: float = Field(default=30, gt=0, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_max_concurrent_requests: int = Field(default=8, ge=1, le=100)

    llm_fallback_models: list[str] = Field(default_factory=list, max_length=3)
    llm_task_models: dict[str, str] = Field(default_factory=dict)

    # Google OAuth (secret: no default)
    google_client_id: str | None = Field(default=None, repr=False)
    google_client_secret: str | None = Field(default=None, repr=False)
    # Off by default: consent requests read-only scopes until an operator
    # explicitly enables approved Gmail/Calendar writes.
    google_write_scopes_enabled: bool = Field(
        default=False,
        description=(
            "Request Gmail send/compose and Calendar write scopes during Google "
            "consent. Writes still require an approved, parameter-bound action."
        ),
    )

    # Integration encryption (secret: no default)
    integration_encryption_key: str | None = Field(
        default=None,
        repr=False,
    )

    # LangGraph
    langgraph_checkpointer_enabled: bool = True
    langgraph_checkpointer_test_mode: bool = False
    langgraph_checkpointer_schema: str = "actflow_checkpoints"
    langgraph_checkpointer_table_prefix: str = "actflow_"

    # Langfuse (disabled unless explicitly configured)
    langfuse_public_key: str | None = Field(default=None, repr=False)
    langfuse_secret_key: str | None = Field(default=None, repr=False)
    langfuse_host: str = Field(default="https://cloud.langfuse.com", repr=False)
    langfuse_enabled: bool = True
    langfuse_capture_content: bool = False

    # Logfire (disabled unless explicitly configured)
    logfire_token: str | None = Field(default=None, repr=False)
    logfire_service_name: str = "actflow"
    logfire_environment: str = ""
    logfire_enabled: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
        validate_default=True,
    )

    # Field validators

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("DATABASE_URL is required; configure a PostgreSQL database URL.")

        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "Invalid database URL scheme. Expected postgresql+asyncpg://"
            )

        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("JWT_SECRET_KEY cannot be empty.")

        if len(value) < 32:
            raise ValueError(
                "JWT_SECRET_KEY must contain at least 32 characters."
            )

        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        if value not in {"HS256", "HS384", "HS512"}:
            raise ValueError("Unsupported JWT signing algorithm.")

        return value

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        normalized = value.strip().lower()

        if normalized not in {
            "development",
            "test",
            "staging",
            "production",
        }:
            raise ValueError("Unsupported environment.")

        return normalized

    @field_validator("frontend_origin")
    @classmethod
    def validate_frontend_origin(cls, value: str) -> str:
        parsed = urlsplit(value)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
        ):
            raise ValueError("Invalid FRONTEND_ORIGIN.")

        return value.rstrip("/")

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        if value:
            parsed = urlsplit(value)

            if (
                parsed.scheme not in {"redis", "rediss"}
                or not parsed.hostname
            ):
                raise ValueError("Invalid REDIS_URL.")

        return value

    @field_validator("llm_openai_base_url")
    @classmethod
    def validate_llm_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Invalid LLM_OPENAI_BASE_URL.")

        return value.rstrip("/")

    # Cross-field validation

    @model_validator(mode="after")
    def validate_configuration(self) -> Self:

        if self.redis_enabled and not self.redis_url:
            raise ValueError("REDIS_URL is required when Redis is enabled.")

        if self.redis_required and not self.redis_enabled:
            raise ValueError("Redis cannot be required while disabled.")

        if (
            self.background_jobs_required
            and not self.background_jobs_enabled
        ):
            raise ValueError(
                "Background jobs cannot be required while disabled."
            )

        if bool(self.google_client_id) != bool(
            self.google_client_secret
        ):
            raise ValueError(
                "Both Google OAuth credentials must be configured."
            )

        if (
            self.google_client_id
            and not self.integration_encryption_key
        ):
            raise ValueError(
                "Integration encryption key is required for Google OAuth."
            )

        if self.langfuse_enabled:
            if not self.langfuse_public_key or not self.langfuse_secret_key:
                raise ValueError(
                    "Langfuse credentials are required when enabled."
                )

        if self.logfire_enabled and not self.logfire_token:
            raise ValueError("LOGFIRE_TOKEN is required when enabled.")

        if self.environment == "production":
            if self.testing:
                raise ValueError("TESTING must be false in production.")

            # Production must never silently run without required infrastructure.
            if self.background_jobs_enabled and not self.redis_enabled:
                raise ValueError(
                    "Background jobs require Redis to be enabled in production."
                )

            if self.background_jobs_enabled and not self.redis_required:
                raise ValueError(
                    "REDIS_REQUIRED must be true when background jobs run in production."
                )

            if self.redis_enabled and not self.redis_required:
                raise ValueError(
                    "REDIS_REQUIRED must be true when Redis is enabled in production."
                )

            if not self.integration_encryption_key:
                raise ValueError(
                    "INTEGRATION_ENCRYPTION_KEY is required in production."
                )

            placeholder_markers = ("change-me", "changeme", "replace-me", "example")
            lowered_secret = self.jwt_secret_key.lower()
            if any(marker in lowered_secret for marker in placeholder_markers):
                raise ValueError(
                    "A placeholder JWT_SECRET_KEY must not be used in production."
                )

            if self.langgraph_checkpointer_test_mode:
                raise ValueError(
                    "Checkpointer test mode is forbidden in production."
                )

            if not self.llm_openai_api_key:
                raise ValueError(
                    "LLM_OPENAI_API_KEY is required in production."
                )

        identifier_pattern = re.compile(
            r"^[a-zA-Z_][a-zA-Z0-9_]*$"
        )

        if not identifier_pattern.fullmatch(
            self.langgraph_checkpointer_schema
        ):
            raise ValueError("Invalid checkpointer schema.")

        if not identifier_pattern.fullmatch(
            self.langgraph_checkpointer_table_prefix
        ):
            raise ValueError("Invalid checkpointer table prefix.")

        return self


@lru_cache
def get_settings() -> Settings:
    env_file = (
        None
        if os.getenv("ACTFLOW_ENV_FILE_DISABLED") == "1"
        else ".env"
    )

    # pydantic-settings exposes _env_file as a runtime-only constructor argument.
    return Settings(_env_file=env_file)  # type: ignore[call-arg]
