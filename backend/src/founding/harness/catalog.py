from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.identity import PrincipalKind
from founding.harness.config import AgentConfig
from founding.harness.deps import TurnDeps

Precondition = Callable[[TurnDeps], str | None]
SandboxRecords = list[dict[str, Any]]
RecordReader = Callable[[AsyncSession, UUID, str], Awaitable[SandboxRecords]]


@dataclass(frozen=True)
class ToolSpec:
    id: str
    function: Callable[..., Any]
    description: str
    side_effect: bool
    allowed_principals: frozenset[PrincipalKind]
    precondition: Precondition | None = None
    needs_knowledge_sources: bool = False


@dataclass(frozen=True)
class SkillSpec:
    id: str
    guidance: str
    required_tools: tuple[str, ...] = ()
    requires_citations: bool = False


@dataclass(frozen=True)
class ModelSpec:
    id: str
    label: str
    free: bool = False


@dataclass
class Catalog:
    tools: dict[str, ToolSpec] = field(default_factory=dict)
    skills: dict[str, SkillSpec] = field(default_factory=dict)
    models: dict[str, ModelSpec] = field(default_factory=dict)
    record_readers: dict[str, RecordReader] = field(default_factory=dict)

    def add_tool(self, spec: ToolSpec) -> None:
        self._check_new(spec.id, self.tools)
        self.tools[spec.id] = spec

    def add_skill(self, spec: SkillSpec) -> None:
        self._check_new(spec.id, self.skills)
        self.skills[spec.id] = spec

    def add_model(self, spec: ModelSpec) -> None:
        self._check_new(spec.id, self.models)
        self.models[spec.id] = spec

    def add_record_reader(self, kind: str, reader: RecordReader) -> None:
        self._check_new(kind, self.record_readers)
        self.record_readers[kind] = reader

    def validate_config(self, config: AgentConfig) -> list[str]:
        errors: list[str] = []
        if config.model not in self.models:
            errors.append(f"unknown model: {config.model}")
        for tool in config.tools:
            if tool not in self.tools:
                errors.append(f"unknown tool: {tool}")
        for skill_id in config.skills:
            skill = self.skills.get(skill_id)
            if skill is None:
                errors.append(f"unknown skill: {skill_id}")
                continue
            for needed in skill.required_tools:
                if needed not in config.tools:
                    errors.append(f"skill {skill_id} needs tool {needed}, which is not listed")
        for tool in config.tools:
            spec = self.tools.get(tool)
            if spec is not None and spec.needs_knowledge_sources and not config.knowledge_sources:
                errors.append(f"{tool} needs at least one knowledge source")
        return errors

    @staticmethod
    def _check_new(item_id: str, registry: dict[str, Any]) -> None:
        if item_id in registry:
            raise ValueError(f"{item_id} is already registered")
