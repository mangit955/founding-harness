import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, OrgScoped, TimestampMixin
from founding.core.identity import Org
from founding.harness.config import AgentConfig

VersionStatus = Literal["candidate", "passed", "failed", "approved"]
ReleaseAction = Literal["publish", "rollback"]
SEED_ACTOR = "seed"


class Agent(OrgScoped, TimestampMixin, Base):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("org_id", "slug"),)

    slug: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(100))
    draft_config: Mapped[dict[str, object]] = mapped_column(JSONB)
    draft_revision: Mapped[int] = mapped_column(Integer, default=1)
    live_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_versions.id", use_alter=True, ondelete="SET NULL")
    )


class AgentVersion(OrgScoped, TimestampMixin, Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "number"),)

    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict[str, object]] = mapped_column(JSONB)
    config_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[VersionStatus] = mapped_column(
        String(16), default="candidate", server_default="candidate"
    )
    submitted_by: Mapped[str | None] = mapped_column(String(200))
    approved_by: Mapped[str | None] = mapped_column(String(200))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    export_blob_key: Mapped[str | None] = mapped_column(String(300))

    def agent_config(self) -> AgentConfig:
        return AgentConfig.model_validate(self.config)


class Release(OrgScoped, Base):
    __tablename__ = "releases"

    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("agent_versions.id", ondelete="CASCADE"))
    action: Mapped[ReleaseAction] = mapped_column(String(16))
    actor: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


def config_hash(config: AgentConfig) -> str:
    canonical = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def find_live_agent(session: AsyncSession, org_slug: str, agent_slug: str) -> Agent | None:
    return await session.scalar(
        select(Agent)
        .join(Org, Org.id == Agent.org_id)
        .where(Org.slug == org_slug, Agent.slug == agent_slug, Agent.live_version_id.is_not(None))
    )


async def get_or_create_agent(
    session: AsyncSession, org_id: UUID, slug: str, config: AgentConfig
) -> Agent:
    agent = await session.scalar(select(Agent).where(Agent.org_id == org_id, Agent.slug == slug))
    if agent is None:
        agent = Agent(
            org_id=org_id, slug=slug, name=config.name, draft_config=config.model_dump(mode="json")
        )
        session.add(agent)
        await session.flush()
    return agent


SLUG_MAX_LENGTH = 48
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def slug_for(name: str) -> str:
    return _NOT_SLUG.sub("-", name.lower()).strip("-")[:SLUG_MAX_LENGTH].strip("-") or "agent"


async def create_draft_agent(session: AsyncSession, org_id: UUID, config: AgentConfig) -> Agent:
    base = slug_for(config.name)
    taken = set(
        await session.scalars(
            select(Agent.slug).where(Agent.org_id == org_id, Agent.slug.startswith(base))
        )
    )
    slug = next(
        candidate
        for candidate in (base if n == 1 else f"{base}-{n}" for n in range(1, len(taken) + 2))
        if candidate not in taken
    )
    agent = Agent(
        org_id=org_id, slug=slug, name=config.name, draft_config=config.model_dump(mode="json")
    )
    session.add(agent)
    await session.flush()
    return agent


async def freeze_version(
    session: AsyncSession, agent: Agent, config: AgentConfig, submitted_by: str | None = None
) -> AgentVersion:
    last_number = await session.scalar(
        select(func.max(AgentVersion.number)).where(AgentVersion.agent_id == agent.id)
    )
    version = AgentVersion(
        org_id=agent.org_id,
        agent_id=agent.id,
        number=(last_number or 0) + 1,
        config=config.model_dump(mode="json"),
        config_hash=config_hash(config),
        submitted_by=submitted_by,
    )
    session.add(version)
    await session.flush()
    return version


async def go_live(
    session: AsyncSession,
    agent: Agent,
    version: AgentVersion,
    action: ReleaseAction,
    actor: str,
    reason: str | None,
) -> Release:
    agent.live_version_id = version.id
    release = Release(
        org_id=agent.org_id,
        agent_id=agent.id,
        version_id=version.id,
        action=action,
        actor=actor,
        reason=reason,
    )
    session.add(release)
    await session.flush()
    return release


def _draft_hash(agent: Agent) -> str | None:
    try:
        return config_hash(AgentConfig.model_validate(agent.draft_config))
    except ValidationError:
        return None


async def _seed_draft(session: AsyncSession, agent: Agent, config: AgentConfig) -> None:
    await session.refresh(agent, with_for_update=True)
    frozen = set(
        await session.scalars(
            select(AgentVersion.config_hash).where(
                AgentVersion.org_id == agent.org_id, AgentVersion.agent_id == agent.id
            )
        )
    )
    if config_hash(config) in frozen or _draft_hash(agent) not in frozen:
        return
    agent.draft_config = config.model_dump(mode="json")
    agent.draft_revision += 1


async def seed_agent(
    session: AsyncSession, org_id: UUID, slug: str, config: AgentConfig
) -> tuple[Agent, AgentVersion | None]:
    agent = await get_or_create_agent(session, org_id, slug, config)
    if agent.live_version_id is not None:
        await _seed_draft(session, agent, config)
        return agent, None
    version = await freeze_version(session, agent, config, submitted_by=SEED_ACTOR)
    version.status = "approved"
    version.approved_by = SEED_ACTOR
    version.approved_at = datetime.now(UTC)
    agent.name = config.name
    agent.draft_config = config.model_dump(mode="json")
    await go_live(
        session, agent, version, "publish", SEED_ACTOR, "initial Version from the seed content"
    )
    return agent, version


async def list_agents(session: AsyncSession, org_id: UUID) -> list[tuple[Agent, int | None]]:
    rows = await session.execute(
        select(Agent, AgentVersion.number)
        .outerjoin(AgentVersion, AgentVersion.id == Agent.live_version_id)
        .where(Agent.org_id == org_id)
        .order_by(Agent.slug)
    )
    return [(agent, number) for agent, number in rows]


async def list_versions(session: AsyncSession, agent: Agent) -> list[AgentVersion]:
    return list(
        await session.scalars(
            select(AgentVersion)
            .where(AgentVersion.org_id == agent.org_id, AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.number.desc())
        )
    )
