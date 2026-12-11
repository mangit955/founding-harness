from dataclasses import dataclass

from founding.core.inference import PROVIDER_RETRIES
from founding.core.settings import Settings


@dataclass(frozen=True)
class Integration:
    name: str
    configured: bool
    detail: str


def integration_status(settings: Settings) -> list[Integration]:
    return [
        Integration(
            "OpenRouter inference",
            settings.inference_configured,
            f"{settings.openrouter_base_url}, {PROVIDER_RETRIES} retries on 429/5xx",
        ),
        Integration("Langfuse tracing", settings.tracing_configured, settings.langfuse_host),
        Integration("Keycloak sign-in", True, settings.oidc_issuer),
        Integration("Embeddings", True, f"{settings.embedding_model}, local"),
    ]
