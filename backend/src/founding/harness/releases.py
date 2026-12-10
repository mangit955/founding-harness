import json
from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.db import NotFound
from founding.core.knowledge.models import KnowledgeSource
from founding.core.storage import BlobStore
from founding.harness.agents import (
    Agent,
    AgentVersion,
    Release,
    ReleaseAction,
    config_hash,
    freeze_version,
)
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig
from founding.harness.evals.models import EvalRun, latest_run


class ReleaseRefused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DraftConflict(Exception):
    pass


async def get_version(session: AsyncSession, agent: Agent, number: int) -> AgentVersion:
    version = await session.scalar(
        select(AgentVersion).where(
            AgentVersion.org_id == agent.org_id,
            AgentVersion.agent_id == agent.id,
            AgentVersion.number == number,
        )
    )
    if version is None:
        raise NotFound("Version")
    return version


async def _lock_agent(session: AsyncSession, agent: Agent) -> Agent:
    return await session.get_one(Agent, agent.id, with_for_update=True, populate_existing=True)


async def _lock_version(session: AsyncSession, version: AgentVersion) -> AgentVersion:
    return await session.get_one(
        AgentVersion, version.id, with_for_update={"key_share": True}, populate_existing=True
    )


async def was_published(session: AsyncSession, version: AgentVersion) -> bool:
    found = await session.scalar(
        select(
            exists().where(
                Release.org_id == version.org_id,
                Release.agent_id == version.agent_id,
                Release.version_id == version.id,
            )
        )
    )
    return bool(found)


async def _unknown_sources(session: AsyncSession, org_id: UUID, config: AgentConfig) -> list[str]:
    known = set(
        await session.scalars(
            select(KnowledgeSource.slug).where(
                KnowledgeSource.org_id == org_id,
                KnowledgeSource.slug.in_(config.knowledge_sources),
            )
        )
    )
    return [
        f"unknown knowledge source: {slug}"
        for slug in config.knowledge_sources
        if slug not in known
    ]


async def check_config(
    session: AsyncSession, catalog: Catalog, org_id: UUID, raw: dict[str, object]
) -> AgentConfig:
    try:
        config = AgentConfig.model_validate(raw)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise ReleaseRefused("invalid_config", problems) from error
    errors = catalog.validate_config(config) + await _unknown_sources(session, org_id, config)
    if errors:
        raise ReleaseRefused("invalid_config", "; ".join(errors))
    return config


async def save_draft(
    session: AsyncSession,
    catalog: Catalog,
    agent: Agent,
    raw: dict[str, object],
    expected_revision: int,
) -> Agent:
    agent = await _lock_agent(session, agent)
    if agent.draft_revision != expected_revision:
        raise DraftConflict(
            f"the Draft is at revision {agent.draft_revision}, not {expected_revision}"
        )
    config = await check_config(session, catalog, agent.org_id, raw)
    agent.draft_config = config.model_dump(mode="json")
    agent.draft_revision += 1
    agent.name = config.name
    return agent


async def submit_draft(
    session: AsyncSession, catalog: Catalog, blobs: BlobStore, agent: Agent, actor: str
) -> AgentVersion:
    agent = await _lock_agent(session, agent)
    config = await check_config(session, catalog, agent.org_id, agent.draft_config)
    same = await session.scalar(
        select(AgentVersion).where(
            AgentVersion.org_id == agent.org_id,
            AgentVersion.agent_id == agent.id,
            AgentVersion.config_hash == config_hash(config),
        )
    )
    if same is not None:
        return same
    version = await freeze_version(session, agent, config, submitted_by=actor)
    key = f"versions/{agent.org_id}/{agent.id}/{version.number}.json"
    blobs.put(key, json.dumps(version.config, indent=2, sort_keys=True).encode())
    version.export_blob_key = key
    return version


def _refusal_for_run(version: AgentVersion, run: EvalRun | None) -> ReleaseRefused | None:
    label = f"Version {version.number}"
    if run is None:
        return ReleaseRefused("no_eval_run", f"{label} has no Evaluation Run yet.")
    if run.status in ("queued", "running"):
        return ReleaseRefused("eval_in_progress", f"{label}'s Evaluation Run has not finished.")
    if run.status == "failed" and run.error is not None:
        return ReleaseRefused("eval_run_crashed", f"{label}'s latest Evaluation Run crashed.")
    if run.status == "failed":
        failed = ", ".join(run.mandatory_failed) or "a Mandatory Case"
        return ReleaseRefused(
            "mandatory_case_failed", f"{label} failed Mandatory Cases in its latest run: {failed}."
        )
    return None


async def approve(
    session: AsyncSession, agent: Agent, version: AgentVersion, actor: str
) -> AgentVersion:
    await _lock_agent(session, agent)
    version = await _lock_version(session, version)
    refusal = _refusal_for_run(version, await latest_run(session, version))
    if refusal is not None:
        raise refusal
    if version.status != "approved":
        version.status = "approved"
        version.approved_by = actor
        version.approved_at = datetime.now(UTC)
    return version


def _release(
    agent: Agent, version: AgentVersion, action: ReleaseAction, actor: str, reason: str | None
) -> Release:
    return Release(
        org_id=agent.org_id,
        agent_id=agent.id,
        version_id=version.id,
        action=action,
        actor=actor,
        reason=reason,
    )


async def publish(
    session: AsyncSession, agent: Agent, version: AgentVersion, actor: str, reason: str | None
) -> Release:
    agent = await _lock_agent(session, agent)
    version = await _lock_version(session, version)
    refusal = _refusal_for_run(version, await latest_run(session, version))
    if refusal is not None:
        raise refusal
    if version.status != "approved":
        raise ReleaseRefused("not_approved", f"Version {version.number} is not approved.")
    if agent.live_version_id == version.id:
        raise ReleaseRefused("already_live", f"Version {version.number} is already live.")
    agent.live_version_id = version.id
    release = _release(agent, version, "publish", actor, reason)
    session.add(release)
    await session.flush()
    return release


async def rollback(
    session: AsyncSession, agent: Agent, version: AgentVersion, actor: str, reason: str | None
) -> Release:
    agent = await _lock_agent(session, agent)
    if agent.live_version_id == version.id:
        raise ReleaseRefused("already_live", f"Version {version.number} is already live.")
    if not await was_published(session, version):
        raise ReleaseRefused(
            "never_published",
            f"Version {version.number} was never published, so it can't be rolled back to.",
        )
    agent.live_version_id = version.id
    release = _release(agent, version, "rollback", actor, reason)
    session.add(release)
    await session.flush()
    return release


async def list_releases(session: AsyncSession, agent: Agent) -> list[tuple[Release, int]]:
    rows = await session.execute(
        select(Release, AgentVersion.number)
        .join(AgentVersion, AgentVersion.id == Release.version_id)
        .where(Release.org_id == agent.org_id, Release.agent_id == agent.id)
        .order_by(Release.created_at.desc())
    )
    return [(release, number) for release, number in rows]
