"""Conversations, Turns, Messages and Tool calls: the record of everything an Agent did.

A Turn is one user message and the Agent's reply. Its `client_message_id` is unique within the
Conversation, so a client that resends the same message gets the stored reply, not a second Turn.
Messages are always ordered by their Turn (oldest first), then the user's before the Agent's.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import (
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

from founding.core.db import Base, IdMixin, TimestampMixin
from founding.core.identity import Principal
from founding.harness.agents import Agent
from founding.harness.reply import AgentReply, Grounding


class Conversation(IdMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    # The Version is fixed when the Conversation starts; a later Publication doesn't change it.
    version_id: Mapped[UUID] = mapped_column(ForeignKey("agent_versions.id"))
    channel: Mapped[str] = mapped_column(String(16))  # live | playground | eval
    visitor_id: Mapped[str] = mapped_column(String(64))  # the token subject that owns it


class Turn(IdMixin, Base):
    __tablename__ = "turns"
    __table_args__ = (UniqueConstraint("conversation_id", "client_message_id"),)

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    version_id: Mapped[UUID] = mapped_column(ForeignKey("agent_versions.id"))
    client_message_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16))  # running | completed | failed | interrupted
    model: Mapped[str] = mapped_column(String(200))
    # created_at orders the Turns of a Conversation. clock_timestamp() is the moment of the
    # INSERT (after the conversation lock), unlike now(), which is when the transaction began.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    # started_at moves when an interrupted Turn is run again.
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    tool_call_count: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64))


class Message(IdMixin, TimestampMixin, Base):
    __tablename__ = "messages"

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    turn_id: Mapped[UUID] = mapped_column(ForeignKey("turns.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[str]] = mapped_column(JSONB, default=list)
    intent: Mapped[str | None] = mapped_column(String(64))
    grounding: Mapped[str | None] = mapped_column(String(16))
    requests_consent: Mapped[bool] = mapped_column(default=False)


class ToolCall(IdMixin, TimestampMixin, Base):
    __tablename__ = "tool_calls"

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    turn_id: Mapped[UUID] = mapped_column(ForeignKey("turns.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)  # redacted
    status: Mapped[str] = mapped_column(String(16))  # ok | denied | error
    detail: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int] = mapped_column(Integer)


class ConversationNotFound(Exception):
    pass


class AgentNotLive(Exception):
    """The Agent doesn't exist for this Org, or has no Live Version yet."""


async def start_live_conversation(session: AsyncSession, principal: Principal) -> Conversation:
    """A new Conversation with the Visitor's Agent, pinned to its current Live Version."""
    agent = await session.get(Agent, principal.agent_id)
    if agent is None or agent.org_id != principal.org_id or agent.live_version_id is None:
        raise AgentNotLive(str(principal.agent_id))
    return await start_conversation(session, principal, agent.live_version_id)


async def start_conversation(
    session: AsyncSession, principal: Principal, version_id: UUID, channel: str = "live"
) -> Conversation:
    assert principal.agent_id is not None
    conversation = Conversation(
        org_id=principal.org_id,
        agent_id=principal.agent_id,
        version_id=version_id,
        channel=channel,
        visitor_id=principal.subject,
    )
    session.add(conversation)
    await session.flush()
    return conversation


async def get_own_conversation(
    session: AsyncSession, principal: Principal, conversation_id: UUID, lock: bool = False
) -> Conversation:
    """The Conversation, if this Visitor owns it. Anything else looks like "not found".

    lock=True holds a row lock until the transaction ends, so requests for the same
    Conversation take turns (one waits for the other) instead of racing.
    """
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.org_id == principal.org_id,
        Conversation.agent_id == principal.agent_id,
        Conversation.visitor_id == principal.subject,
    )
    if lock:
        query = query.with_for_update()
    conversation = await session.scalar(query)
    if conversation is None:
        raise ConversationNotFound(str(conversation_id))
    return conversation


def messages_in_order(conversation_id: UUID) -> Select[Message]:
    """All Messages of a Conversation: by Turn, oldest first; in a Turn, the user's first."""
    user_first = case((Message.role == "user", 0), else_=1)
    return (
        select(Message)
        .join(Turn, Turn.id == Message.turn_id)
        .where(Message.conversation_id == conversation_id)
        .order_by(Turn.created_at, user_first)
    )


async def list_messages(session: AsyncSession, conversation: Conversation) -> list[Message]:
    return list(await session.scalars(messages_in_order(conversation.id)))


# A Turn can't legitimately run longer than this: the policy timeout is at most 120 seconds.
STALE_TURN_SECONDS = 300


async def mark_stale_turns_interrupted(
    session: AsyncSession, older_than_s: int = STALE_TURN_SECONDS
) -> int:
    """Turns still 'running' long after any timeout died with a crashed process.

    Marking them 'interrupted' lets the client resend the same message and get a fresh Turn.
    """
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
    """Rebuild the Agent's reply from its stored assistant Message."""
    return AgentReply(
        message=message.content,
        citations=message.citations,
        intent=message.intent,
        grounding=Grounding(message.grounding or Grounding.NOT_APPLICABLE),
        requests_consent=message.requests_consent,
    )
