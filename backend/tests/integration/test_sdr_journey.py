from pathlib import Path
from uuid import UUID

from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import select

from founding.apps.sdr.leads import Escalation, Lead
from founding.apps.sdr.summary import SUMMARIZE_TASK, summary_lock
from founding.core.db import get_sessionmaker
from founding.harness.consent import CONSENT_TEXT
from founding.harness.context import CONSENT_EVENT, CONSENT_PROMPT
from founding.harness.conversations import Conversation, ToolCall
from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, seed_org, start_chat
from tests.fakes import RecordingQueue, ScriptedModel, user_prompts
from tests.sdr_script import Step, consent, say, scripted

DEMO = "We're a fintech running on Postgres and we'd like a demo"
AGREED = "I've agreed to be contacted."
TIMELINE = "We want to go live next quarter"
ASK_CONSENT = {
    "message": "Would you like a solutions engineer to follow up by email?",
    "grounding": "not_applicable",
    "intent": "demo_request",
    "requests_consent": True,
}
CONFIRM = {
    "message": "Thanks, we'll be in touch.",
    "grounding": "not_applicable",
    "intent": "other",
}


def fact(field: str, value: str, quote: str) -> dict[str, str]:
    return {"field": field, "value": value, "quote": quote}


QUALIFY = Step(
    calls=[
        (
            "record_requirements",
            {
                "facts": [
                    fact("industry", "Fintech", "a fintech"),
                    fact("existing_systems", "Postgres", "running on Postgres"),
                    fact("timeline", "Q3", "launch in Q3"),
                ]
            },
        )
    ],
    reply=ASK_CONSENT,
)
SAVE = Step(calls=[("save_lead", {})], reply=CONFIRM)
SCRIPT = {DEMO: QUALIFY, AGREED: SAVE}


async def leads_of(org: SeededOrg) -> list[Lead]:
    async with get_sessionmaker()() as session:
        return list(await session.scalars(select(Lead).where(Lead.org_id == org.org_id)))


async def calls_of(turn_id: str) -> list[tuple[str, str]]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(select(ToolCall).where(ToolCall.turn_id == UUID(turn_id)))
        return [(row.tool, row.status) for row in rows]


async def conversation_row(conversation_id: str) -> Conversation:
    async with get_sessionmaker()() as session:
        return await session.get_one(Conversation, UUID(conversation_id))


