"""Typed application settings loaded from the environment (research.md R14).

Every variable in ``backend/.env.example`` is declared here. Secrets are never given
real defaults; local development values live in the git-ignored ``backend/.env``.
"""

from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_ENV: str = "local"

    DATABASE_URL: str
    TEST_DATABASE_URL: str | None = None
    MOCK_TEST_DATABASE_URL: str | None = None

    MFA_ENCRYPTION_KEY: str

    SESSION_IDLE_MINUTES: int = Field(30, gt=0)
    SESSION_ABSOLUTE_HOURS: int = Field(8, gt=0)
    COOKIE_SECURE: bool = False
    CORS_ORIGINS: str = "http://localhost:5173"

    LOGIN_LOCK_THRESHOLD: int = Field(5, gt=0)
    LOGIN_LOCK_MINUTES: int = Field(15, gt=0)

    EVIDENCE_STORAGE_DIR: str = "/data/evidence"
    EVIDENCE_MAX_FILE_MB: int = Field(10, gt=0)
    EVIDENCE_MAX_FILES: int = Field(5, gt=0)
    EVIDENCE_ALLOWED_TYPES: str = "application/pdf,image/png,image/jpeg,text/plain"

    MOCK_BANK_BASE_URL: str
    MOCK_GATEWAY_BASE_URL: str
    PROVIDER_BANK_HMAC_SECRET: str
    PROVIDER_GATEWAY_HMAC_SECRET: str
    PROVIDER_DISPATCH_TIMEOUT_SECONDS: float = Field(5, gt=0)
    PROVIDER_RESULT_WAIT_SECONDS: int = Field(120, gt=0)
    PROVIDER_NOT_FOUND_GRACE_SECONDS: int = Field(30, ge=0)
    RESULT_SWEEPER_INTERVAL_SECONDS: int = Field(15, gt=0)
    RESULT_SWEEPER_ENABLED: bool = True
    PROVIDER_SIGNATURE_MAX_AGE_SECONDS: int = Field(300, gt=0)
    EPS_CALLBACK_BASE_URL: str

    @property
    def is_local(self) -> bool:
        return self.APP_ENV == "local"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def evidence_allowed_types(self) -> list[str]:
        return [t.strip() for t in self.EVIDENCE_ALLOWED_TYPES.split(",") if t.strip()]

    @property
    def evidence_max_file_bytes(self) -> int:
        return self.EVIDENCE_MAX_FILE_MB * 1024 * 1024

    @model_validator(mode="after")
    def _validate_secrets(self) -> "Settings":
        if not self.is_local:
            try:
                Fernet(self.MFA_ENCRYPTION_KEY.encode())
            except (ValueError, TypeError) as exc:
                raise ValueError("MFA_ENCRYPTION_KEY must be a valid Fernet key") from exc
            for name in ("PROVIDER_BANK_HMAC_SECRET", "PROVIDER_GATEWAY_HMAC_SECRET"):
                if getattr(self, name).startswith("change-me"):
                    raise ValueError(f"{name} must be set to a real secret outside local")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
