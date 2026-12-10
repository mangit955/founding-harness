from dataclasses import dataclass, field
from typing import Any

from httpx import AsyncClient
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, UserPromptPart
from pydantic_ai.models.function import AgentInfo

from tests.fakes import ScriptedModel, answer, call, tool_returns


@dataclass(frozen=True)
class Step:
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    reply: dict[str, Any] = field(default_factory=dict)


SUPPORT_REPLY = {
    "message": "Happy to help.",
    "grounding": "not_applicable",
    "intent": "other",
}


def _steps_since_last_visitor_message(messages: list[ModelMessage]) -> tuple[str, int]:
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, ModelRequest):
            prompts = [p for p in message.parts if isinstance(p, UserPromptPart)]
            if prompts:
                later = messages[index + 1 :]
                return str(prompts[-1].content), sum(isinstance(m, ModelResponse) for m in later)
    raise AssertionError("no visitor message")


def scripted(script: dict[str, Step]) -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        text, done = _steps_since_last_visitor_message(messages)
        step = script.get(text, Step())
        if done < len(step.calls):
            tool, args = step.calls[done]
            return call(tool, **args)
        return answer(info, **(step.reply or SUPPORT_REPLY))

    return ScriptedModel(run)


def returned(model_messages: list[ModelMessage]) -> list[str]:
    return [str(part.content) for part in tool_returns(model_messages)]


async def say(
    http: AsyncClient, headers: dict[str, str], conversation_id: str, text: str, msg_id: str
) -> dict[str, Any]:
    response = await http.post(
        f"/public/conversations/{conversation_id}/messages",
        json={"client_message_id": msg_id, "text": text},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def consent(
    http: AsyncClient,
    headers: dict[str, str],
    conversation_id: str,
    decision: str,
    email: str | None = None,
) -> Any:
    return await http.post(
        f"/public/conversations/{conversation_id}/consent",
        json={"decision": decision, "email": email},
        headers=headers,
    )
