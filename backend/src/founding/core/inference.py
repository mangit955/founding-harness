import httpx2
from openai import AsyncOpenAI
from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from founding.core.settings import Integration, Settings, get_settings

PROVIDER_RETRIES = 2
APP_TITLE = "Founding Harness"


class InferenceNotConfigured(RuntimeError):
    pass


def openrouter_model(
    model_id: str, api_key: str, base_url: str, http_client: httpx2.AsyncClient | None = None
) -> Model:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        max_retries=PROVIDER_RETRIES,
        default_headers={"X-Title": APP_TITLE},
        http_client=http_client,
    )
    return OpenRouterModel(model_id, provider=OpenRouterProvider(openai_client=client))


def build_model(model_id: str) -> Model:
    settings = get_settings()
    key = settings.openrouter_api_key
    if key is None or not settings.inference_configured:
        raise InferenceNotConfigured("OPENROUTER_API_KEY is not set")
    return openrouter_model(model_id, key.get_secret_value(), settings.openrouter_base_url)


def inference_status(settings: Settings) -> Integration:
    return Integration(
        name="OpenRouter inference",
        configured=settings.inference_configured,
        detail=f"{settings.openrouter_base_url}, {PROVIDER_RETRIES} retries on 429/5xx",
    )
