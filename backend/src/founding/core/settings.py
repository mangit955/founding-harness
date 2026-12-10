from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_VISITOR_SECRET = "dev-only-visitor-secret-change-me-0123456789"  # noqa: S105 (dev default)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://founding:founding@localhost:5432/founding"),
        description="SQLAlchemy URL. Uses the psycopg 3 driver.",
    )
    blob_dir: Path = Field(default=Path("./var/blobs"), description="Root of the local blob store.")

    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_cache_dir: Path = Field(
        default=Path("./var/models"), description="Where the embedding model is downloaded."
    )
    web_dir: Path = Field(
        default=Path("../web/dist"),
        description="The built web app. If it is missing, the API runs without serving pages.",
    )
    content_dir: Path = Field(
        default=Path("../content"), description="Seed content: Fluxgate docs and agent configs."
    )

    visitor_token_secret: SecretStr = SecretStr(DEV_VISITOR_SECRET)
    visitor_token_ttl_minutes: int = 120

    @model_validator(mode="after")
    def _no_placeholder_secrets_in_production(self) -> "Settings":
        secret = self.visitor_token_secret.get_secret_value()
        if self.environment == "production" and (len(secret) < 32 or "change-me" in secret):
            raise ValueError("set VISITOR_TOKEN_SECRET to a long random value in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
