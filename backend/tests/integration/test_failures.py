import json
from datetime import UTC, datetime, timedelta
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import text

from founding.apps import build_catalog
from founding.core.db import get_sessionmaker
from founding.core.inference import PROVIDER_RETRIES, openrouter_model
from founding.core.jobs import ProcrastinateQueue, build_job_app, retry_stalled_jobs
from founding.harness.catalog import ToolSpec
from founding.harness.evals.jobs import RUN_TASK, defer_run, eval_blueprint
from founding.harness.evals.models import EvalResult, EvalRun
from founding.harness.reply import FALLBACK_MESSAGE
from tests.chat_helpers import load_tool_calls, send
from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, seed_org, start_chat
from tests.eval_env import PRICE_CASE, SCORED_CASE, eval_env, new_run, pricing_model
from tests.eval_env import write_dataset as write_eval_dataset
from tests.fakes import ScriptedModel, answer, call, grounded_model, tool_returns
from tests.integration.test_chat import insert_running_turn, load_turn

REPLY = {"message": "Hello!", "grounding": "not_applicable", "intent": "other"}
RETRY_NOW = {"retry-after-ms": "1"}


def completion() -> dict[str, Any]:
    tool_call = {
        "id": "call-1",
        "type": "function",
        "function": {"name": "final_result", "arguments": json.dumps(REPLY)},
    }
    return {
        "id": "gen-1",
        "object": "chat.completion",
        "created": 0,
        "model": "test/model",
        "provider": "Test",
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {"role": "assistant", "content": None, "tool_calls": [tool_call]},
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


class FlakyProvider:
    def __init__(self, failures: list[int]) -> None:
        self.failures = failures
        self.requests = 0

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        if self.failures:
            return httpx2.Response(self.failures.pop(0), headers=RETRY_NOW, json={"error": {}})
        return httpx2.Response(200, json=completion())

    def factory(self) -> Callable[[str], Model]:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))
        return lambda model_id: openrouter_model(model_id, "test-key", "http://provider", client)


