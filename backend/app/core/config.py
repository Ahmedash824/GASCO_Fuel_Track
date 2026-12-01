"""Application settings, loaded from environment variables (see ../.env.example)."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, PostgresDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Used only outside production so a fresh checkout runs without configuration.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me-0000"  # noqa: S105


class Settings(BaseSettings):
    # env_ignore_empty: "FUELTRACK_JWT_SECRET=" (empty) means "not set", never an empty key.
    model_config = SettingsConfigDict(
        env_prefix="FUELTRACK_", extra="ignore", env_ignore_empty=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+psycopg://fueltrack:fueltrack@localhost:5432/fueltrack")
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Display timezone. Storage is always UTC (timestamptz).
    display_timezone: str = "Africa/Cairo"

    # --- Authentication (Phase 2) ---
    jwt_secret: str = DEV_JWT_SECRET
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days_web: int = Field(default=7, ge=1, le=90)
    refresh_token_days_mobile: int = Field(default=30, ge=1, le=90)
    password_min_length: int = Field(default=12, ge=8, le=64)
    max_failed_logins: int = Field(default=5, ge=3, le=20)
    lockout_minutes: int = Field(default=15, ge=1, le=1440)

    # --- Photo evidence (Phase 4). A Docker volume in compose; never a public path.
    upload_dir: str = "/data/uploads"

    # --- Driver app (Phase 5). Apps below min_version must update before submitting.
    mobile_min_version: str = Field(default="0.1.0", pattern=r"^\d+\.\d+\.\d+$")
    mobile_latest_version: str = Field(default="0.1.0", pattern=r"^\d+\.\d+\.\d+$")

    # --- OCR (Phase 7). Off unless an OCR worker runs; then the API queues receipts and
    # the phone may ask for pre-fill. The engine is chosen by measurement (OCR_EVALUATION.md).
    ocr_enabled: bool = False
    ocr_engine: Literal["tesseract", "paddle"] = "paddle"
    # A driver waiting for pre-fill gives up after this; older pre-fill jobs are dropped.
    ocr_prefill_ttl_seconds: int = Field(default=120, ge=10, le=3600)
    ocr_prefill_per_10min: int = Field(default=20, ge=1, le=500)

    @model_validator(mode="after")
    def _production_secrets(self) -> Self:
        if self.environment == "production" and (
            self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError("FUELTRACK_JWT_SECRET must be set to 32+ random characters")
        return self

    @property
    def secure_cookies(self) -> bool:
        """Refresh cookie gets the Secure flag everywhere except local HTTP development."""
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
