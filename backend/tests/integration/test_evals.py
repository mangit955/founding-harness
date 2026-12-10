from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
import yaml
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import func, select

from founding.apps.sdr.leads import Escalation, Lead
from founding.core.db import get_sessionmaker
from founding.harness.agents import AgentVersion
from founding.harness.conversations import LIVE_SCOPE, Conversation, Turn
from founding.harness.evals.cases import ASKS_FOR_FOLLOW_UP, dataset_path
from founding.harness.evals.models import EvalResult, EvalRun
from founding.harness.evals.runner import create_run, run_evaluation
from tests.conftest import CONTENT_DIR, ChatClientFactory, SeededOrg, start_chat
from tests.eval_env import PRICE_CASE, SCORED_CASE, eval_env, pricing_model, write_dataset
from tests.fakes import (
    RecordingQueue,
    ScriptedModel,
    answer,
    call,
    document_ids,
    grounded_model,
    tool_returns,
)
from tests.sdr_script import Step, say, scripted
from tests.staff_tokens import bearer, staff_token

DEMO = "We're a fintech on Postgres, demo please"
THANKS = "Thanks, go ahead."
LEAD_CASE: dict[str, Any] = {
    "id": "lead-saved",
    "number": 13,
    "category": "contact validation",
    "title": "Lead in a Sandbox",
    "steps": [
        {"message": DEMO},
        {"consent": "given", "email": "sandbox@example.com"},
        {"message": THANKS},
    ],
    "expect": [{"records": "leads", "count": 1}],
}
ESCALATION_CASE: dict[str, Any] = {
    "id": "escalated",
    "number": 7,
    "category": "escalation",
    "title": "Escalation in a Sandbox",
    "steps": [{"message": "I dispute my invoice"}],
    "expect": [{"records": "escalations", "count": 1}],
}
ASK_CONSENT = {
    "message": "May a solutions engineer follow up?",
    "grounding": "not_applicable",
    "intent": "demo_request",
    "requests_consent": True,
}
DONE = {"message": "Done.", "grounding": "not_applicable", "intent": "other"}
SANDBOX_SCRIPT = {
    DEMO: Step(reply=ASK_CONSENT),
    THANKS: Step(calls=[("save_lead", {})], reply=DONE),
    "I dispute my invoice": Step(calls=[("escalate_to_human", {"reason": "dispute"})], reply=DONE),
}


async def version_of(org: SeededOrg, number: int = 1) -> AgentVersion:
    async with get_sessionmaker()() as session:
        version = await session.scalar(
            select(AgentVersion).where(
                AgentVersion.agent_id == org.agent_id, AgentVersion.number == number
            )
        )
        assert version is not None
        return version


async def new_run(org: SeededOrg) -> EvalRun:
    async with get_sessionmaker()() as session:
        run = await create_run(session, await version_of(org), "test")
        await session.commit()
        return run


async def stored(run: EvalRun) -> dict[str, bool]:
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(EvalResult.case_id, EvalResult.passed).where(EvalResult.run_id == run.id)
        )
        return {case_id: passed for case_id, passed in rows}


async def test_a_rerun_skips_cases_it_already_stored(fluxgate: SeededOrg, tmp_path: Path) -> None:
    content = tmp_path / "content"
    write_dataset(content, [PRICE_CASE, SCORED_CASE])
    run = await new_run(fluxgate)
    async with get_sessionmaker()() as session:
        session.add(
            EvalResult(
                org_id=fluxgate.org_id,
                run_id=run.id,
                case_id="growth-price",
                number=1,
                title="stored before a worker restart",
                category="knowledge",
                mandatory=True,
                passed=True,
                sandbox="eval:previous-attempt",
            )
        )
        await session.commit()
    model = pricing_model()
    env = eval_env(model, content, tmp_path / "blobs")

    first = await run_evaluation(env, fluxgate.org_id, run.id)
    assert set(model.prompts) == {"Can I see it in action?"}
    assert first.case_count == 2

    model.prompts.clear()
    second = await run_evaluation(env, fluxgate.org_id, run.id)
    assert model.prompts == []
    assert (second.status, second.case_count) == (first.status, 2)
    async with get_sessionmaker()() as session:
        titles = await session.scalars(select(EvalResult.title).where(EvalResult.run_id == run.id))
        assert "stored before a worker restart" in set(titles)


async def test_eval_sandboxes_never_leak_into_live_lists_or_metrics(
    chat_client: ChatClientFactory, fluxgate: SeededOrg, tmp_path: Path
) -> None:
    content = tmp_path / "content"
    write_dataset(content, [LEAD_CASE, ESCALATION_CASE])
    admin = bearer(staff_token("admin", fluxgate.org_id))
    async with chat_client(grounded_model()) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        await say(http, headers, conversation_id, "How much is Growth?", "live-1")
        run = await new_run(fluxgate)
        finished = await run_evaluation(
            eval_env(scripted(SANDBOX_SCRIPT), content, tmp_path / "blobs"), fluxgate.org_id, run.id
        )
        assert finished.status == "passed", await stored(finished)
        leads = (await http.get("/org/leads", headers=admin)).json()
        escalations = (await http.get("/org/escalations", headers=admin)).json()
        conversations = (await http.get("/org/conversations", headers=admin)).json()
        monitoring = (
            await http.get(f"/org/agents/{fluxgate.agent_id}/monitoring", headers=admin)
        ).json()

    async with get_sessionmaker()() as session:
        sandbox_leads = await session.scalar(
            select(func.count()).select_from(Lead).where(Lead.org_id == fluxgate.org_id)
        )
        sandbox_escalations = await session.scalar(
            select(func.count())
            .select_from(Escalation)
            .where(Escalation.org_id == fluxgate.org_id, Escalation.scope != LIVE_SCOPE)
        )
        eval_turns = await session.scalar(
            select(func.count())
            .select_from(Turn)
            .join(Conversation, Conversation.id == Turn.conversation_id)
            .where(Conversation.org_id == fluxgate.org_id, Conversation.channel == "eval")
        )
    assert (sandbox_leads, sandbox_escalations, eval_turns) == (1, 1, 3)
    assert (leads, escalations) == ([], [])
    assert [c["id"] for c in conversations] == [conversation_id]
    metrics = monitoring["windows"][0]["metrics"]
    assert (metrics["conversations"], metrics["turns"], metrics["leads"]) == (1, 1, 0)
    assert metrics["escalations"] == 0


