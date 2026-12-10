from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from founding.core.identity import Principal
from founding.core.jobs import JobQueue
from founding.core.knowledge.service import RetrievedChunk
from founding.harness.config import AgentConfig

KnowledgeSearch = Callable[[str], Awaitable[list[RetrievedChunk]]]


ToolCallStatus = Literal["ok", "denied", "error"]


class ToolRefused(Exception):
    def __init__(self, reason: str, *, needs_consent: bool = False) -> None:
        super().__init__(reason)
        self.needs_consent = needs_consent


@dataclass
class ToolCallRecord:
    tool: str
    args: dict[str, Any]
    status: ToolCallStatus
    detail: str | None
    latency_ms: int


@dataclass
class TurnDeps:
    principal: Principal
    org_id: UUID
    conversation_id: UUID
    turn_id: UUID
    config: AgentConfig
    search_knowledge: KnowledgeSearch
    sessions: async_sessionmaker[AsyncSession]
    jobs: JobQueue
    retrieved: dict[str, RetrievedChunk] = field(default_factory=dict)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    retrieval_failed: bool = False
    needs_consent: bool = False
