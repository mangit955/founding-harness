"""Test doubles: a deterministic embedder and scripted models, so tests need no network or key."""

import asyncio
import hashlib
import math
import re
from collections.abc import Callable
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from founding.core.knowledge.models import EMBEDDING_DIMENSIONS


class FakeEmbedder:
    """Bag-of-words hashing: texts that share words get similar vectors. Fast and repeatable."""

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % EMBEDDING_DIMENSIONS  # noqa: S324
            vector[bucket] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


ModelFunction = Callable[[list[ModelMessage], AgentInfo], ModelResponse]


class ScriptedModel:
    """Wraps a model function, counts the calls, and can wait before answering (`delay`)."""

    def __init__(self, function: ModelFunction, delay: float = 0) -> None:
        self.calls = 0
        self.delay = delay
        self._function = function

    async def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)  # long enough for a second request to arrive
        return self._function(messages, info)

    def factory(self) -> Callable[[str], Model]:
        return lambda _model_id: FunctionModel(self)


def tool_returns(messages: list[ModelMessage]) -> list[ToolReturnPart]:
    return [
        part
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


def retry_prompts(messages: list[ModelMessage]) -> list[RetryPromptPart]:
    """What PydanticAI sent back to the model when a call or reply was rejected."""
    return [
        part
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, RetryPromptPart)
    ]


def document_ids(messages: list[ModelMessage]) -> list[str]:
    """Every <document id="..."> the search tool returned so far in this run."""
    ids: list[str] = []
    for part in tool_returns(messages):
        ids += re.findall(r'<document id="([^"]+)"', str(part.content))
    return ids


def call(tool: str, **args: Any) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(tool, args)])


def answer(info: AgentInfo, **reply: Any) -> ModelResponse:
    """Return the final AgentReply through PydanticAI's output tool."""
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, reply)])


def grounded_model(
    question_to_query: str = "Growth costs $499 per month billed monthly",
) -> ScriptedModel:
    """Searches once, then answers citing the first document it got back."""

    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not tool_returns(messages):
            return call("search_knowledge", query=question_to_query)
        ids = document_ids(messages)
        return answer(
            info,
            message="Growth costs $499 per month.",
            citations=ids[:1],
            intent="pricing_question",
            grounding="answered",
        )

    return ScriptedModel(run)
