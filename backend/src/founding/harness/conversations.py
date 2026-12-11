from datetime import datetime, timedelta
from typing import Any, Literal, get_args
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Select,
    String,
    Text,
    UniqueConstraint,
    case,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, NotFound, OrgScoped, TimestampMixin, get_in_org
from founding.core.identity import AccessDenied, Principal
from founding.harness.agents import Agent, AgentVersion
from founding.harness.config import MAX_TURN_TIMEOUT_S, AgentConfig
from founding.harness.context import ConsentStatus, Role
from founding.harness.deps import ToolCallStatus
from founding.harness.reply import AgentReply, Grounding

Channel = Literal["live", "playground", "eval"]
LIVE_SCOPE = "live"
PLAYGROUND_SCOPE_PREFIX = "playground:"
DRAFT_LABEL = "draft"
TurnStatus = Literal["running", "completed", "failed", "interrupted"]
FinishedTurnStatus = Literal["completed", "failed"]
FINISHED_TURN_STATUSES: tuple[FinishedTurnStatus, ...] = get_args(FinishedTurnStatus)


class Conversation(OrgScoped, TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "(channel = 'playground') = (version_id IS NULL)", name="playground_runs_the_draft"
        ),
    )

    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_versions.id"))
    channel: Mapped[Channel] = mapped_column(String(16))
    scope: Mapped[str] = mapped_column(String(64), default=LIVE_SCOPE, server_default=LIVE_SCOPE)
    visitor_id: Mapped[str] = mapped_column(String(64))
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    consent_status: Mapped[ConsentStatus | None] = mapped_column(String(16))
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_text: Mapped[str | None] = mapped_column(Text)
    consent_email: Mapped[str | None] = mapped_column(String(320))


class Turn(OrgScoped, Base):
    __tablename__ = "turns"
    __table_args__ = (UniqueConstraint("conversation_id", "client_message_id"),)

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    version_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_versions.id"))
    client_message_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[TurnStatus] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    tool_call_count: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64))
    trace_id: Mapped[str | None] = mapped_column(String(64))


class Message(OrgScoped, TimestampMixin, Base):
    __tablename__ = "messages"

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    turn_id: Mapped[UUID] = mapped_column(ForeignKey("turns.id", ondelete="CASCADE"))
    role: Mapped[Role] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[str]] = mapped_column(JSONB, default=list)
    intent: Mapped[str | None] = mapped_column(String(64))
    grounding: Mapped[str | None] = mapped_column(String(16))
    requests_consent: Mapped[bool] = mapped_column(default=False)


