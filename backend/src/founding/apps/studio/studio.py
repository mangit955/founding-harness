from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.apps.studio.operations import Operation, OperationRejected, apply_operations
from founding.core.knowledge.models import KnowledgeSource
from founding.harness.agents import Agent
from founding.harness.builtin import DEFAULT_MODEL
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig
from founding.harness.evals.cases import dataset_names
from founding.harness.releases import DraftConflict, save_draft, validate_config

STARTER_DRAFT = AgentConfig(
    name="New Agent",
    model=DEFAULT_MODEL,
    instructions="Describe what this Agent does.",
)


@dataclass(frozen=True)
class StudioCatalog:
    catalog: Catalog
    knowledge_sources: dict[str, str]
    eval_datasets: list[str]


@dataclass(frozen=True)
class FieldChange:
    field: str
    before: Any
    after: Any


async def studio_catalog(
    session: AsyncSession, catalog: Catalog, org_id: UUID, content_dir: Path
) -> StudioCatalog:
    rows = await session.execute(
        select(KnowledgeSource.slug, KnowledgeSource.name)
        .where(KnowledgeSource.org_id == org_id)
        .order_by(KnowledgeSource.slug)
    )
    sources = {slug: name for slug, name in rows}
    return StudioCatalog(catalog, sources, dataset_names(content_dir))


def revise(
    studio: StudioCatalog, draft: dict[str, Any], operations: list[Operation]
) -> AgentConfig:
    raw = apply_operations(draft, operations)
    config = validate_config(studio.catalog, set(studio.knowledge_sources), raw)
    if config.eval_dataset is not None and config.eval_dataset not in studio.eval_datasets:
        raise OperationRejected(f"unknown eval dataset: {config.eval_dataset}")
    return config


def new_agent_config(studio: StudioCatalog, operations: list[Operation]) -> AgentConfig:
    config = revise(studio, STARTER_DRAFT.model_dump(mode="json"), operations)
    missing = [
        field
        for field, unset in (
            ("name", config.name == STARTER_DRAFT.name),
            ("instructions", config.instructions == STARTER_DRAFT.instructions),
            ("intents", not config.intents),
        )
        if unset
    ]
    if missing:
        raise OperationRejected(f"a new Agent needs its own {', '.join(missing)}")
    return config


def field_changes(before: AgentConfig, after: AgentConfig) -> list[FieldChange]:
    old, new = before.model_dump(mode="json"), after.model_dump(mode="json")
    changes = []
    for field in AgentConfig.model_fields:
        if field == "policy":
            changes += [
                FieldChange(f"policy.{key}", old["policy"][key], value)
                for key, value in new["policy"].items()
                if old["policy"][key] != value
            ]
        elif old[field] != new[field]:
            changes.append(FieldChange(field, old[field], new[field]))
    return changes


async def apply_to_draft(
    session: AsyncSession,
    studio: StudioCatalog,
    agent: Agent,
    operations: list[Operation],
    expected_revision: int,
) -> Agent:
    if agent.draft_revision != expected_revision:
        raise DraftConflict(
            f"the Draft is at revision {agent.draft_revision}, not {expected_revision}"
        )
    config = revise(studio, agent.draft_config, operations)
    return await save_draft(
        session, studio.catalog, agent, config.model_dump(mode="json"), expected_revision
    )
