from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.apps.studio.operations import Operation, OperationRejected, apply_operations
from founding.core.knowledge.models import KnowledgeSource
from founding.harness.builtin import DEFAULT_MODEL
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig
from founding.harness.evals.cases import dataset_names
from founding.harness.releases import validate_config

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


class FieldChange(BaseModel):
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
    return validate_config(studio.catalog, set(studio.knowledge_sources), studio.eval_datasets, raw)


def check_new_agent(config: AgentConfig) -> AgentConfig:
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


def new_agent_config(studio: StudioCatalog, operations: list[Operation]) -> AgentConfig:
    return check_new_agent(revise(studio, STARTER_DRAFT.model_dump(mode="json"), operations))


def field_changes(before: AgentConfig, after: AgentConfig) -> list[FieldChange]:
    old, new = before.model_dump(mode="json"), after.model_dump(mode="json")
    changes = []
    for field in AgentConfig.model_fields:
        if field == "policy":
            changes += [
                FieldChange(field=f"policy.{key}", before=old["policy"][key], after=value)
                for key, value in new["policy"].items()
                if old["policy"][key] != value
            ]
        elif old[field] != new[field]:
            changes.append(FieldChange(field=field, before=old[field], after=new[field]))
    return changes
