"""TurnDeps: the state one Turn carries through the model run.

PydanticAI hands this object to every Tool call (as `ctx.deps`), so Tools and the gate can see
who is asking, what the Agent is allowed to do, and what has been retrieved so far.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from founding.core.identity import Principal
from founding.core.knowledge.service import RetrievedChunk
from founding.harness.config import AgentConfig

KnowledgeSearch = Callable[[str], Awaitable[list[RetrievedChunk]]]


ToolCallStatus = Literal["ok", "denied", "error"]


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
    # Filled in during the run:
    retrieved: dict[str, RetrievedChunk] = field(default_factory=dict)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    retrieval_failed: bool = False
