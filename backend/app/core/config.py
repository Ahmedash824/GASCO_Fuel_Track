"""Application settings, loaded from environment variables (see ../.env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FUELTRACK_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+psycopg://fueltrack:fueltrack@localhost:5432/fueltrack")
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Display timezone. Storage is always UTC (timestamptz).
    display_timezone: str = "Africa/Cairo"


@lru_cache
def get_settings() -> Settings:
    return Settings()
