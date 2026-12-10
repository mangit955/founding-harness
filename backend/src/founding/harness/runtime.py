"""The Turn runtime: runs one user message through an Agent's Version and records the result.

Steps (see docs/architecture.md, "Turn flow"):
1. Start the Turn: check ownership; a repeated client_message_id gets the stored reply; check
   the limits; store the user message and a 'running' Turn.
2. Run the model with only the Version's Tools (behind the gate), the Execution Policy limits
   and a timeout. The reply is checked; a bad reply is retried, then replaced by a fallback.
3. Finish the Turn: store the reply, tool calls and usage; mark it 'completed' or 'failed'.

No database transaction stays open while the model runs: each step uses its own short session.
"""

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import (
    ModelAPIError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage, UsageLimits
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from founding.core.identity import Principal
from founding.core.inference import InferenceNotConfigured
from founding.core.knowledge import service as knowledge
from founding.core.knowledge.embedding import Embedder
from founding.core.telemetry import get_logger
from founding.harness.agents import AgentVersion
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig
from founding.harness.context import Role, build_instructions, history_messages
from founding.harness.conversations import (
    Conversation,
    Message,
    ToolCall,
    Turn,
    get_own_conversation,
    messages_in_order,
)
from founding.harness.deps import KnowledgeSearch, TurnDeps
from founding.harness.gate import build_toolset
from founding.harness.reply import FALLBACK_MESSAGE, AgentReply, Grounding, check_reply

log = get_logger(__name__)

ModelFactory = Callable[[str], Model]


class TurnInProgress(Exception):
    """This client_message_id is being answered right now, or finished a moment ago.

    Either way the client should resend it shortly: the resend returns the stored reply.
    """


class TurnRejected(Exception):
    """The message can't be accepted (too long, conversation full, id reused for other text)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class TurnResult:
    turn_id: UUID
    status: str  # completed | failed
    reply: AgentReply


@dataclass
class _StartedTurn:
    turn_id: UUID
    org_id: UUID
    config: AgentConfig
    history: list[tuple[Role, str]]


class TurnRuntime:
    def __init__(
        self,
        catalog: Catalog,
        sessions: async_sessionmaker[AsyncSession],
        embedder: Embedder,
        model_factory: ModelFactory,
    ) -> None:
        self.catalog = catalog
        self.sessions = sessions
        self.embedder = embedder
        self.model_factory = model_factory

    async def run_turn(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> TurnResult:
        # A message we already answered: send the same reply again, don't run the model.
        stored = await self._find_finished_turn(principal, conversation_id, client_message_id, text)
        if stored is not None:
            return stored

        started = await self._start(principal, conversation_id, client_message_id, text)
        deps = TurnDeps(
            principal=principal,
            org_id=started.org_id,
            conversation_id=conversation_id,
            turn_id=started.turn_id,
            config=started.config,
            search_knowledge=self._knowledge_search(started.org_id, started.config),
        )
        clock = time.perf_counter()
        reply, usage, error_code = await self._run_model(deps, started.history, text)
        latency_ms = int((time.perf_counter() - clock) * 1000)
        await self._finish(deps, reply, usage, error_code, latency_ms)
        status = "failed" if error_code else "completed"
        log.info("turn_finished", turn_id=str(deps.turn_id), status=status, error=error_code)
        return TurnResult(turn_id=deps.turn_id, status=status, reply=reply)

    # Step 1 ---------------------------------------------------------------------------------

    async def _find_finished_turn(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> TurnResult | None:
        async with self.sessions() as session:
            conversation = await get_own_conversation(session, principal, conversation_id)
            turn = await _turn_by_client_id(session, conversation.id, client_message_id)
            if turn is None or turn.status not in ("completed", "failed"):
                return None
            await _check_same_text(session, turn, text)
            return await _stored_result(session, turn)

    async def _start(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> _StartedTurn:
        """Store a 'running' Turn and the user's message, then return what the model needs."""
        async with self.sessions() as session:
            # The lock makes requests for this Conversation start one at a time. Without it, two
            # copies of one message could both start a Turn, or both rerun an interrupted one.
            conversation = await get_own_conversation(
                session, principal, conversation_id, lock=True
            )
            version = await session.get_one(AgentVersion, conversation.version_id)
            config = version.agent_config()
            policy = config.policy

            turn = await _turn_by_client_id(session, conversation.id, client_message_id)
            if turn is not None and turn.status != "interrupted":
                # 'running', or it finished while this request waited for the lock.
                raise TurnInProgress(client_message_id)
            if turn is not None:
                # Interrupted by a crash: run the same Turn again, for the same text.
                await _check_same_text(session, turn, text)
                turn.status = "running"
                turn.started_at = datetime.now(UTC)
            else:
                turn = await _new_turn(
                    session, conversation, version, config, client_message_id, text
                )

            history = await _history(session, conversation.id, turn.id, policy.max_history_messages)
            await session.commit()
            return _StartedTurn(turn.id, conversation.org_id, config, history)

    def _knowledge_search(self, org_id: UUID, config: AgentConfig) -> KnowledgeSearch:
        async def search(query: str) -> list[knowledge.RetrievedChunk]:
            # Its own session: the model may run several searches at the same time.
            async with self.sessions() as session:
                return await knowledge.search(
                    session, self.embedder, org_id, config.knowledge_sources, query
                )

        return search

    # Step 2 ---------------------------------------------------------------------------------

    async def _run_model(
        self, deps: TurnDeps, history: list[tuple[Role, str]], text: str
    ) -> tuple[AgentReply, RunUsage | None, str | None]:
        """Returns (reply, usage, error_code). error_code is None when the Turn succeeded."""
        config = deps.config
        canary = f"CANARY-{secrets.token_hex(6)}"
        citations_required = any(
            self.catalog.skills[skill].requires_citations for skill in config.skills
        )
        try:
            agent = Agent(
                self.model_factory(config.model),
                output_type=AgentReply,
                deps_type=TurnDeps,
                instructions=build_instructions(config, self.catalog, canary),
                toolsets=[build_toolset(self.catalog, config.tools)],
                retries=2,
            )

            @agent.output_validator
            def validate(ctx: RunContext[TurnDeps], reply: AgentReply) -> AgentReply:
                problem = check_reply(
                    reply,
                    retrieved_refs=set(ctx.deps.retrieved),
                    intents=config.intents,
                    canary=canary,
                    citations_required=citations_required,
                )
                if problem is not None:
                    raise ModelRetry(problem)
                return reply

            result = await agent.run(
                text,
                deps=deps,
                message_history=history_messages(history),
                usage_limits=UsageLimits(
                    request_limit=config.policy.max_model_requests,
                    tool_calls_limit=config.policy.max_tool_calls,
                    total_tokens_limit=config.policy.max_total_tokens,
                ),
                timeout=config.policy.turn_timeout_s,
                model_settings={"temperature": 0.2},
            )
            return result.output, result.usage, None
        except Exception as error:
            error_code = _error_code(error)
            if error_code == "internal_error":
                log.exception("turn_crashed", turn_id=str(deps.turn_id))
            else:
                log.warning("turn_failed", turn_id=str(deps.turn_id), error=error_code)
            grounding = Grounding.NOT_FOUND if deps.retrieval_failed else Grounding.NOT_APPLICABLE
            return AgentReply(message=FALLBACK_MESSAGE, grounding=grounding), None, error_code

    # Step 3 ---------------------------------------------------------------------------------

    async def _finish(
        self,
        deps: TurnDeps,
        reply: AgentReply,
        usage: RunUsage | None,
        error_code: str | None,
        latency_ms: int,
    ) -> None:
        async with self.sessions() as session:
            turn = await session.get_one(Turn, deps.turn_id)
            turn.status = "failed" if error_code else "completed"
            turn.error_code = error_code
            turn.finished_at = datetime.now(UTC)
            turn.latency_ms = latency_ms
            turn.tool_call_count = len(deps.tool_calls)
            if usage is not None:
                turn.requests = usage.requests
                turn.input_tokens = usage.input_tokens
                turn.output_tokens = usage.output_tokens
            session.add(
                Message(
                    org_id=deps.org_id,
                    conversation_id=deps.conversation_id,
                    turn_id=deps.turn_id,
                    role="assistant",
                    content=reply.message,
                    citations=reply.citations,
                    intent=reply.intent,
                    grounding=reply.grounding.value,
                    requests_consent=reply.requests_consent,
                )
            )
            for call in deps.tool_calls:
                session.add(
                    ToolCall(
                        org_id=deps.org_id,
                        turn_id=deps.turn_id,
                        tool=call.tool,
                        args=call.args,
                        status=call.status,
                        detail=call.detail,
                        latency_ms=call.latency_ms,
                    )
                )
            await session.commit()


def _error_code(error: Exception) -> str:
    if isinstance(error, InferenceNotConfigured):
        return "inference_not_configured"
    if isinstance(error, UsageLimitExceeded):
        return "usage_limit"
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, ModelAPIError):
        return "provider_error"
    if isinstance(error, UnexpectedModelBehavior):
        return "invalid_output"
    return "internal_error"


