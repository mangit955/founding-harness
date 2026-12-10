"""Agents and their Versions.

An Agent has one editable Draft and a pointer to its Live Version. A Version is a frozen copy of
an AgentConfig with a content hash. Approval and Publication rules arrive in slice 4; until then
`upsert_live_agent` (used by the seed command) publishes directly.
"""

import hashlib
import json
from uuid import UUID

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, IdMixin, TimestampMixin
from founding.core.identity import Org
from founding.harness.config import AgentConfig


class Agent(IdMixin, TimestampMixin, Base):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("org_id", "slug"),)

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(100))
    draft_config: Mapped[dict[str, object]] = mapped_column(JSONB)
    draft_revision: Mapped[int] = mapped_column(Integer, default=1)
    # use_alter: agents and agent_versions point at each other.
    live_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_versions.id", use_alter=True, ondelete="SET NULL")
    )


class AgentVersion(IdMixin, TimestampMixin, Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "number"),)

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict[str, object]] = mapped_column(JSONB)
    config_hash: Mapped[str] = mapped_column(String(64))

    def agent_config(self) -> AgentConfig:
        return AgentConfig.model_validate(self.config)


def config_hash(config: AgentConfig) -> str:
    """Same config, same hash: key order and whitespace don't matter."""
    canonical = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def find_live_agent(
    session: AsyncSession, org_slug: str, agent_slug: str
) -> tuple[Agent, AgentVersion] | None:
    """The Agent and its Live Version, or None if either doesn't exist."""
    row = (
        await session.execute(
            select(Agent, AgentVersion)
            .join(Org, Org.id == Agent.org_id)
            .join(AgentVersion, AgentVersion.id == Agent.live_version_id)
            .where(Org.slug == org_slug, Agent.slug == agent_slug)
        )
    ).first()
    return None if row is None else (row[0], row[1])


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


async def freeze_version(session: AsyncSession, agent: Agent, config: AgentConfig) -> AgentVersion:
    """Store `config` as the Agent's next Version. It isn't live until it is published."""
    last_number = await session.scalar(
        select(func.max(AgentVersion.number)).where(AgentVersion.agent_id == agent.id)
    )
    version = AgentVersion(
        org_id=agent.org_id,
        agent_id=agent.id,
        number=(last_number or 0) + 1,
        config=config.model_dump(mode="json"),
        config_hash=config_hash(config),
    )
    session.add(version)
    await session.flush()
    return version


async def upsert_live_agent(
    session: AsyncSession, org_id: UUID, slug: str, config: AgentConfig
) -> AgentVersion:
    """Create or update an Agent so its Live Version holds `config`. Unchanged config: no-op.

    Used by the seed command only. Slice 4 puts evaluation and Approval before publishing.
    """
    agent = await get_or_create_agent(session, org_id, slug, config)
    if agent.live_version_id is not None:
        live = await session.get_one(AgentVersion, agent.live_version_id)
        if live.config_hash == config_hash(config):
            return live

    version = await freeze_version(session, agent, config)
    agent.name = config.name
    agent.draft_config = config.model_dump(mode="json")
    agent.live_version_id = version.id
    return version
