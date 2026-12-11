import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic_ai import Agent, ModelRetry, RunContext, capture_run_messages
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
from founding.core.jobs import JobQueue
from founding.core.knowledge import service as knowledge
from founding.core.knowledge.embedding import Embedder
from founding.core.telemetry import get_logger
from founding.core.tracing import DisabledTracer, TraceContext, Tracer
from founding.harness.agents import AgentVersion, config_hash
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig, ExecutionPolicy
from founding.harness.context import (
    CONSENT_EVENT,
    CONSENT_PROMPT,
    Role,
    build_instructions,
    describe_state,
    history_messages,
)
from founding.harness.conversations import (
    DRAFT_LABEL,
    FINISHED_TURN_STATUSES,
    Conversation,
    FinishedTurnStatus,
    Message,
    ToolCall,
    Turn,
    conversation_config,
    finished_status,
    get_own_conversation,
    messages_in_order,
    reply_from_message,
)
from founding.harness.deps import KnowledgeSearch, TurnDeps
from founding.harness.gate import build_toolset, deny_calls_outside_the_version
from founding.harness.reply import FALLBACK_MESSAGE, AgentReply, Grounding, check_reply

log = get_logger(__name__)

ModelFactory = Callable[[str], Model]
SearchWrapper = Callable[[KnowledgeSearch], KnowledgeSearch]


FINISH_GRACE_SECONDS = 30


class TurnInProgress(Exception):
    pass


class TurnRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class TurnResult:
    turn_id: UUID
    status: FinishedTurnStatus
    reply: AgentReply


@dataclass
class _StartedTurn:
    turn_id: UUID
    org_id: UUID
    config: AgentConfig
    history: list[tuple[Role, str]]
    conversation_state: str
    trace: TraceContext


