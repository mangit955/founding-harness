from typing import Any
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select

from founding.core.db import get_sessionmaker
from founding.harness.conversations import ToolCall


async def send(
    http: AsyncClient, headers: dict[str, str], conversation_id: str, text: str, msg_id: str
) -> Any:
    return await http.post(
        f"/public/conversations/{conversation_id}/messages",
        json={"client_message_id": msg_id, "text": text},
        headers=headers,
    )


async def load_tool_calls(turn_id: str) -> list[ToolCall]:
    async with get_sessionmaker()() as session:
        return list(
            await session.scalars(select(ToolCall).where(ToolCall.turn_id == UUID(turn_id)))
        )
