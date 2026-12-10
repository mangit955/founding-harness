from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

MAX_TURN_TIMEOUT_S = 120


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_model_requests: int = Field(default=6, ge=1, le=20)
    max_tool_calls: int = Field(default=6, ge=0, le=20)
    max_total_tokens: int = Field(default=40_000, ge=1_000, le=200_000)
    turn_timeout_s: float = Field(default=45, gt=0, le=MAX_TURN_TIMEOUT_S)
    max_input_chars: int = Field(default=2_000, ge=1, le=10_000)
    max_history_messages: int = Field(default=12, ge=0, le=50)
    max_turns_per_conversation: int = Field(default=40, ge=1, le=200)


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    model: str = Field(description="A model id from the Catalog")
    instructions: str = Field(min_length=1, max_length=8_000)
    skills: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    knowledge_sources: list[str] = Field(default_factory=list, description="Knowledge Source slugs")
    intents: list[str] = Field(default_factory=list)
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    eval_dataset: str | None = Field(
        default=None,
        pattern=r"^[a-z0-9-]+$",
        description="Name of the Eval Dataset in content/evals",
    )


def load_agent_config(path: Path) -> AgentConfig:
    return AgentConfig.model_validate(yaml.safe_load(path.read_text()))