class ToolCall(OrgScoped, TimestampMixin, Base):
    __tablename__ = "tool_calls"

    turn_id: Mapped[UUID] = mapped_column(ForeignKey("turns.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[ToolCallStatus] = mapped_column(String(16))
    detail: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int] = mapped_column(Integer)


def finished_status(turn: Turn) -> FinishedTurnStatus | None:
    match turn.status:
        case "completed" | "failed":
            return turn.status
        case _:
            return None


class ConversationNotFound(NotFound):
    pass


class AgentNotLive(Exception):
    pass


async def start_live_conversation(session: AsyncSession, principal: Principal) -> Conversation:
    agent = await session.get(Agent, principal.agent_id)
    if agent is None or agent.org_id != principal.org_id or agent.live_version_id is None:
        raise AgentNotLive(str(principal.agent_id))
    return await start_conversation(session, principal, agent.live_version_id)


async def start_conversation(
    session: AsyncSession,
    principal: Principal,
    version_id: UUID,
    channel: Channel = "live",
    scope: str = LIVE_SCOPE,
) -> Conversation:
    assert principal.agent_id is not None
    conversation = Conversation(
        org_id=principal.org_id,
        agent_id=principal.agent_id,
        version_id=version_id,
        channel=channel,
        scope=scope,
        visitor_id=principal.subject,
    )
    session.add(conversation)
    await session.flush()
    return conversation


async def start_playground_conversation(
    session: AsyncSession, principal: Principal
) -> Conversation:
    assert principal.agent_id is not None
    conversation = Conversation(
        org_id=principal.org_id,
        agent_id=principal.agent_id,
        version_id=None,
        channel="playground",
        scope=f"{PLAYGROUND_SCOPE_PREFIX}{uuid4().hex}",
        visitor_id=principal.subject,
    )
    session.add(conversation)
    await session.flush()
    return conversation


async def conversation_config(
    session: AsyncSession, conversation: Conversation
) -> tuple[AgentConfig, AgentVersion | None]:
    if conversation.version_id is None:
        agent = await get_in_org(session, Agent, conversation.org_id, conversation.agent_id)
        return AgentConfig.model_validate(agent.draft_config), None
    version = await get_in_org(session, AgentVersion, conversation.org_id, conversation.version_id)
    return version.agent_config(), version


async def get_own_conversation(
    session: AsyncSession, principal: Principal, conversation_id: UUID, lock: bool = False
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.org_id == principal.org_id,
        Conversation.agent_id == principal.agent_id,
        Conversation.visitor_id == principal.subject,
    )
    if lock:
        query = query.with_for_update()
    conversation = await session.scalar(query)
    if conversation is not None:
        return conversation
    owning_agent = await session.scalar(
        select(Conversation.agent_id).where(
            Conversation.id == conversation_id, Conversation.org_id == principal.org_id
        )
    )
    if owning_agent is not None and owning_agent != principal.agent_id:
        raise AccessDenied("this Visitor token is for another Agent")
    raise ConversationNotFound(str(conversation_id))


def messages_in_order(conversation_id: UUID) -> Select[Message]:
    user_first = case((Message.role == "user", 0), else_=1)
    return (
        select(Message)
        .join(Turn, Turn.id == Message.turn_id)
        .where(Message.conversation_id == conversation_id)
        .order_by(Turn.created_at, user_first)
    )


async def list_messages(session: AsyncSession, conversation: Conversation) -> list[Message]:
    query = messages_in_order(conversation.id).where(Message.org_id == conversation.org_id)
    return list(await session.scalars(query))


RECENT_CONVERSATIONS = 50


async def list_conversations(session: AsyncSession, org_id: UUID) -> list[Conversation]:
    return list(
        await session.scalars(
            select(Conversation)
            .where(Conversation.org_id == org_id, Conversation.scope == LIVE_SCOPE)
            .order_by(Conversation.created_at.desc())
            .limit(RECENT_CONVERSATIONS)
        )
    )


async def list_turns(session: AsyncSession, conversation: Conversation) -> list[Turn]:
    return list(
        await session.scalars(
            select(Turn)
            .where(Turn.org_id == conversation.org_id, Turn.conversation_id == conversation.id)
            .order_by(Turn.created_at)
        )
    )


FINISH_GRACE_SECONDS = 30
STALE_TURN_SECONDS = MAX_TURN_TIMEOUT_S + FINISH_GRACE_SECONDS


def can_rerun(turn: Turn, turn_timeout_s: float, now: datetime) -> bool:
    if turn.status == "interrupted":
        return True
    deadline = now - timedelta(seconds=turn_timeout_s + FINISH_GRACE_SECONDS)
    return turn.status == "running" and turn.started_at < deadline


async def mark_stale_turns_interrupted(
    session: AsyncSession, older_than_s: int = STALE_TURN_SECONDS
) -> int:
    result = await session.execute(
        update(Turn)
        .where(
            Turn.status == "running",
            Turn.started_at < func.now() - timedelta(seconds=older_than_s),
        )
        .values(status="interrupted", finished_at=func.now())
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


def reply_from_message(message: Message) -> AgentReply:
    return AgentReply(
        message=message.content,
        citations=message.citations,
        intent=message.intent,
        grounding=Grounding(message.grounding or Grounding.NOT_APPLICABLE),
        requests_consent=message.requests_consent,
    )
