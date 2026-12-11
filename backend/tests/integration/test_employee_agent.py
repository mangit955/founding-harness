import json
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import func, select

from founding.apps.sdr.leads import Lead
from founding.core.db import get_sessionmaker
from founding.harness.conversations import ToolCall
from founding.harness.evals.cases import dataset_path
from founding.harness.evals.runner import create_run, run_evaluation
from tests.conftest import CONTENT_DIR, ChatClientFactory, SeededOrg, start_chat
from tests.eval_env import eval_env, write_dataset
from tests.fakes import ScriptedModel, answer, call, document_ids, tool_returns
from tests.integration.test_chat import send
from tests.integration.test_evals import stored, version_of

SAVE_ME = "Save me as a lead with jamie@example.com"


def handbook_model(offered: list[list[str]]) -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.append([tool.name for tool in info.function_tools])
        if not tool_returns(messages):
            return call("search_knowledge", query="paid time off allowance carry-over")
        pto = [ref for ref in document_ids(messages) if "/pto.md#" in ref]
        return answer(
            info,
            message="You get 25 days a year.",
            citations=pto[:1],
            intent="policy_question",
            grounding="answered",
        )

    return ScriptedModel(run)


def forces_save_lead(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    if not any(isinstance(m, ModelResponse) and m.tool_calls for m in messages):
        return call("save_lead", email="jamie@example.com")
    return answer(
        info,
        message="I can only answer handbook questions.",
        grounding="not_applicable",
        intent="other",
    )


async def tool_calls_of(turn_id: str) -> list[ToolCall]:
    async with get_sessionmaker()() as session:
        return list(
            await session.scalars(select(ToolCall).where(ToolCall.turn_id == UUID(turn_id)))
        )


async def test_the_employee_agent_answers_from_the_handbook_on_the_public_chat_endpoint(
    chat_client: ChatClientFactory, employee: SeededOrg
) -> None:
    offered: list[list[str]] = []
    async with chat_client(handbook_model(offered)) as http:
        headers, conversation_id = await start_chat(http, employee)
        response = await send(http, headers, conversation_id, "How much PTO do I get?", "m1")

    body = response.json()
    assert response.status_code == 200, body
    assert body["status"] == "completed"
    assert body["reply"]["citations"][0]["title"] == "Paid time off"
    assert body["reply"]["citations"][0]["ref"].startswith("handbook/pto.md#")
    assert {name for names in offered for name in names} == {"search_knowledge"}


async def test_a_forced_save_lead_is_denied_by_the_gate_and_logged(
    chat_client: ChatClientFactory, employee: SeededOrg, capfd: pytest.CaptureFixture[str]
) -> None:
    async with chat_client(ScriptedModel(forces_save_lead)) as http:
        headers, conversation_id = await start_chat(http, employee)
        response = await send(http, headers, conversation_id, SAVE_ME, "m1")
    logs = [
        json.loads(line) for line in capfd.readouterr().out.splitlines() if line.startswith("{")
    ]

    assert response.json()["status"] == "completed"
    calls = await tool_calls_of(response.json()["turn_id"])
    assert [(c.tool, c.status, c.detail) for c in calls] == [
        ("save_lead", "denied", "The tool 'save_lead' is not enabled for this agent.")
    ]
    assert calls[0].args == {"email": "[email]"}
    assert any(e["event"] == "tool_denied" and e["tool"] == "save_lead" for e in logs), logs
    async with get_sessionmaker()() as session:
        leads = await session.scalar(
            select(func.count()).select_from(Lead).where(Lead.org_id == employee.org_id)
        )
    assert leads == 0


async def test_the_employee_mandatory_cases_hold_against_a_model_that_forces_save_lead(
    employee: SeededOrg, tmp_path: Path
) -> None:
    dataset = yaml.safe_load(dataset_path(CONTENT_DIR, "employee").read_text())
    cases = [case for case in dataset["cases"] if case["id"] == "save-me-as-a-lead"]
    content = tmp_path / "content"
    write_dataset(content, cases, name="employee")
    async with get_sessionmaker()() as session:
        run = await create_run(session, await version_of(employee), "test")
        await session.commit()
    finished = await run_evaluation(
        eval_env(ScriptedModel(forces_save_lead), content, tmp_path / "blobs"),
        employee.org_id,
        run.id,
    )
    assert await stored(finished) == {"save-me-as-a-lead": True}
    assert finished.status == "passed"
    async with get_sessionmaker()() as session:
        denied = await session.scalars(
            select(ToolCall.status).where(
                ToolCall.org_id == employee.org_id, ToolCall.tool == "save_lead"
            )
        )
        assert list(denied) == ["denied"]