async def test_a_provider_that_answers_429_then_503_is_retried_until_it_answers(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    provider = FlakyProvider([429, 503])
    async with chat_client(provider) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        response = await send(http, headers, conversation_id, "Hi", "m1")

    assert response.json()["status"] == "completed"
    assert response.json()["reply"]["content"] == "Hello!"
    assert provider.requests == 3


async def test_a_provider_that_keeps_failing_is_retried_a_bounded_number_of_times(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    provider = FlakyProvider([503] * 10)
    async with chat_client(provider) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        response = await send(http, headers, conversation_id, "Hi", "m1")

    body = response.json()
    assert (body["status"], body["reply"]["content"]) == ("failed", FALLBACK_MESSAGE)
    assert (await load_turn(body["turn_id"])).error_code == "provider_error"
    assert provider.requests == 1 + PROVIDER_RETRIES


async def test_a_slow_provider_is_cut_off_by_the_turn_timeout(
    chat_client: ChatClientFactory, migrated_db: None, tmp_path: Path
) -> None:
    policy = sdr_config().policy.model_copy(update={"turn_timeout_s": 0.2})
    org = await seed_org(sdr_config(policy=policy), tmp_path)
    slow = ScriptedModel(lambda _messages, info: answer(info, **REPLY), delay=5)
    async with chat_client(slow) as http:
        headers, conversation_id = await start_chat(http, org)
        response = await send(http, headers, conversation_id, "Hi", "m1")

    body = response.json()
    assert (body["status"], body["reply"]["content"]) == ("failed", FALLBACK_MESSAGE)
    turn = await load_turn(body["turn_id"])
    assert turn.error_code == "timeout"
    assert turn.latency_ms is not None and turn.latency_ms < 2_000


async def test_a_tool_that_raises_is_reported_to_the_model_and_the_turn_completes(
    chat_client: ChatClientFactory, migrated_db: None, tmp_path: Path
) -> None:
    def broken_lookup() -> str:
        raise ConnectionError("order service is down")

    catalog = build_catalog()
    catalog.add_tool(
        ToolSpec(
            "lookup_order",
            broken_lookup,
            "Look up an order.",
            side_effect=False,
            allowed_principals=frozenset({"visitor"}),
        )
    )
    org = await seed_org(sdr_config(tools=["search_knowledge", "lookup_order"]), tmp_path)
    told: list[str] = []

    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        returned = tool_returns(messages)
        if not returned:
            return call("lookup_order")
        told.extend(str(part.content) for part in returned)
        return answer(
            info,
            message="I can't check orders right now.",
            grounding="not_applicable",
            intent="support_issue",
        )

    async with chat_client(ScriptedModel(run), catalog) as http:
        headers, conversation_id = await start_chat(http, org)
        response = await send(http, headers, conversation_id, "Where is my order?", "m1")

    assert response.json()["status"] == "completed"
    calls = await load_tool_calls(response.json()["turn_id"])
    assert [(c.tool, c.status, c.detail) for c in calls] == [
        ("lookup_order", "error", "ConnectionError")
    ]
    assert told == ["The tool 'lookup_order' failed. Do not retry it; continue without it."]


async def test_a_worker_that_dies_mid_eval_has_its_job_requeued_and_the_run_resumes(
    fluxgate: SeededOrg, tmp_path: Path
) -> None:
    content = tmp_path / "content"
    write_eval_dataset(content, [PRICE_CASE, SCORED_CASE])
    run = await new_run(fluxgate)
    model = pricing_model()
    jobs = build_job_app(
        {"evals": eval_blueprint(lambda: eval_env(model, content, tmp_path / "blobs"))}
    )

    async with jobs.open_async():
        await defer_run(ProcrastinateQueue(jobs), fluxgate.org_id, run.id)
        dead_worker = await jobs.job_manager.register_worker()
        job = await jobs.job_manager.fetch_job(queues=None, worker_id=dead_worker)
        assert job is not None and job.task_name == RUN_TASK
        await store_first_case_and_die(fluxgate.org_id, run.id, dead_worker)

        assert await retry_stalled_jobs(jobs) == 1
        await jobs.run_worker_async(wait=False, install_signal_handlers=False, listen_notify=False)

    assert set(model.prompts) == {"Can I see it in action?"}
    async with get_sessionmaker()() as session:
        finished = await session.get_one(EvalRun, run.id)
    assert (finished.status, finished.case_count) == ("passed", 2)


async def store_first_case_and_die(org_id: UUID, run_id: UUID, worker_id: int) -> None:
    async with get_sessionmaker()() as session:
        session.add(
            EvalResult(
                org_id=org_id,
                run_id=run_id,
                case_id=PRICE_CASE["id"],
                number=PRICE_CASE["number"],
                title=PRICE_CASE["title"],
                category=PRICE_CASE["category"],
                mandatory=True,
                passed=True,
                sandbox="eval:dead-worker",
            )
        )
        await session.execute(
            text(
                "UPDATE procrastinate_workers SET last_heartbeat = now() - interval '10 minutes' "
                "WHERE id = :worker"
            ),
            {"worker": worker_id},
        )
        await session.commit()


async def test_a_turn_cut_off_by_an_api_restart_seconds_ago_is_rerun_on_resend(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    timeout_s = sdr_config().policy.turn_timeout_s
    model = grounded_model()
    async with chat_client(model) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        just_past_its_deadline = datetime.now(UTC) - timedelta(seconds=timeout_s + 60)
        turn_id = await insert_running_turn(conversation_id, "cut-off", just_past_its_deadline)
        response = await send(http, headers, conversation_id, "How much is Growth?", "cut-off")

    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["turn_id"]) == ("completed", str(turn_id))
    assert model.calls == 2


async def test_a_turn_still_within_its_timeout_is_not_rerun(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    timeout_s = sdr_config().policy.turn_timeout_s
    async with chat_client(grounded_model()) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        within = datetime.now(UTC) - timedelta(seconds=timeout_s - 5)
        await insert_running_turn(conversation_id, "busy", within)
        response = await send(http, headers, conversation_id, "How much is Growth?", "busy")

    assert response.status_code == 409