class TurnRuntime:
    def __init__(
        self,
        catalog: Catalog,
        sessions: async_sessionmaker[AsyncSession],
        embedder: Embedder,
        model_factory: ModelFactory,
        jobs: JobQueue,
        tracer: Tracer | None = None,
        search_wrapper: SearchWrapper | None = None,
    ) -> None:
        self.catalog = catalog
        self.sessions = sessions
        self.embedder = embedder
        self.model_factory = model_factory
        self.jobs = jobs
        self.tracer = tracer or DisabledTracer()
        self.search_wrapper = search_wrapper

    async def run_turn(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> TurnResult:
        stored = await self._find_finished_turn(principal, conversation_id, client_message_id, text)
        if stored is not None:
            return stored

        started = await self._start(principal, conversation_id, client_message_id, text)
        with self.tracer.trace(started.trace) as span:
            result = await self._answer(principal, conversation_id, started, text, span.trace_id)
            span.finish(result.reply.message)
        return result

    async def _answer(
        self,
        principal: Principal,
        conversation_id: UUID,
        started: _StartedTurn,
        text: str,
        trace_id: str | None,
    ) -> TurnResult:
        deps = TurnDeps(
            principal=principal,
            org_id=started.org_id,
            conversation_id=conversation_id,
            turn_id=started.turn_id,
            config=started.config,
            search_knowledge=self._knowledge_search(started.org_id, started.config),
            sessions=self.sessions,
            jobs=self.jobs,
        )
        clock = time.perf_counter()
        reply, usage, error_code = await self._run_model(
            deps, started.history, text, started.conversation_state
        )
        if deps.needs_consent and error_code is None:
            reply = _asking_for_consent(reply)
        latency_ms = int((time.perf_counter() - clock) * 1000)
        status: FinishedTurnStatus = "failed" if error_code else "completed"
        await self._finish(deps, reply, usage, status, error_code, latency_ms, trace_id)
        log.info("turn_finished", turn_id=str(deps.turn_id), status=status, error=error_code)
        return TurnResult(turn_id=deps.turn_id, status=status, reply=reply)

    async def _find_finished_turn(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> TurnResult | None:
        async with self.sessions() as session:
            conversation = await get_own_conversation(session, principal, conversation_id)
            turn = await _turn_by_client_id(session, conversation.id, client_message_id)
            if turn is None or (status := finished_status(turn)) is None:
                return None
            await _check_same_text(session, turn, text)
            return await _stored_result(session, turn, status)

    async def _start(
        self, principal: Principal, conversation_id: UUID, client_message_id: str, text: str
    ) -> _StartedTurn:
        async with self.sessions() as session:
            conversation = await get_own_conversation(
                session, principal, conversation_id, lock=True
            )
            config, version = await conversation_config(session, conversation)
            policy = config.policy

            turn = await _turn_by_client_id(session, conversation.id, client_message_id)
            if turn is not None and turn.status == "running" and _abandoned(turn, policy):
                turn.status = "interrupted"
            if turn is not None and turn.status != "interrupted":
                raise TurnInProgress(client_message_id)
            if turn is not None:
                await _check_same_text(session, turn, text)
                turn.status = "running"
                turn.started_at = datetime.now(UTC)
            else:
                turn = await _new_turn(
                    session, conversation, version, config, client_message_id, text
                )

            history = await _history(session, conversation, turn.id, policy.max_history_messages)
            state = describe_state(conversation.consent_status, conversation.state)
            await session.commit()
            trace = _trace_context(conversation, version, config, turn.id, text)
            return _StartedTurn(turn.id, conversation.org_id, config, history, state, trace)

    def _knowledge_search(self, org_id: UUID, config: AgentConfig) -> KnowledgeSearch:
        async def search(query: str) -> list[knowledge.RetrievedChunk]:
            async with self.sessions() as session:
                return await knowledge.search(
                    session, self.embedder, org_id, config.knowledge_sources, query
                )

        return self.search_wrapper(search) if self.search_wrapper else search

    async def _run_model(
        self, deps: TurnDeps, history: list[tuple[Role, str]], text: str, conversation_state: str
    ) -> tuple[AgentReply, RunUsage | None, str | None]:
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
                instructions=build_instructions(config, self.catalog, canary, conversation_state),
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
                    searched=any(call.tool == "search_knowledge" for call in ctx.deps.tool_calls),
                )
                if problem is not None:
                    raise ModelRetry(problem)
                return reply

            earlier = history_messages(history)
            with capture_run_messages() as messages:
                try:
                    result = await agent.run(
                        text,
                        deps=deps,
                        message_history=earlier,
                        usage_limits=UsageLimits(
                            request_limit=config.policy.max_model_requests,
                            tool_calls_limit=config.policy.max_tool_calls,
                            total_tokens_limit=config.policy.max_total_tokens,
                        ),
                        timeout=config.policy.turn_timeout_s,
                        model_settings={"temperature": 0.2},
                    )
                finally:
                    deny_calls_outside_the_version(self.catalog, deps, messages[len(earlier) :])
            return result.output, result.usage, None
        except Exception as error:
            error_code = failure_code(error)
            if error_code == "internal_error":
                log.exception("turn_crashed", turn_id=str(deps.turn_id))
            else:
                log.warning(
                    "turn_failed", turn_id=str(deps.turn_id), error=error_code, detail=str(error)
                )
            grounding = Grounding.NOT_FOUND if deps.retrieval_failed else Grounding.NOT_APPLICABLE
            return AgentReply(message=FALLBACK_MESSAGE, grounding=grounding), None, error_code

    async def _finish(
        self,
        deps: TurnDeps,
        reply: AgentReply,
        usage: RunUsage | None,
        status: FinishedTurnStatus,
        error_code: str | None,
        latency_ms: int,
        trace_id: str | None,
    ) -> None:
        async with self.sessions() as session:
            turn = await session.get_one(Turn, deps.turn_id)
            turn.status = status
            turn.trace_id = trace_id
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


def _abandoned(turn: Turn, policy: ExecutionPolicy) -> bool:
    deadline = timedelta(seconds=policy.turn_timeout_s + FINISH_GRACE_SECONDS)
    return turn.started_at < datetime.now(UTC) - deadline


def _trace_context(
    conversation: Conversation,
    version: AgentVersion | None,
    config: AgentConfig,
    turn_id: UUID,
    text: str,
) -> TraceContext:
    label = DRAFT_LABEL if version is None else str(version.number)
    return TraceContext(
        name="turn",
        session_id=str(conversation.id),
        version=label,
        metadata={
            "org_id": str(conversation.org_id),
            "agent_id": str(conversation.agent_id),
            "version": label,
            "config_hash": config_hash(config),
            "channel": conversation.channel,
            "scope": conversation.scope,
            "turn_id": str(turn_id),
        },
        tags=[f"agent:{conversation.agent_id}", f"version:{label}", conversation.channel],
        input=text,
    )


def failure_code(error: Exception) -> str:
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
    version: AgentVersion | None,
    config: AgentConfig,
    client_message_id: str,
    text: str,
) -> Turn:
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
        version_id=version.id if version else None,
        client_message_id=client_message_id,
        status="running",
        model=config.model,
    )
    session.add(turn)
    await session.flush()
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


def _asking_for_consent(reply: AgentReply) -> AgentReply:
    message = (
        reply.message if CONSENT_PROMPT in reply.message else f"{reply.message} {CONSENT_PROMPT}"
    )
    return reply.model_copy(update={"message": message, "requests_consent": True})


async def _history(
    session: AsyncSession, conversation: Conversation, current_turn_id: UUID, limit: int
) -> list[tuple[Role, str]]:
    if limit == 0:
        return []
    current_created_at = select(Turn.created_at).where(Turn.id == current_turn_id).scalar_subquery()
    earlier = messages_in_order(conversation.id).where(
        Turn.created_at < current_created_at,
        Turn.status.in_(FINISHED_TURN_STATUSES),
    )
    rows = list(await session.scalars(earlier))[-limit:]
    history: list[tuple[Role, str]] = [(message.role, message.content) for message in rows]
    decided_at = conversation.consent_at
    if conversation.consent_status is not None and decided_at is not None:
        before = sum(1 for message in rows if message.created_at <= decided_at)
        history.insert(before, ("user", CONSENT_EVENT[conversation.consent_status]))
    return history


async def _stored_result(
    session: AsyncSession, turn: Turn, status: FinishedTurnStatus
) -> TurnResult:
    message = await session.scalar(
        select(Message).where(Message.turn_id == turn.id, Message.role == "assistant")
    )
    assert message is not None, "a finished Turn always has an assistant message"
    return TurnResult(turn_id=turn.id, status=status, reply=reply_from_message(message))
