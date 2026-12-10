from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from founding.apps.sdr.leads import Lead
from founding.core.db import get_sessionmaker
from founding.harness.agents import Agent
from founding.harness.conversations import Channel, Conversation, Turn
from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, seed_org, start_chat
from tests.fakes import ScriptedModel, answer, grounded_model, tool_returns
from tests.sdr_script import Step, scripted
from tests.staff_tokens import bearer, staff_token

EXAMPLE = (
    "Create a support agent that answers product questions and qualifies visitors who "
    "request a demo."
)
CREATE: list[dict[str, Any]] = [
    {"op": "set_name", "name": "Support Desk"},
    {"op": "set_description", "description": "Answers product questions and qualifies demos."},
    {"op": "set_instructions", "instructions": "You answer product questions from the docs."},
    {"op": "add_tool", "tool": "search_knowledge"},
    {"op": "add_tool", "tool": "record_requirements"},
    {"op": "add_tool", "tool": "save_lead"},
    {"op": "add_skill", "skill": "grounded_answering"},
    {"op": "add_skill", "skill": "lead_qualification"},
    {"op": "attach_knowledge", "source": "fluxgate-docs"},
    {"op": "set_intents", "intents": ["product_question", "demo_request", "other"]},
    {"op": "set_eval_dataset", "dataset": "sdr"},
]


class BuilderModel(ScriptedModel):
    feedback: list[str]
    instructions_seen: list[str]


def builder(*proposals: list[dict[str, Any]]) -> BuilderModel:
    feedback: list[str] = []
    instructions_seen: list[str] = []

    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        instructions_seen.append(str(getattr(messages[-1], "instructions", "")))
        tried = sum(isinstance(message, ModelResponse) for message in messages)
        feedback.extend(str(part.content) for part in tool_returns(messages)[len(feedback) :])
        return answer(
            info,
            reply="Here is my proposal.",
            operations=proposals[min(tried, len(proposals) - 1)],
        )

    model = BuilderModel(run)
    model.feedback = feedback
    model.instructions_seen = instructions_seen
    return model


def admin(org: SeededOrg) -> dict[str, str]:
    return bearer(staff_token("admin", org.org_id, sub="admin-1"))