async def _turn_by_client_id(
    session: AsyncSession, conversation_id: UUID, client_message_id: str
) -> Turn | None:
    return await session.scalar(
        select(Turn).where(
            Turn.conversation_id == conversation_id,
            Turn.client_message_id == client_message_id,
        )
    )


async def _check_same_text(session: AsyncSession, turn: Turn, text: str) -> None:
    """A client_message_id names one message. Reusing it for different text is a client bug."""
    stored_text = await session.scalar(
        select(Message.content).where(Message.turn_id == turn.id, Message.role == "user")
    )
    if stored_text != text:
        raise TurnRejected(
            "message_id_reused", "This client_message_id was already used for another message."
        )


async def _new_turn(
    session: AsyncSession,
    conversation: Conversation,
    version: AgentVersion,
    config: AgentConfig,
    client_message_id: str,
    text: str,
) -> Turn:
    """Check the Execution Policy, then add a 'running' Turn and the user's message."""
    policy = config.policy
    if len(text) > policy.max_input_chars:
        raise TurnRejected(
            "input_too_long", f"Messages are limited to {policy.max_input_chars} characters."
        )
    turn_count = await session.scalar(
        select(func.count()).where(Turn.conversation_id == conversation.id)
    )
    if (turn_count or 0) >= policy.max_turns_per_conversation:
        raise TurnRejected(
            "conversation_limit", "This conversation is full. Please start a new one."
        )

    turn = Turn(
        org_id=conversation.org_id,
        conversation_id=conversation.id,
        version_id=version.id,
        client_message_id=client_message_id,
        status="running",
        model=config.model,
    )
    session.add(turn)
    await session.flush()  # gives the Turn its id
    session.add(
        Message(
            org_id=conversation.org_id,
            conversation_id=conversation.id,
            turn_id=turn.id,
            role="user",
            content=text,
        )
    )
    return turn


