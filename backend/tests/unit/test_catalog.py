"""Catalog.validate_config: nothing outside the Catalog can be configured."""

from founding.apps import build_catalog
from founding.harness.builtin import DEFAULT_MODEL
from founding.harness.config import AgentConfig


def config(**fields: object) -> AgentConfig:
    base: dict[str, object] = {
        "name": "Test",
        "model": DEFAULT_MODEL,
        "instructions": "Be helpful.",
        "skills": ["grounded_answering"],
        "tools": ["search_knowledge"],
        "knowledge_sources": ["docs"],
    }
    return AgentConfig.model_validate(base | fields)


def test_valid_config_has_no_errors() -> None:
    assert build_catalog().validate_config(config()) == []


def test_unknown_model_tool_and_skill_are_rejected() -> None:
    errors = build_catalog().validate_config(
        config(model="someone/else", tools=["search_knowledge", "delete_db"], skills=["magic"])
    )
    assert errors == [
        "unknown model: someone/else",
        "unknown tool: delete_db",
        "unknown skill: magic",
    ]


def test_a_skill_needs_its_tools() -> None:
    errors = build_catalog().validate_config(config(tools=[], knowledge_sources=[]))
    assert errors == ["skill grounded_answering needs tool search_knowledge, which is not listed"]


def test_search_needs_a_knowledge_source() -> None:
    errors = build_catalog().validate_config(config(knowledge_sources=[]))
    assert errors == ["search_knowledge needs at least one knowledge source"]