async def draft_of(http: AsyncClient, org: SeededOrg, agent_id: UUID | str) -> dict[str, Any]:
    response = await http.get(f"/org/agents/{agent_id}", headers=admin(org))
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_the_example_sentence_creates_a_valid_draft_agent_only_on_apply(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder(CREATE)
    async with chat_client(model) as http:
        proposal = await http.post(
            "/org/builder", json={"message": EXAMPLE}, headers=admin(fluxgate)
        )
        assert proposal.status_code == 200, proposal.text
        before = await http.get("/org/agents", headers=admin(fluxgate))
        created = await http.post(
            "/org/agents",
            json={"operations": proposal.json()["operations"]},
            headers=admin(fluxgate),
        )
        assert created.status_code == 201, created.text
        agent = await draft_of(http, fluxgate, created.json()["id"])

    body = proposal.json()
    assert body["base_revision"] is None
    assert (body["model_calls"], model.calls) == (1, 1)
    assert EXAMPLE in model.prompts
    assert {c["field"] for c in body["changes"]} == {
        "name",
        "description",
        "instructions",
        "skills",
        "tools",
        "knowledge_sources",
        "intents",
        "eval_dataset",
    }
    assert len(before.json()) == 1
    assert created.json()["slug"] == "support-desk"
    assert agent["live_version"] is None
    assert agent["draft_config"] == body["config"]
    assert agent["draft_config"]["skills"] == ["grounded_answering", "lead_qualification"]


async def test_the_builder_retries_an_unknown_catalog_id_and_never_trusts_the_model(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder([{"op": "add_tool", "tool": "run_shell"}], [{"op": "set_name", "name": "Desk"}])
    async with chat_client(model) as http:
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/builder",
            json={"message": "Let it run shell commands"},
            headers=admin(fluxgate),
        )
    assert response.status_code == 200, response.text
    assert model.calls == 2
    assert response.json()["changes"] == [
        {"field": "name", "before": "Fluxgate Assistant", "after": "Desk"}
    ]


async def test_a_builder_that_keeps_proposing_unknown_ids_gets_a_clear_error(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder([{"op": "add_tool", "tool": "run_shell"}])
    async with chat_client(model) as http:
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/builder",
            json={"message": "Let it run shell commands"},
            headers=admin(fluxgate),
        )
        agent = await draft_of(http, fluxgate, fluxgate.agent_id)
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "invalid_output"
    assert model.calls == 3
    assert "unknown tool: run_shell" in model.feedback[-1]
    assert agent["draft_revision"] == 1


async def test_proposing_saves_nothing_and_apply_saves_with_the_revision(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    operations = [{"op": "set_policy", "field": "max_tool_calls", "value": 4}]
    async with chat_client(builder(operations)) as http:
        base = f"/org/agents/{fluxgate.agent_id}"
        proposal = await http.post(
            f"{base}/builder", json={"message": "fewer tools"}, headers=admin(fluxgate)
        )
        untouched = await draft_of(http, fluxgate, fluxgate.agent_id)
        applied = await http.post(
            f"{base}/draft/operations",
            json={"draft_revision": proposal.json()["base_revision"], "operations": operations},
            headers=admin(fluxgate),
        )
        stale = await http.post(
            f"{base}/draft/operations",
            json={"draft_revision": proposal.json()["base_revision"], "operations": operations},
            headers=admin(fluxgate),
        )
    assert proposal.json()["changes"] == [
        {"field": "policy.max_tool_calls", "before": 6, "after": 4}
    ]
    assert untouched["draft_revision"] == 1
    assert applied.status_code == 200, applied.text
    assert applied.json()["draft_revision"] == 2
    assert applied.json()["draft_config"]["policy"]["max_tool_calls"] == 4
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "DraftConflict"


@pytest.mark.parametrize(
    ("operation", "code", "message"),
    [
        ({"op": "add_tool", "tool": "run_shell"}, "invalid_config", "unknown tool: run_shell"),
        (
            {"op": "attach_knowledge", "source": "payroll"},
            "invalid_config",
            "unknown knowledge source: payroll",
        ),
        (
            {"op": "remove_skill", "skill": "magic"},
            "invalid_operation",
            "magic is not on the Draft",
        ),
    ],
)
async def test_applying_an_invalid_operation_is_refused_with_the_reason(
    chat_client: ChatClientFactory,
    fluxgate: SeededOrg,
    operation: dict[str, Any],
    code: str,
    message: str,
) -> None:
    async with chat_client(grounded_model()) as http:
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/draft/operations",
            json={"draft_revision": 1, "operations": [operation]},
            headers=admin(fluxgate),
        )
        agent = await draft_of(http, fluxgate, fluxgate.agent_id)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == code
    assert message in response.json()["detail"]["message"]
    assert agent["draft_revision"] == 1


async def test_an_operation_that_is_not_in_the_union_is_a_422(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(grounded_model()) as http:
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/draft/operations",
            json={"draft_revision": 1, "operations": [{"op": "run_python", "code": "1"}]},
            headers=admin(fluxgate),
        )
    assert response.status_code == 422


def studio_writes(org: SeededOrg, conversation_id: str) -> list[tuple[str, object]]:
    agent = f"/org/agents/{org.agent_id}"
    ops = [{"op": "set_name", "name": "X"}]
    message = {"client_message_id": "m1", "text": "hi"}
    return [
        ("/org/builder", {"message": EXAMPLE}),
        ("/org/agents", {"operations": ops}),
        (f"{agent}/builder", {"message": "x"}),
        (f"{agent}/draft/operations", {"draft_revision": 1, "operations": ops}),
        (f"{agent}/playground", None),
        (f"{agent}/playground/{conversation_id}/messages", message),
        (f"{agent}/playground/{conversation_id}/consent", {"decision": "declined"}),
    ]


async def start_playground(http: AsyncClient, org: SeededOrg, headers: dict[str, str]) -> str:
    response = await http.post(f"/org/agents/{org.agent_id}/playground", headers=headers)
    assert response.status_code == 201, response.text
    conversation_id: str = response.json()["id"]
    return conversation_id


async def test_analysts_are_refused_every_studio_route(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder(CREATE)
    async with chat_client(model) as http:
        conversation_id = await start_playground(http, fluxgate, admin(fluxgate))
        analyst = bearer(staff_token("analyst", fluxgate.org_id))
        statuses = [
            (await http.post(path, json=body, headers=analyst)).status_code
            for path, body in studio_writes(fluxgate, conversation_id)
        ]
        agent = await draft_of(http, fluxgate, fluxgate.agent_id)
    assert statuses == [403] * 7
    assert model.calls == 0
    assert agent["draft_revision"] == 1


async def test_another_orgs_agent_and_playground_answer_404(
    chat_client: ChatClientFactory, fluxgate: SeededOrg, tmp_path: Path
) -> None:
    other = await seed_org(sdr_config(), tmp_path)
    model = builder(CREATE)
    async with chat_client(model) as http:
        conversation_id = await start_playground(http, fluxgate, admin(fluxgate))
        intruder = admin(other)
        statuses = [
            (await http.post(path, json=body, headers=intruder)).status_code
            for path, body in studio_writes(fluxgate, conversation_id)[2:]
        ]
        other_agent = f"/org/agents/{other.agent_id}/playground/{conversation_id}/messages"
        crossed = await http.post(
            other_agent, json={"client_message_id": "m1", "text": "hi"}, headers=intruder
        )
        agent = await draft_of(http, fluxgate, fluxgate.agent_id)
    assert statuses == [404] * 5
    assert crossed.status_code == 404
    assert model.calls == 0
    assert agent["draft_revision"] == 1


async def test_a_second_admin_cannot_post_into_someone_elses_playground(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(grounded_model()) as http:
        conversation_id = await start_playground(http, fluxgate, admin(fluxgate))
        other_admin = bearer(staff_token("admin", fluxgate.org_id, sub="admin-2"))
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/playground/{conversation_id}/messages",
            json={"client_message_id": "m1", "text": "hi"},
            headers=other_admin,
        )
    assert response.status_code == 404


async def test_a_live_conversation_is_not_a_playground(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(grounded_model()) as http:
        _headers, live_id = await start_chat(http, fluxgate)
        response = await http.post(
            f"/org/agents/{fluxgate.agent_id}/playground/{live_id}/messages",
            json={"client_message_id": "m1", "text": "hi"},
            headers=admin(fluxgate),
        )
    assert response.status_code == 404


DEMO = "I'd like a demo"
AGREED = "Agreed"
SAVE_SCRIPT = {
    DEMO: Step(
        reply={
            "message": "Can someone follow up by email?",
            "grounding": "not_applicable",
            "intent": "demo_request",
            "requests_consent": True,
        }
    ),
    AGREED: Step(
        calls=[("save_lead", {})],
        reply={"message": "Saved.", "grounding": "not_applicable", "intent": "other"},
    ),
}


async def test_the_playground_runs_the_draft_and_stays_out_of_live_data(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    edited = sdr_config(instructions="DRAFT-ONLY instructions.").model_dump(mode="json")
    model = scripted(SAVE_SCRIPT)
    async with chat_client(model) as http:
        base = f"/org/agents/{fluxgate.agent_id}"
        saved = await http.put(
            f"{base}/draft", json={"draft_revision": 1, "config": edited}, headers=admin(fluxgate)
        )
        assert saved.status_code == 200, saved.text
        conversation_id = await start_playground(http, fluxgate, admin(fluxgate))
        path = f"{base}/playground/{conversation_id}"
        asked = await http.post(
            f"{path}/messages",
            json={"client_message_id": "m1", "text": DEMO},
            headers=admin(fluxgate),
        )
        consent = await http.post(
            f"{path}/consent",
            json={"decision": "given", "email": "tester@example.com"},
            headers=admin(fluxgate),
        )
        lead_turn = await http.post(
            f"{path}/messages",
            json={"client_message_id": "m2", "text": AGREED},
            headers=admin(fluxgate),
        )
        leads = await http.get("/org/leads", headers=admin(fluxgate))
        conversations = await http.get("/org/conversations", headers=admin(fluxgate))
        monitoring = await http.get(f"{base}/monitoring", headers=admin(fluxgate))

    assert asked.status_code == 200, asked.text
    assert asked.json()["reply"]["requests_consent"] is True
    assert consent.status_code == 200, consent.text
    assert lead_turn.json()["status"] == "completed"

    async with get_sessionmaker()() as session:
        conversation = await session.get_one(Conversation, UUID(conversation_id))
        turns = list(
            await session.scalars(select(Turn).where(Turn.conversation_id == conversation.id))
        )
        [lead] = await session.scalars(select(Lead).where(Lead.org_id == fluxgate.org_id))
    assert (conversation.channel, conversation.version_id) == ("playground", None)
    assert conversation.scope.startswith("playground:")
    assert [turn.version_id for turn in turns] == [None, None]
    assert lead.scope == conversation.scope
    assert leads.json() == []
    assert conversations.json() == []
    [window] = monitoring.json()["windows"]
    assert (window["metrics"]["turns"], window["metrics"]["leads"]) == (0, 0)


def instructions_recorder(seen: list[str]) -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(str(getattr(messages[-1], "instructions", "")))
        return answer(info, message="Hi.", grounding="not_applicable", intent="other")

    return ScriptedModel(run)


async def test_the_playground_answers_with_the_draft_while_live_traffic_keeps_the_version(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    edited = sdr_config(instructions="DRAFT-ONLY instructions.").model_dump(mode="json")
    seen: list[str] = []
    async with chat_client(instructions_recorder(seen)) as http:
        base = f"/org/agents/{fluxgate.agent_id}"
        await http.put(
            f"{base}/draft", json={"draft_revision": 1, "config": edited}, headers=admin(fluxgate)
        )
        conversation_id = await start_playground(http, fluxgate, admin(fluxgate))
        played = await http.post(
            f"{base}/playground/{conversation_id}/messages",
            json={"client_message_id": "m1", "text": "hi"},
            headers=admin(fluxgate),
        )
        headers, live_id = await start_chat(http, fluxgate)
        live = await http.post(
            f"/public/conversations/{live_id}/messages",
            json={"client_message_id": "m1", "text": "hi"},
            headers=headers,
        )
    assert (played.status_code, live.status_code) == (200, 200)
    assert "DRAFT-ONLY instructions." in seen[0]
    assert "DRAFT-ONLY instructions." not in seen[1]


async def test_a_new_agent_without_its_own_instructions_and_intents_is_refused(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    async with chat_client(grounded_model()) as http:
        response = await http.post(
            "/org/agents",
            json={"operations": [{"op": "set_name", "name": "Half Done"}]},
            headers=admin(fluxgate),
        )
        agents = await http.get("/org/agents", headers=admin(fluxgate))
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "invalid_operation",
        "message": "a new Agent needs its own instructions, intents",
    }
    assert len(agents.json()) == 1


async def test_the_builder_is_sent_back_when_a_new_agent_is_incomplete(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder([{"op": "set_name", "name": "Half Done"}], CREATE)
    async with chat_client(model) as http:
        response = await http.post(
            "/org/builder", json={"message": EXAMPLE}, headers=admin(fluxgate)
        )
    assert response.status_code == 200, response.text
    assert response.json()["model_calls"] == 2
    assert "a new Agent needs its own instructions, intents" in model.feedback[0]


async def test_the_json_editor_refuses_an_unknown_eval_dataset(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    config = sdr_config().model_dump(mode="json") | {"eval_dataset": "nope"}
    async with chat_client(grounded_model()) as http:
        response = await http.put(
            f"/org/agents/{fluxgate.agent_id}/draft",
            json={"draft_revision": 1, "config": config},
            headers=admin(fluxgate),
        )
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "invalid_config",
        "message": "unknown eval dataset: nope",
    }


async def test_a_question_about_a_new_agent_gets_an_answer_without_operations(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    model = builder([])
    async with chat_client(model) as http:
        response = await http.post(
            "/org/builder", json={"message": "Which tools can I use?"}, headers=admin(fluxgate)
        )
    assert response.status_code == 200, response.text
    assert (response.json()["operations"], response.json()["changes"]) == ([], [])
    assert model.calls == 1


async def test_refining_a_new_agent_keeps_the_earlier_proposal(
    chat_client: ChatClientFactory, fluxgate: SeededOrg
) -> None:
    friendlier = [{"op": "set_description", "description": "Friendly."}]
    model = builder(friendlier)
    async with chat_client(model) as http:
        response = await http.post(
            "/org/builder",
            json={"message": "Make it friendlier", "base_operations": CREATE},
            headers=admin(fluxgate),
        )
        created = await http.post(
            "/org/agents",
            json={"operations": response.json()["operations"]},
            headers=admin(fluxgate),
        )
        agent = await draft_of(http, fluxgate, created.json()["id"])
    assert response.status_code == 200, response.text
    assert response.json()["operations"] == [*CREATE, *friendlier]
    assert "Support Desk" in str(model.instructions_seen)
    assert agent["draft_config"]["name"] == "Support Desk"
    assert agent["draft_config"]["description"] == "Friendly."


@pytest.mark.parametrize(("channel", "with_version"), [("playground", True), ("live", False)])
async def test_the_database_ties_the_playground_to_the_draft(
    fluxgate: SeededOrg, channel: Channel, with_version: bool
) -> None:
    async with get_sessionmaker()() as session:
        agent = await session.get_one(Agent, fluxgate.agent_id)
        session.add(
            Conversation(
                org_id=fluxgate.org_id,
                agent_id=agent.id,
                version_id=agent.live_version_id if with_version else None,
                channel=channel,
                visitor_id="v",
            )
        )
        with pytest.raises(IntegrityError, match="playground_runs_the_draft"):
            await session.flush()
