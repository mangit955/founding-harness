"""The Catalog: the fixed, code-defined Tools, Skills and models an Agent may select from.

Apps register their Tools and Skills here at startup, so the harness never imports app code.
Nothing outside the Catalog can be configured: `validate_config` rejects unknown ids.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from founding.core.identity import PrincipalKind
from founding.harness.config import AgentConfig
from founding.harness.deps import TurnDeps

# A precondition looks at the Turn and returns a reason to deny the call, or None to allow it.
Precondition = Callable[[TurnDeps], str | None]


@dataclass(frozen=True)
class ToolSpec:
    id: str
    # A PydanticAI tool function. Its first parameter is RunContext[TurnDeps].
    function: Callable[..., Any]
    side_effect: bool  # True if it changes data (save a lead), False if it only reads
    allowed_principals: frozenset[PrincipalKind]
    precondition: Precondition | None = None
    needs_knowledge_sources: bool = False  # the Agent must list at least one Knowledge Source


@dataclass(frozen=True)
class SkillSpec:
    id: str
    guidance: str  # added to the instructions when an Agent uses this Skill
    required_tools: tuple[str, ...] = ()
    requires_citations: bool = False  # replies marked "answered" must cite documents


@dataclass(frozen=True)
class ModelSpec:
    id: str  # the OpenRouter model id
    label: str
    free: bool = False


@dataclass
class Catalog:
    tools: dict[str, ToolSpec] = field(default_factory=dict)
    skills: dict[str, SkillSpec] = field(default_factory=dict)
    models: dict[str, ModelSpec] = field(default_factory=dict)

    def add_tool(self, spec: ToolSpec) -> None:
        self._check_new(spec.id, self.tools)
        self.tools[spec.id] = spec

    def add_skill(self, spec: SkillSpec) -> None:
        self._check_new(spec.id, self.skills)
        self.skills[spec.id] = spec

    def add_model(self, spec: ModelSpec) -> None:
        self._check_new(spec.id, self.models)
        self.models[spec.id] = spec

    def validate_config(self, config: AgentConfig) -> list[str]:
        """Return every problem with `config` against this Catalog; an empty list means valid."""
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
