from founding.core.inference import inference_status
from founding.core.settings import Integration, Settings


def integration_status(settings: Settings) -> list[Integration]:
    return [
        inference_status(settings),
        Integration("Langfuse tracing", settings.tracing_configured, settings.langfuse_host),
        Integration("Keycloak sign-in", True, settings.oidc_issuer),
        Integration("Embeddings", True, f"{settings.embedding_model}, local"),
    ]
