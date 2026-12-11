from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_VISITOR_SECRET = "dev-only-visitor-secret-change-me-0123456789"  # noqa: S105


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
    builder_model: str = Field(
        default="google/gemini-2.5-flash-lite",
        description="The model the Studio builder proposes Draft edits with.",
    )

    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = Field(
        default="https://cloud.langfuse.com",
        description="Langfuse base URL, e.g. the EU or US cloud.",
    )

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

    oidc_issuer: str = Field(
        default="http://localhost:8080/realms/founding",
        description="Issuer of staff tokens, as the browser sees it.",
    )
    oidc_jwks_url: str | None = Field(
        default=None,
        description="Where the API fetches signing keys. Defaults to the issuer's certs endpoint.",
    )
    oidc_audience: str = "founding-api"
    oidc_web_client_id: str = "founding-web"

    @property
    def openrouter_key(self) -> str | None:
        key = self.openrouter_api_key
        return key.get_secret_value() if key is not None and key.get_secret_value() else None

    @property
    def inference_configured(self) -> bool:
        return self.openrouter_key is not None

    @property
    def tracing_configured(self) -> bool:
        secret = self.langfuse_secret_key
        return bool(self.langfuse_public_key and secret and secret.get_secret_value())

    def secret_values(self) -> list[str]:
        secrets = [self.openrouter_api_key, self.langfuse_secret_key, self.visitor_token_secret]
        return [secret.get_secret_value() for secret in secrets if secret is not None]

    @property
    def signing_keys_url(self) -> str:
        return self.oidc_jwks_url or f"{self.oidc_issuer}/protocol/openid-connect/certs"

    @model_validator(mode="after")
    def _no_placeholder_secrets_in_production(self) -> "Settings":
        secret = self.visitor_token_secret.get_secret_value()
        if self.environment == "production" and (len(secret) < 32 or "change-me" in secret):
            raise ValueError("set VISITOR_TOKEN_SECRET to a long random value in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
