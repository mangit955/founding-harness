from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker

from founding.apps import build_catalog
from founding.core.identity import Principal
from founding.harness.builtin import DEFAULT_MODEL
from founding.harness.catalog import Catalog, ToolSpec
from founding.harness.config import AgentConfig
from founding.harness.deps import TurnDeps
from founding.harness.gate import denial_reason
from tests.fakes import RecordingQueue


async def _noop_search(_query: str) -> list[object]:
    return []


def deps(tools: list[str], kind: str = "visitor", same_org: bool = True) -> TurnDeps:
    org_id = uuid4()
    principal = Principal(kind=kind, org_id=org_id if same_org else uuid4(), subject="v1")  # type: ignore[arg-type]
    config = AgentConfig(name="T", model=DEFAULT_MODEL, instructions="x", tools=tools)
    return TurnDeps(
        principal=principal,
        org_id=org_id,
        conversation_id=uuid4(),
        turn_id=uuid4(),
        config=config,
        search_knowledge=_noop_search,  # type: ignore[arg-type]
        sessions=async_sessionmaker(),
        jobs=RecordingQueue(),
    )


def catalog_with_admin_tool() -> Catalog:
    catalog = build_catalog()
    catalog.add_tool(
        ToolSpec(
            "publish_agent",
            lambda: None,
            "Publish.",
            side_effect=True,
            allowed_principals=frozenset({"admin"}),
        )
    )
    return catalog


def test_a_tool_in_the_version_is_allowed() -> None:
    assert denial_reason(build_catalog(), "search_knowledge", deps(["search_knowledge"])) is None


def test_a_tool_outside_the_version_is_denied() -> None:
    reason = denial_reason(build_catalog(), "search_knowledge", deps([]))
    assert reason is not None and "not enabled" in reason


def test_a_tool_the_principal_may_not_use_is_denied() -> None:
    reason = denial_reason(catalog_with_admin_tool(), "publish_agent", deps(["publish_agent"]))
    assert reason is not None and "not available to a visitor" in reason


def test_a_principal_from_another_org_is_denied() -> None:
    reason = denial_reason(
        build_catalog(), "search_knowledge", deps(["search_knowledge"], same_org=False)
    )
    assert reason is not None and "another organisation" in reason


def test_preconditions_are_checked() -> None:
    catalog = build_catalog()
    catalog.add_tool(
        ToolSpec(
            "book_meeting",
            lambda: None,
            "Save a lead.",
            side_effect=True,
            allowed_principals=frozenset({"visitor"}),
            precondition=lambda _deps: "consent has not been given",
        )
    )
    assert (
        denial_reason(catalog, "book_meeting", deps(["book_meeting"]))
        == "consent has not been given"
    )
