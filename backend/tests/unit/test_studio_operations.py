from typing import Any, get_args

import pytest
from pydantic import TypeAdapter

from founding.apps import build_catalog
from founding.apps.studio.operations import Operation, OperationRejected, PolicyField
from founding.apps.studio.studio import StudioCatalog, field_changes, revise
from founding.harness.config import AgentConfig, ExecutionPolicy
from founding.harness.releases import ReleaseRefused
from tests.conftest import sdr_config

STUDIO = StudioCatalog(
    catalog=build_catalog(),
    knowledge_sources={"fluxgate-docs": "Fluxgate docs", "handbook": "Handbook"},
    eval_datasets=["sdr"],
)
OPERATIONS: TypeAdapter[list[Operation]] = TypeAdapter(list[Operation])


def draft() -> dict[str, Any]:
    return sdr_config().model_dump(mode="json")


def apply(*operations: dict[str, Any]) -> AgentConfig:
    return revise(STUDIO, draft(), OPERATIONS.validate_python(list(operations)))


ESCALATION_GONE = ["grounded_answering", "lead_qualification"]
EVERY_OPERATION: list[tuple[list[dict[str, Any]], dict[str, Any]]] = [
    ([{"op": "set_name", "name": "Desk"}], {"name": "Desk"}),
    ([{"op": "set_description", "description": "Helps."}], {"description": "Helps."}),
    ([{"op": "set_instructions", "instructions": "Be brief."}], {"instructions": "Be brief."}),
    ([{"op": "set_model", "model": "openai/gpt-oss-120b"}], {"model": "openai/gpt-oss-120b"}),
    ([{"op": "remove_skill", "skill": "escalation"}], {"skills": ESCALATION_GONE}),
    (
        [
            {"op": "remove_skill", "skill": "escalation"},
            {"op": "remove_tool", "tool": "escalate_to_human"},
        ],
        {
            "skills": ESCALATION_GONE,
            "tools": ["search_knowledge", "record_requirements", "save_lead"],
        },
    ),
    (
        [{"op": "attach_knowledge", "source": "handbook"}],
        {"knowledge_sources": ["fluxgate-docs", "handbook"]},
    ),
    (
        [{"op": "set_policy", "field": "max_tool_calls", "value": 3}],
        {"policy.max_tool_calls": 3},
    ),
    (
        [{"op": "set_intents", "intents": ["question", "other"]}],
        {"intents": ["question", "other"]},
    ),
    ([{"op": "set_eval_dataset", "dataset": None}], {"eval_dataset": None}),
]


def read(config: AgentConfig, field: str) -> Any:
    value: Any = config.model_dump(mode="json")
    for part in field.split("."):
        value = value[part]
    return value


@pytest.mark.parametrize(("operations", "expected"), EVERY_OPERATION)
def test_each_operation_applies_and_the_result_revalidates(
    operations: list[dict[str, Any]], expected: dict[str, Any]
) -> None:
    config = apply(*operations)
    assert {field: read(config, field) for field in expected} == expected
    assert STUDIO.catalog.validate_config(config) == []
    assert [change.field for change in field_changes(sdr_config(), config)] == list(expected)


def test_add_and_detach_operations_round_trip() -> None:
    removed = apply(
        {"op": "remove_skill", "skill": "escalation"},
        {"op": "remove_tool", "tool": "escalate_to_human"},
        {"op": "attach_knowledge", "source": "handbook"},
        {"op": "detach_knowledge", "source": "handbook"},
    )
    restored = revise(
        STUDIO,
        removed.model_dump(mode="json"),
        OPERATIONS.validate_python(
            [
                {"op": "add_tool", "tool": "escalate_to_human"},
                {"op": "add_skill", "skill": "escalation"},
                {"op": "add_skill", "skill": "escalation"},
            ]
        ),
    )
    assert restored == sdr_config()


def test_every_operation_type_is_covered() -> None:
    covered = {op["op"] for ops, _ in EVERY_OPERATION for op in ops} | {
        "add_skill",
        "add_tool",
        "detach_knowledge",
    }
    union = get_args(get_args(Operation)[0])
    assert covered == {get_args(kind.model_fields["op"].annotation)[0] for kind in union}


def test_policy_fields_match_the_execution_policy() -> None:
    assert set(get_args(PolicyField)) == set(ExecutionPolicy.model_fields)


@pytest.mark.parametrize(
    ("operation", "message"),
    [
        ({"op": "add_tool", "tool": "delete_db"}, "unknown tool: delete_db"),
        ({"op": "add_skill", "skill": "magic"}, "unknown skill: magic"),
        ({"op": "set_model", "model": "someone/else"}, "unknown model: someone/else"),
        ({"op": "attach_knowledge", "source": "secrets"}, "unknown knowledge source: secrets"),
        (
            {"op": "remove_tool", "tool": "save_lead"},
            "skill lead_qualification needs tool save_lead, which is not listed",
        ),
        (
            {"op": "set_policy", "field": "max_tool_calls", "value": 500},
            "policy.max_tool_calls: Input should be less than or equal to 20",
        ),
        ({"op": "set_instructions", "instructions": ""}, "instructions: String should have"),
    ],
)
def test_an_operation_that_breaks_the_draft_is_rejected_with_the_reason(
    operation: dict[str, Any], message: str
) -> None:
    with pytest.raises(ReleaseRefused, match=message):
        apply(operation)


@pytest.mark.parametrize(
    ("operation", "message"),
    [
        ({"op": "remove_skill", "skill": "magic"}, "skills: magic is not on the Draft"),
        ({"op": "set_eval_dataset", "dataset": "nope"}, "unknown eval dataset: nope"),
    ],
)
def test_an_impossible_operation_is_rejected(operation: dict[str, Any], message: str) -> None:
    with pytest.raises(OperationRejected, match=message):
        apply(operation)


def test_an_operation_outside_the_union_never_parses() -> None:
    with pytest.raises(ValueError, match="does not match any of the expected tags"):
        OPERATIONS.validate_python([{"op": "run_python", "code": "import os"}])


def test_operations_never_touch_the_draft_they_read() -> None:
    original = draft()
    revise(STUDIO, original, OPERATIONS.validate_python([{"op": "add_tool", "tool": "save_lead"}]))
    revise(
        STUDIO,
        original,
        OPERATIONS.validate_python([{"op": "set_policy", "field": "max_tool_calls", "value": 2}]),
    )
    assert original == draft()
