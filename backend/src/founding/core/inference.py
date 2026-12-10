"""Inference: turns a Catalog model id into a PydanticAI model object.

This is the one place that knows which provider serves a model. Today that is OpenRouter.
A self-hosted, OpenAI-compatible server (vLLM, Ollama) would be another branch here.
"""

from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from founding.core.settings import get_settings


class InferenceNotConfigured(RuntimeError):
    """No provider key is set, so no model can be called."""


def build_model(model_id: str) -> Model:
    settings = get_settings()
    key = settings.openrouter_api_key
    if key is None or not key.get_secret_value():
        raise InferenceNotConfigured("OPENROUTER_API_KEY is not set")
    provider = OpenRouterProvider(
        api_key=key.get_secret_value(),
        base_url=settings.openrouter_base_url,
        app_title="Founding Harness",
    )
    return OpenRouterModel(model_id, provider=provider)
