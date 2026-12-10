"""Text embeddings, computed locally with fastembed (ONNX, no torch, no API key).

`Embedder` is the seam: tests or a hosted embedding API can supply another implementation.
"""

import asyncio
from functools import lru_cache
from typing import Protocol

from fastembed import TextEmbedding

from founding.core.settings import get_settings


class Embedder(Protocol):
    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str, cache_dir: str) -> None:
        # Loading the model takes a second or two (and a download the first time), so do it once.
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # Embedding is CPU work; run it in a thread so the event loop keeps serving requests.
        return await asyncio.to_thread(self._embed_passages, texts)

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed_query, text)

    def _embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(texts)]

    def _embed_query(self, text: str) -> list[float]:
        vector: list[float] = next(iter(self._model.query_embed(text))).tolist()
        return vector


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    return FastEmbedEmbedder(settings.embedding_model, str(settings.embedding_cache_dir))
