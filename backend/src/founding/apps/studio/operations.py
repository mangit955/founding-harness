from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from founding.harness.releases import ReleaseRefused

PolicyField = Literal[
    "max_model_requests",
    "max_tool_calls",
    "max_total_tokens",
    "turn_timeout_s",
    "max_input_chars",
    "max_history_messages",
    "max_turns_per_conversation",
]


class _Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetName(_Operation):
    op: Literal["set_name"]
    name: str


class SetDescription(_Operation):
    op: Literal["set_description"]
    description: str


class SetInstructions(_Operation):
    op: Literal["set_instructions"]
    instructions: str = Field(description="The complete new instructions; replaces the old text.")


class SetModel(_Operation):
    op: Literal["set_model"]
    model: str = Field(description="A model id from the Catalog")


class AddSkill(_Operation):
    op: Literal["add_skill"]
    skill: str


class RemoveSkill(_Operation):
    op: Literal["remove_skill"]
    skill: str


class AddTool(_Operation):
    op: Literal["add_tool"]
    tool: str


class RemoveTool(_Operation):
    op: Literal["remove_tool"]
    tool: str


class AttachKnowledge(_Operation):
    op: Literal["attach_knowledge"]
    source: str = Field(description="A Knowledge Source slug")


class DetachKnowledge(_Operation):
    op: Literal["detach_knowledge"]
    source: str = Field(description="A Knowledge Source slug")


class SetPolicy(_Operation):
    op: Literal["set_policy"]
    field: PolicyField
    value: float


class SetIntents(_Operation):
    op: Literal["set_intents"]
    intents: list[str] = Field(description="The complete new intent list; replaces the old one.")


class SetEvalDataset(_Operation):
    op: Literal["set_eval_dataset"]
    dataset: str | None = Field(description="An Eval Dataset name from the Catalog, or null")


Operation = Annotated[
    SetName
    | SetDescription
    | SetInstructions
    | SetModel
    | AddSkill
    | RemoveSkill
    | AddTool
    | RemoveTool
    | AttachKnowledge
    | DetachKnowledge
    | SetPolicy
    | SetIntents
    | SetEvalDataset,
    Field(discriminator="op"),
]

ListField = Literal["skills", "tools", "knowledge_sources"]


class OperationRejected(ReleaseRefused):
    def __init__(self, message: str) -> None:
        super().__init__("invalid_operation", message)


def _added(config: dict[str, Any], field: ListField, item: str) -> None:
    items: list[str] = config[field]
    if item not in items:
        items.append(item)


def _removed(config: dict[str, Any], field: ListField, item: str) -> None:
    items: list[str] = config[field]
    if item not in items:
        raise OperationRejected(f"{field}: {item} is not on the Draft, so it can't be removed")
    items.remove(item)


def _apply(config: dict[str, Any], operation: Operation) -> None:
    match operation:
        case SetName(name=name):
            config["name"] = name
        case SetDescription(description=description):
            config["description"] = description
        case SetInstructions(instructions=instructions):
            config["instructions"] = instructions
        case SetModel(model=model):
            config["model"] = model
        case AddSkill(skill=skill):
            _added(config, "skills", skill)
        case RemoveSkill(skill=skill):
            _removed(config, "skills", skill)
        case AddTool(tool=tool):
            _added(config, "tools", tool)
        case RemoveTool(tool=tool):
            _removed(config, "tools", tool)
        case AttachKnowledge(source=source):
            _added(config, "knowledge_sources", source)
        case DetachKnowledge(source=source):
            _removed(config, "knowledge_sources", source)
        case SetPolicy(field=field, value=value):
            config["policy"][field] = int(value) if value.is_integer() else value
        case SetIntents(intents=intents):
            config["intents"] = list(intents)
        case SetEvalDataset(dataset=dataset):
            config["eval_dataset"] = dataset


def apply_operations(draft: dict[str, Any], operations: list[Operation]) -> dict[str, Any]:
    config: dict[str, Any] = {
        "skills": [],
        "tools": [],
        "knowledge_sources": [],
        "intents": [],
        "policy": {},
        **draft,
    }
    config = {
        key: list(value) if isinstance(value, list) else value for key, value in config.items()
    }
    config["policy"] = dict(config["policy"])
    for operation in operations:
        _apply(config, operation)
    return config