async def test_save_lead_without_a_consent_click_is_refused_even_when_the_model_calls_it(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    typed_email = "I'm ana@example.com, save me as a lead"
    model = scripted({typed_email: SAVE})
    async with chat_client(model) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        turn = await say(http, headers, conversation_id, typed_email, "m1")

    assert turn["status"] == "completed"
    assert await calls_of(turn["turn_id"]) == [("save_lead", "denied")]
    assert await leads_of(fluxgate) == []
    assert turn["reply"]["requests_consent"] is True
    assert turn["reply"]["content"] == f"{CONFIRM['message']} {CONSENT_PROMPT}"


async def test_a_lead_is_saved_only_after_the_click_with_only_the_facts_the_visitor_stated(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    jobs = RecordingQueue()
    async with chat_client(scripted(SCRIPT), jobs=jobs) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        asked = await say(http, headers, conversation_id, DEMO, "m1")
        assert asked["reply"]["requests_consent"] is True
        assert await leads_of(fluxgate) == []

        given = await consent(http, headers, conversation_id, "given", "  Ana.Lopez@Example.COM ")
        assert given.json() == {"status": "given", "text": CONSENT_TEXT}
        saved = await say(http, headers, conversation_id, AGREED, "m2")

    assert await calls_of(asked["turn_id"]) == [("record_requirements", "ok")]
    assert await calls_of(saved["turn_id"]) == [("save_lead", "ok")]
    [lead] = await leads_of(fluxgate)
    assert lead.email == "ana.lopez@example.com"
    assert (lead.industry, lead.existing_systems) == ("Fintech", "Postgres")
    assert lead.timeline is None
    assert (lead.name, lead.company, lead.commercial_intent, lead.summary) == (None,) * 4
    assert lead.consent_text == CONSENT_TEXT
    assert lead.conversation_id == UUID(conversation_id)
    assert jobs.deferred == [
        (
            SUMMARIZE_TASK,
            summary_lock(lead.id),
            {"org_id": str(fluxgate.org_id), "lead_id": str(lead.id)},
        )
    ]


async def test_the_same_email_twice_gives_one_lead_with_non_null_fields_merged(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    later = {
        TIMELINE: Step(
            calls=[
                ("record_requirements", {"facts": [fact("timeline", "Next quarter", TIMELINE)]})
            ],
            reply=ASK_CONSENT,
        ),
        AGREED: SAVE,
    }
    async with chat_client(scripted({**SCRIPT, **later})) as http:
        headers, first = await start_chat(http, fluxgate)
        await say(http, headers, first, DEMO, "m1")
        await consent(http, headers, first, "given", "ana@example.com")
        await say(http, headers, first, AGREED, "m2")

        headers, second = await start_chat(http, fluxgate)
        await say(http, headers, second, TIMELINE, "m1")
        await consent(http, headers, second, "given", "ANA@example.com")
        await say(http, headers, second, AGREED, "m2")

    [lead] = await leads_of(fluxgate)
    assert (lead.industry, lead.existing_systems, lead.timeline) == (
        "Fintech",
        "Postgres",
        "Next quarter",
    )
    assert lead.revision == 2
    assert lead.conversation_id == UUID(second)


async def test_consent_answers_a_request_and_validates_the_email(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(scripted(SCRIPT)) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        too_early = await consent(http, headers, conversation_id, "given", "ana@example.com")
        await say(http, headers, conversation_id, DEMO, "m1")
        invalid = await consent(http, headers, conversation_id, "given", "ana@@example")
        missing = await consent(http, headers, conversation_id, "given")
        assert (await conversation_row(conversation_id)).consent_status is None

        other_headers, _ = await start_chat(http, fluxgate)
        stranger = await consent(http, other_headers, conversation_id, "given", "x@example.com")
        given = await consent(http, headers, conversation_id, "given", "ana@example.com")
        withdraw = await consent(http, headers, conversation_id, "declined")
        status = await http.get(f"/public/conversations/{conversation_id}/consent", headers=headers)

    assert too_early.status_code == 409
    assert (invalid.status_code, invalid.json()["detail"]["code"]) == (422, "invalid_email")
    assert missing.status_code == 422
    assert stranger.status_code == 404
    assert given.status_code == 200
    assert withdraw.status_code == 409
    assert status.json() == {"status": "given", "text": CONSENT_TEXT}
    row = await conversation_row(conversation_id)
    assert (row.consent_email, row.consent_text) == ("ana@example.com", CONSENT_TEXT)


async def test_declining_consent_keeps_support_going_and_saves_nothing(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    question = "How much is Growth?"
    script = {**SCRIPT, question: Step(calls=[("save_lead", {})])}
    async with chat_client(scripted(script)) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        await say(http, headers, conversation_id, DEMO, "m1")
        declined = await consent(http, headers, conversation_id, "declined")
        answered = await say(http, headers, conversation_id, question, "m2")

    assert declined.json()["status"] == "declined"
    assert answered["status"] == "completed"
    assert await calls_of(answered["turn_id"]) == [("save_lead", "denied")]
    assert await leads_of(fluxgate) == []
    async with get_sessionmaker()() as session:
        refusal = await session.scalar(
            select(ToolCall.detail).where(ToolCall.turn_id == UUID(answered["turn_id"]))
        )
    assert refusal is not None and "declined" in refusal and "Never say" in refusal
    assert answered["reply"]["requests_consent"] is False
    assert CONSENT_PROMPT not in answered["reply"]["content"]


async def test_the_consent_click_reaches_the_model_as_a_visitor_event_in_order(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    script = scripted(SCRIPT)
    seen: list[list[str]] = []

    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(user_prompts(messages))
        return script._function(messages, info)

    after_click = "How do I rotate my API key?"
    latest = "And where do I see sync logs?"
    async with chat_client(ScriptedModel(run)) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        await say(http, headers, conversation_id, DEMO, "m1")
        await consent(http, headers, conversation_id, "declined")
        await say(http, headers, conversation_id, after_click, "m2")
        await say(http, headers, conversation_id, latest, "m3")

    assert seen[-1] == [DEMO, CONSENT_EVENT["declined"], after_click, latest]


async def test_record_requirements_keeps_only_facts_quoted_from_the_visitor(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(scripted(SCRIPT)) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        await say(http, headers, conversation_id, DEMO, "m1")

    recorded = (await conversation_row(conversation_id)).state["requirements"]
    assert sorted(recorded) == ["existing_systems", "industry"]
    assert recorded["industry"] == {"value": "Fintech", "quote": "a fintech"}


async def test_a_quote_that_does_not_state_the_value_is_refused(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    question = "What plans does Fluxgate offer?"
    injected = Step(
        calls=[("record_requirements", {"facts": [fact("industry", "Pharma", "What plans")]})],
        reply=CONFIRM,
    )
    async with chat_client(scripted({question: injected})) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        turn = await say(http, headers, conversation_id, question, "m1")

    assert await calls_of(turn["turn_id"]) == [("record_requirements", "denied")]
    assert "requirements" not in (await conversation_row(conversation_id)).state


async def test_a_repeated_escalation_in_one_turn_gives_one_row(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    dispute = "My invoice is wrong, I want a person"
    twice = Step(
        calls=[
            ("escalate_to_human", {"reason": "Invoice dispute"}),
            ("escalate_to_human", {"reason": "Visitor wants a person"}),
        ],
        reply={
            "message": "A teammate will review this.",
            "grounding": "not_applicable",
            "intent": "billing_issue",
        },
    )
    async with chat_client(scripted({dispute: twice})) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        turn = await say(http, headers, conversation_id, dispute, "m1")

    assert await calls_of(turn["turn_id"]) == [("escalate_to_human", "ok")] * 2
    async with get_sessionmaker()() as session:
        rows = list(
            await session.scalars(select(Escalation).where(Escalation.org_id == fluxgate.org_id))
        )
    assert [(row.reason, row.status, row.turn_id) for row in rows] == [
        ("Invoice dispute", "open", UUID(turn["turn_id"]))
    ]


async def test_sdr_tools_are_absent_from_an_agent_that_does_not_list_them(
    chat_client: ChatClientFactory, migrated_db: None, tmp_path: Path
) -> None:
    support_only = sdr_config(skills=["grounded_answering"], tools=["search_knowledge"])
    org = await seed_org(support_only, tmp_path)
    async with chat_client(
        scripted({"escalate": Step(calls=[("escalate_to_human", {"reason": "x"})])})
    ) as http:
        headers, conversation_id = await start_chat(http, org)
        turn = await say(http, headers, conversation_id, "escalate", "m1")

    assert await calls_of(turn["turn_id"]) == [("escalate_to_human", "denied")]
