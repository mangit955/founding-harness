from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import func, select, text

from founding.apps import build_jobs
from founding.apps.sdr import summary
from founding.apps.sdr.leads import Lead, unsummarized_leads
from founding.apps.sdr.summary import SUMMARIZE_TASK, summarize_lead, summary_lock
from founding.core.db import get_sessionmaker
from founding.core.jobs import ProcrastinateQueue, libpq_conninfo
from founding.core.settings import get_settings
from tests.conftest import ChatClientFactory, SeededOrg, start_chat
from tests.fakes import ScriptedModel, answer, user_prompts
from tests.sdr_script import Step, consent, say, scripted

DEMO = "We're a fintech and we'd like a demo"
AGREED = "I've agreed to be contacted."
TYPED_EMAIL = "You can reach me at ana@example.com"
SCRIPT = {
    DEMO: Step(
        calls=[
            (
                "record_requirements",
                {"facts": [{"field": "industry", "value": "Fintech", "quote": "a fintech"}]},
            )
        ],
        reply={
            "message": "May a solutions engineer follow up by email?",
            "grounding": "not_applicable",
            "intent": "demo_request",
            "requests_consent": True,
        },
    ),
    AGREED: Step(calls=[("save_lead", {})]),
}
ASSESSMENT = {
    "summary": "A fintech wants a demo.",
    "next_action": "book_demo",
    "next_action_note": "Offer two demo slots.",
    "commercial_intent": "high",
}


def assessor(on_call: Callable[[], None] = lambda: None) -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        on_call()
        return answer(info, **ASSESSMENT)

    return ScriptedModel(run)


async def save_a_lead(
    chat_client: ChatClientFactory,
    org: SeededOrg,
    email: str = "ana@example.com",
    typed_first: str | None = None,
) -> UUID:
    async with chat_client(scripted(SCRIPT)) as http:
        headers, conversation_id = await start_chat(http, org)
        if typed_first is not None:
            await say(http, headers, conversation_id, typed_first, "m0")
        await say(http, headers, conversation_id, DEMO, "m1")
        await consent(http, headers, conversation_id, "given", email)
        await say(http, headers, conversation_id, AGREED, "m2")
    async with get_sessionmaker()() as session:
        lead_id = await session.scalar(
            select(Lead.id).where(Lead.org_id == org.org_id, Lead.email == email)
        )
    assert lead_id is not None
    return lead_id


async def load_lead(lead_id: UUID) -> Lead:
    async with get_sessionmaker()() as session:
        return await session.get_one(Lead, lead_id)


async def test_the_summary_job_is_idempotent_when_run_twice(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)
    model = assessor()
    first = await summarize_lead(get_sessionmaker(), model.factory(), fluxgate.org_id, lead_id)
    first_state = await load_lead(lead_id)
    second = await summarize_lead(get_sessionmaker(), model.factory(), fluxgate.org_id, lead_id)
    second_state = await load_lead(lead_id)

    assert (first, second, model.calls) == ("summarized", "skipped", 1)
    assert (second_state.summary, second_state.next_action) == (
        "A fintech wants a demo.",
        "book_demo",
    )
    assert (second_state.next_action_note, second_state.commercial_intent) == (
        "Offer two demo slots.",
        "high",
    )
    assert second_state.summarized_revision == second_state.revision == 1
    assert second_state.updated_at == first_state.updated_at


async def test_the_summary_prompt_carries_the_transcript_without_the_email(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate, typed_first=TYPED_EMAIL)
    seen: list[str] = []

    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.extend(user_prompts(messages))
        return answer(info, **ASSESSMENT)

    await summarize_lead(get_sessionmaker(), ScriptedModel(run).factory(), fluxgate.org_id, lead_id)
    [prompt] = seen
    assert DEMO in prompt and '"industry": "Fintech"' in prompt
    assert "reach me at [email]" in prompt
    assert "ana@example.com" not in prompt


async def test_another_orgs_lead_is_not_summarized(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)
    model = assessor()
    outcome = await summarize_lead(get_sessionmaker(), model.factory(), UUID(int=0), lead_id)
    assert (outcome, model.calls, (await load_lead(lead_id)).summary) == ("gone", 0, None)


async def test_a_summary_for_a_revision_that_moved_on_is_not_written(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)
    conninfo = libpq_conninfo(get_settings().database_url.get_secret_value())

    def lead_updated_meanwhile() -> None:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            conn.execute("UPDATE leads SET revision = revision + 1 WHERE id = %s", (lead_id,))

    model = assessor(lead_updated_meanwhile)
    await summarize_lead(get_sessionmaker(), model.factory(), fluxgate.org_id, lead_id)

    lead = await load_lead(lead_id)
    assert (lead.revision, lead.summarized_revision, lead.summary) == (2, None, None)


async def test_a_concurrent_run_that_already_summarized_this_revision_wins(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)
    conninfo = libpq_conninfo(get_settings().database_url.get_secret_value())

    def other_run_finished_meanwhile() -> None:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            conn.execute(
                "UPDATE leads SET summary = 'first', summarized_revision = revision WHERE id = %s",
                (lead_id,),
            )

    model = assessor(other_run_finished_meanwhile)
    outcome = await summarize_lead(get_sessionmaker(), model.factory(), fluxgate.org_id, lead_id)

    assert (outcome, (await load_lead(lead_id)).summary) == ("skipped", "first")


async def test_the_sweep_finds_leads_without_a_current_summary(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)

    async def pending() -> list[tuple[UUID, UUID]]:
        async with get_sessionmaker()() as session:
            return await unsummarized_leads(session, timedelta(0), timedelta(days=1))

    assert (fluxgate.org_id, lead_id) in await pending()
    await summarize_lead(get_sessionmaker(), assessor().factory(), fluxgate.org_id, lead_id)
    assert (fluxgate.org_id, lead_id) not in await pending()


async def test_the_worker_runs_a_deferred_summary_once(
    chat_client: ChatClientFactory, fluxgate: SeededOrg, monkeypatch: pytest.MonkeyPatch
) -> None:
    lead_id = await save_a_lead(chat_client, fluxgate)
    model = assessor()
    monkeypatch.setattr(summary, "build_model", model.factory())
    jobs = build_jobs()
    args = {"org_id": str(fluxgate.org_id), "lead_id": str(lead_id)}

    async with jobs.open_async():
        queue = ProcrastinateQueue(jobs)
        await queue.defer(SUMMARIZE_TASK, queueing_lock=summary_lock(lead_id), **args)
        await queue.defer(SUMMARIZE_TASK, queueing_lock=summary_lock(lead_id), **args)
        async with get_sessionmaker()() as session:
            queued = await session.scalar(
                select(func.count())
                .select_from(text("procrastinate_jobs"))
                .where(text("queueing_lock = :lock")),
                {"lock": summary_lock(lead_id)},
            )
        await jobs.run_worker_async(
            queues=["default"], wait=False, install_signal_handlers=False, listen_notify=False
        )

    assert queued == 1
    assert model.calls == 1
    assert (await load_lead(lead_id)).summary == "A fintech wants a demo."
