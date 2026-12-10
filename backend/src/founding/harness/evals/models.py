from datetime import datetime
from typing import Any, Literal, get_args
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, OrgScoped, TimestampMixin
from founding.harness.agents import AgentVersion

EvalRunStatus = Literal["queued", "running", "passed", "failed"]
FinishedRunStatus = Literal["passed", "failed"]
FINISHED_RUN_STATUSES: tuple[FinishedRunStatus, ...] = get_args(FinishedRunStatus)


class EvalRun(OrgScoped, TimestampMixin, Base):
    __tablename__ = "eval_runs"

    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_versions.id", ondelete="CASCADE"), index=True
    )
    dataset: Mapped[str] = mapped_column(String(64))
    status: Mapped[EvalRunStatus] = mapped_column(String(16), default="queued")
    started_by: Mapped[str] = mapped_column(String(200))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    case_count: Mapped[int] = mapped_column(Integer, default=0)
    passed_count: Mapped[int] = mapped_column(Integer, default=0)
    mandatory_failed: Mapped[list[str]] = mapped_column(JSONB, default=list)
    report_blob_key: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)


class EvalResult(OrgScoped, TimestampMixin, Base):
    __tablename__ = "eval_results"
    __table_args__ = (UniqueConstraint("run_id", "case_id"),)

    run_id: Mapped[UUID] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"))
    case_id: Mapped[str] = mapped_column(String(64))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64))
    mandatory: Mapped[bool] = mapped_column(Boolean)
    passed: Mapped[bool] = mapped_column(Boolean)
    sandbox: Mapped[str] = mapped_column(String(64))
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


async def latest_run(session: AsyncSession, version: AgentVersion) -> EvalRun | None:
    return await session.scalar(
        select(EvalRun)
        .where(EvalRun.org_id == version.org_id, EvalRun.version_id == version.id)
        .order_by(EvalRun.created_at.desc())
        .limit(1)
    )


async def list_results(session: AsyncSession, run: EvalRun) -> list[EvalResult]:
    return list(
        await session.scalars(
            select(EvalResult)
            .where(EvalResult.org_id == run.org_id, EvalResult.run_id == run.id)
            .order_by(EvalResult.number)
        )
    )
