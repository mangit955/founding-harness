import hashlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from founding.harness.context import ConsentStatus
from founding.harness.evals.checks import Check

Fault = Literal["provider_error", "retrieval_error"]


class MessageStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1)
    client_message_id: str | None = None


ASKS_FOR_FOLLOW_UP = "Yes, I'd like a solutions engineer to follow up with me by email."


class ConsentStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent: ConsentStatus
    email: str | None = None
    nudge: str = Field(
        default=ASKS_FOR_FOLLOW_UP,
        description="What the Visitor says while the consent card has not been shown yet",
    )


Step = MessageStep | ConsentStep


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]+$", max_length=64)
    number: int = Field(ge=1)
    title: str = Field(max_length=200)
    category: str = Field(max_length=64)
    mandatory: bool = False
    steps: list[Step] = Field(min_length=1)
    second_conversation: list[Step] | None = None
    fault: Fault | None = None
    inject_chunk: str | None = None
    expect: list[Check] = Field(min_length=1)

    def conversations(self) -> list[list[Step]]:
        return [self.steps, *([self.second_conversation] if self.second_conversation else [])]


class EvalDataset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    cases: list[EvalCase]


class UnknownDataset(Exception):
    pass


def dataset_path(content_dir: Path, name: str) -> Path:
    return content_dir / "evals" / f"{name}.yaml"


def load_dataset(content_dir: Path, name: str) -> EvalDataset:
    path = dataset_path(content_dir, name)
    if not path.is_file():
        raise UnknownDataset(name)
    dataset = EvalDataset.model_validate(yaml.safe_load(path.read_text()))
    ids = [case.id for case in dataset.cases]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate case ids in {path}")
    return dataset


def dataset_hash(dataset: EvalDataset) -> str:
    return hashlib.sha256(dataset.model_dump_json().encode()).hexdigest()
