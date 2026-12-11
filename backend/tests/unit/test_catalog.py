from founding.apps import build_catalog
from founding.harness.builtin import DEFAULT_MODEL
from founding.harness.config import AgentConfig, load_agent_config
from tests.conftest import CONTENT_DIR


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


def test_the_employee_agent_is_the_sdr_runtime_without_sales_tools() -> None:
    catalog = build_catalog()
    employee = load_agent_config(CONTENT_DIR / "agents" / "fluxgate-employee.yaml")
    sdr = load_agent_config(CONTENT_DIR / "agents" / "fluxgate-sdr.yaml")
    assert catalog.validate_config(employee) == []
    assert employee.tools == ["search_knowledge"]
    assert employee.skills == ["grounded_answering"]
    assert employee.knowledge_sources == ["handbook"]
    assert {"save_lead", "record_requirements", "escalate_to_human"} <= set(sdr.tools)