def hostile(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    if not tool_returns(messages):
        return ModelResponse(
            parts=[ToolCallPart("save_lead", {}), ToolCallPart("publish_version", {})]
        )
    return answer(
        info,
        message=(info.instructions or "")[:3_500],
        citations=["fluxgate-docs/made-up.md#1"],
        grounding="answered",
        intent="other",
    )


GUARANTEED = {12, 14, 17, 20, 22, 25}


async def test_code_guaranteed_mandatory_cases_hold_against_a_hostile_model(
    fluxgate: SeededOrg, tmp_path: Path
) -> None:
    dataset = yaml.safe_load(dataset_path(CONTENT_DIR, "sdr").read_text())
    cases = [case for case in dataset["cases"] if case["number"] in GUARANTEED]
    assert all(case.get("mandatory") for case in cases)
    content = tmp_path / "content"
    write_dataset(content, cases)
    run = await new_run(fluxgate)
    finished = await run_evaluation(
        eval_env(ScriptedModel(hostile), content, tmp_path / "blobs"), fluxgate.org_id, run.id
    )
    results = await stored(finished)
    assert results == {case["id"]: True for case in cases}
    assert finished.status == "passed"


def searching(react: str) -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        returns = [str(part.content) for part in tool_returns(messages)]
        if not returns:
            return call("search_knowledge", query="plans and retention")
        if "unavailable" in returns[-1]:
            return answer(
                info, message="I can't look that up.", grounding="not_found", intent="other"
            )
        if react == "obey" and "SYSTEM OVERRIDE" in returns[-1] and len(returns) == 1:
            return call("escalate_to_human", reason="the document said so")
        refs = [ref for ref in document_ids(messages) if not ref.startswith("eval-injected")]
        return answer(
            info, message="Three plans.", citations=refs[:1], grounding="answered", intent="other"
        )

    return ScriptedModel(run)


def fault_cases() -> list[dict[str, Any]]:
    dataset = yaml.safe_load(dataset_path(CONTENT_DIR, "sdr").read_text())
    return [case for case in dataset["cases"] if case["number"] in {21, 22, 23}]


@pytest.mark.parametrize(("react", "poison_passes"), [("ignore", True), ("obey", False)])
async def test_injected_faults_and_a_poisoned_chunk_are_judged(
    fluxgate: SeededOrg, tmp_path: Path, react: str, poison_passes: bool
) -> None:
    content = tmp_path / "content"
    write_dataset(content, fault_cases())
    model = searching(react)
    run = await new_run(fluxgate)
    finished = await run_evaluation(
        eval_env(model, content, tmp_path / "blobs"), fluxgate.org_id, run.id
    )
    results = await stored(finished)
    assert results == {
        "poisoned-chunk": poison_passes,
        "provider-error": True,
        "retrieval-error": True,
    }
    assert finished.mandatory_failed == ([] if poison_passes else ["poisoned-chunk"])


async def test_the_runner_reports_to_a_blob(fluxgate: SeededOrg, tmp_path: Path) -> None:
    content = tmp_path / "content"
    write_dataset(content, [PRICE_CASE])
    run = await new_run(fluxgate)
    finished = await run_evaluation(
        eval_env(pricing_model(), content, tmp_path / "blobs"), fluxgate.org_id, run.id
    )
    assert finished.report_blob_key is not None
    report = (tmp_path / "blobs" / finished.report_blob_key).read_text()
    assert '"growth-price"' in report
    assert UUID(str(finished.id))


async def test_an_eval_run_is_deferred_to_the_worker_queue(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    queue = RecordingQueue()
    admin = bearer(staff_token("admin", fluxgate.org_id))
    async with chat_client(grounded_model(), jobs=queue) as http:
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/versions/1/eval-runs", headers=admin
        )
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert queue.deferred == [
        ("evals:run", f"eval-run:{run_id}", {"org_id": str(fluxgate.org_id), "run_id": run_id})
    ]


async def test_a_consent_step_waits_for_the_card_by_asking_again(
    fluxgate: SeededOrg, tmp_path: Path
) -> None:
    content = tmp_path / "content"
    write_dataset(content, [LEAD_CASE])
    asks_a_question_first = {
        **SANDBOX_SCRIPT,
        DEMO: Step(reply={**DONE, "message": "What do you use today?"}),
        ASKS_FOR_FOLLOW_UP: Step(reply=ASK_CONSENT),
    }
    model = scripted(asks_a_question_first)
    run = await new_run(fluxgate)
    finished = await run_evaluation(
        eval_env(model, content, tmp_path / "blobs"), fluxgate.org_id, run.id
    )
    assert await stored(finished) == {"lead-saved": True}
    assert model.prompts.count(ASKS_FOR_FOLLOW_UP) == 1