async def _history(
    session: AsyncSession, conversation_id: UUID, current_turn_id: UUID, limit: int
) -> list[tuple[Role, str]]:
    """The last `limit` messages of finished Turns that came before this one, oldest first."""
    if limit == 0:
        return []
    # When the current Turn was created (a subquery, so it runs inside the same SQL statement).
    current_created_at = select(Turn.created_at).where(Turn.id == current_turn_id).scalar_subquery()
    earlier = messages_in_order(conversation_id).where(
        Turn.created_at < current_created_at,
        Turn.status.in_(["completed", "failed"]),  # skip Turns still running or interrupted
    )
    rows = list(await session.scalars(earlier))[-limit:]  # keep only the newest `limit`
    history: list[tuple[Role, str]] = []
    for message in rows:
        role: Role = "user" if message.role == "user" else "assistant"
        history.append((role, message.content))
    return history


async def _stored_result(session: AsyncSession, turn: Turn) -> TurnResult:
    message = await session.scalar(
        select(Message).where(Message.turn_id == turn.id, Message.role == "assistant")
    )
    assert message is not None, "a finished Turn always has an assistant message"
    reply = AgentReply(
        message=message.content,
        citations=message.citations,
        intent=message.intent,
        grounding=Grounding(message.grounding or Grounding.NOT_APPLICABLE),
        requests_consent=message.requests_consent,
    )
    return TurnResult(turn_id=turn.id, status=turn.status, reply=reply)
