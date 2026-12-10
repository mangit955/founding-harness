from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from founding.harness.agents import Agent, Release
from founding.harness.conversations import LIVE_SCOPE, Conversation, Turn
from founding.harness.releases import list_releases


@dataclass(frozen=True)
class ReleaseWindow:
    release: Release
    version_number: int
    starts_at: datetime
    ends_at: datetime | None


@dataclass(frozen=True)
class TurnMetrics:
    conversations: int
    turns: int
    failed_turns: int
    p50_latency_ms: float | None
    p95_latency_ms: float | None
    avg_tokens: float | None

    @property
    def error_rate(self) -> float | None:
        return self.failed_turns / self.turns if self.turns else None


async def release_windows(session: AsyncSession, agent: Agent) -> list[ReleaseWindow]:
    newest_first = await list_releases(session, agent)
    ends = [None, *(release.created_at for release, _ in newest_first)]
    return [
        ReleaseWindow(release, number, release.created_at, ends_at)
        for (release, number), ends_at in zip(newest_first, ends, strict=False)
    ]


def in_window(
    column: InstrumentedAttribute[datetime], starts_at: datetime, ends_at: datetime | None
) -> ColumnElement[bool]:
    after = column >= starts_at
    return after if ends_at is None else and_(after, column < ends_at)


def live_conversations_of(org_id: UUID, version_id: UUID) -> ColumnElement[bool]:
    return and_(
        Conversation.org_id == org_id,
        Conversation.version_id == version_id,
        Conversation.scope == LIVE_SCOPE,
    )


async def turn_metrics(session: AsyncSession, org_id: UUID, window: ReleaseWindow) -> TurnMetrics:
    version_id = window.release.version_id
    conversations = await session.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(
            live_conversations_of(org_id, version_id),
            in_window(Conversation.created_at, window.starts_at, window.ends_at),
        )
    )
    latency = Turn.latency_ms
    row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(Turn.status == "failed"),
                func.percentile_cont(0.5).within_group(latency),
                func.percentile_cont(0.95).within_group(latency),
                func.avg(Turn.input_tokens + Turn.output_tokens),
            )
            .select_from(Turn)
            .join(Conversation, Conversation.id == Turn.conversation_id)
            .where(
                Turn.org_id == org_id,
                Turn.version_id == version_id,
                Conversation.scope == LIVE_SCOPE,
                Turn.status.in_(("completed", "failed")),
                in_window(Turn.created_at, window.starts_at, window.ends_at),
            )
        )
    ).one()
    turns, failed, p50, p95, tokens = row
    return TurnMetrics(
        conversations=conversations or 0,
        turns=turns,
        failed_turns=failed,
        p50_latency_ms=float(p50) if p50 is not None else None,
        p95_latency_ms=float(p95) if p95 is not None else None,
        avg_tokens=float(tokens) if tokens is not None else None,
    )
