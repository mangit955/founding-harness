"""Application settings, loaded once from environment variables (and `.env` in development).

Secrets are typed as `SecretStr` so they never appear in logs, reprs or API responses by accident.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://founding:founding@localhost:5432/founding"),
        description="SQLAlchemy URL. Uses the psycopg 3 driver.",
    )
    blob_dir: Path = Field(default=Path("./var/blobs"), description="Root of the local blob store.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
