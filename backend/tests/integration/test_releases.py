from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from founding.core.db import get_sessionmaker
from founding.harness.agents import Agent, Release, seed_agent
from founding.harness.conversations import Conversation
from founding.harness.evals.cases import UnknownDataset
from founding.harness.evals.models import EvalRun
from founding.harness.evals.runner import run_evaluation
from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, start_chat
from tests.eval_env import (
    BREAKS_PRICING,
    PRICE_CASE,
    SCORED_CASE,
    eval_env,
    pricing_model,
    uncited_model,
    write_dataset,
)
from tests.fakes import ScriptedModel, grounded_model
from tests.staff_tokens import bearer, staff_token


@pytest.fixture
async def http(chat_client: ChatClientFactory) -> Any:
    async with chat_client(grounded_model()) as client:
        yield client


@pytest.fixture
def content(tmp_path: Path) -> Path:
    write_dataset(tmp_path / "content", [PRICE_CASE, SCORED_CASE])
    return tmp_path / "content"


class Studio:
    def __init__(self, http: AsyncClient, org: SeededOrg, content: Path, blobs: Path) -> None:
        self.http = http
        self.org = org
        self.content = content
        self.blobs = blobs
        self.admin = bearer(staff_token("admin", org.org_id))
        self.base = f"/org/agents/{org.agent_id}"

    async def agent(self) -> dict[str, Any]:
        response = await self.http.get(self.base, headers=self.admin)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    async def submit(self, extra_instructions: str = "") -> int:
        agent = await self.agent()
        config = dict(agent["draft_config"])
        config["instructions"] = agent["draft_config"]["instructions"] + extra_instructions
        draft = {"draft_revision": agent["draft_revision"], "config": config}
        response = await self.http.put(f"{self.base}/draft", json=draft, headers=self.admin)
        assert response.status_code == 200, response.text
        response = await self.http.post(f"{self.base}/versions", headers=self.admin)
        assert response.status_code == 201, response.text
        number: int = response.json()["number"]
        return number

    async def evaluate(self, number: int, model: ScriptedModel | None = None) -> dict[str, Any]:
        path = f"{self.base}/versions/{number}/eval-runs"
        response = await self.http.post(path, headers=self.admin)
        assert response.status_code == 202, response.text
        env = eval_env(model or pricing_model(), self.content, self.blobs)
        await run_evaluation(env, self.org.org_id, UUID(response.json()["id"]))
        detail = await self.http.get(f"/org/eval-runs/{response.json()['id']}", headers=self.admin)
        body: dict[str, Any] = detail.json()
        return body

    async def act(self, number: int, action: str) -> Any:
        return await self.http.post(
            f"{self.base}/versions/{number}/{action}", json={"reason": "test"}, headers=self.admin
        )


@pytest.fixture
def studio(http: AsyncClient, fluxgate: SeededOrg, content: Path, tmp_path: Path) -> Studio:
    return Studio(http, fluxgate, content, tmp_path / "blobs")


async def release_rows(org: SeededOrg) -> list[tuple[str, int]]:
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(Release.action, func.count())
            .where(Release.org_id == org.org_id)
            .group_by(Release.action)
        )
        return sorted((action, count) for action, count in rows)


async def live_number(studio: Studio) -> int | None:
    live: int | None = (await studio.agent())["live_version"]
    return live


async def test_a_failed_mandatory_case_refuses_approval_and_publishing(studio: Studio) -> None:
    number = await studio.submit("\n" + BREAKS_PRICING)
    run = await studio.evaluate(number)
    assert run["status"] == "failed"
    assert run["mandatory_failed"] == ["growth-price"]
    approve = await studio.act(number, "approve")
    publish = await studio.act(number, "publish")
    assert approve.status_code == 409
    assert approve.json()["detail"]["code"] == "mandatory_case_failed"
    assert publish.status_code == 409
    assert await live_number(studio) == 1
    version = next(v for v in (await studio.agent())["versions"] if v["number"] == number)
    assert version["status"] == "failed"


async def test_a_failed_scored_case_does_not_block_approval(studio: Studio) -> None:
    number = await studio.submit(" Be brief.")
    run = await studio.evaluate(number)
    scored = next(r for r in run["results"] if r["case_id"] == "intent-demo")
    assert (run["status"], scored["passed"]) == ("passed", False)
    assert (await studio.act(number, "approve")).status_code == 200


async def test_an_unapproved_version_cannot_be_published(studio: Studio) -> None:
    number = await studio.submit(" Be brief.")
    untested = await studio.act(number, "publish")
    assert untested.status_code == 409
    assert untested.json()["detail"]["code"] == "no_eval_run"
    assert (await studio.act(number, "approve")).json()["detail"]["code"] == "no_eval_run"

    await studio.evaluate(number)
    passed_not_approved = await studio.act(number, "publish")
    assert passed_not_approved.status_code == 409
    assert passed_not_approved.json()["detail"]["code"] == "not_approved"
    assert await live_number(studio) == 1


async def test_publishing_moves_the_live_pointer_for_new_conversations(
    studio: Studio, http: AsyncClient
) -> None:
    number = await studio.submit(" Be brief.")
    await studio.evaluate(number)
    assert (await studio.act(number, "approve")).status_code == 200
    published = await studio.act(number, "publish")
    assert published.status_code == 200, published.text
    assert published.json()["action"] == "publish"
    assert await live_number(studio) == number
    _headers, conversation_id = await start_chat(http, studio.org)
    async with get_sessionmaker()() as session:
        conversation = await session.get_one(Conversation, conversation_id)
        agent = await session.get_one(Agent, studio.org.agent_id)
    assert conversation.version_id == agent.live_version_id


async def test_rollback_only_to_a_previously_published_version(studio: Studio) -> None:
    never_published = await studio.submit(" Draft that only passes.")
    await studio.evaluate(never_published)
    refused = await studio.act(never_published, "rollback")
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "never_published"

    published = await studio.submit(" Shipped.")
    await studio.evaluate(published)
    await studio.act(published, "approve")
    assert (await studio.act(published, "publish")).status_code == 200
    back = await studio.act(1, "rollback")
    assert back.status_code == 200, back.text
    assert back.json()["action"] == "rollback"
    assert await live_number(studio) == 1
    again = await studio.act(1, "rollback")
    assert again.json()["detail"]["code"] == "already_live"
    forward = await studio.act(published, "rollback")
    assert forward.status_code == 200
    assert await live_number(studio) == published


async def test_each_release_writes_exactly_one_releases_row(studio: Studio) -> None:
    assert await release_rows(studio.org) == [("publish", 1)]
    number = await studio.submit(" Be brief.")
    await studio.act(number, "publish")
    await studio.act(number, "rollback")
    assert await release_rows(studio.org) == [("publish", 1)]
    await studio.evaluate(number)
    await studio.act(number, "approve")
    await studio.act(number, "publish")
    await studio.act(number, "publish")
    assert await release_rows(studio.org) == [("publish", 2)]
    await studio.act(1, "rollback")
    releases = await studio.http.get(f"{studio.base}/releases", headers=studio.admin)
    assert await release_rows(studio.org) == [("publish", 2), ("rollback", 1)]
    assert [(r["action"], r["version"]) for r in releases.json()] == [
        ("rollback", 1),
        ("publish", number),
        ("publish", 1),
    ]


async def test_a_failing_rerun_after_approval_blocks_publishing(studio: Studio) -> None:
    number = await studio.submit(" Be brief.")
    await studio.evaluate(number)
    assert (await studio.act(number, "approve")).status_code == 200
    run = await studio.evaluate(number, uncited_model())
    assert run["status"] == "failed"
    publish = await studio.act(number, "publish")
    assert publish.json()["detail"]["code"] == "mandatory_case_failed"


async def test_submitting_the_same_draft_twice_returns_the_same_version(studio: Studio) -> None:
    first = await studio.submit(" Same.")
    response = await studio.http.post(f"{studio.base}/versions", headers=studio.admin)
    assert response.json()["number"] == first


async def test_a_stale_or_invalid_draft_is_refused(studio: Studio) -> None:
    agent = await studio.agent()
    config = dict(agent["draft_config"])
    stale = {"draft_revision": agent["draft_revision"] - 1, "config": config}
    response = await studio.http.put(f"{studio.base}/draft", json=stale, headers=studio.admin)
    assert response.status_code == 409
    invalid = {**config, "knowledge_sources": ["not-ours"]}
    body = {"draft_revision": agent["draft_revision"], "config": invalid}
    response = await studio.http.put(f"{studio.base}/draft", json=body, headers=studio.admin)
    assert response.status_code == 409
    assert "unknown knowledge source: not-ours" in response.json()["detail"]["message"]
    unknown_tool = {**config, "tools": [*config["tools"], "publish_version"]}
    body = {"draft_revision": agent["draft_revision"], "config": unknown_tool}
    response = await studio.http.put(f"{studio.base}/draft", json=body, headers=studio.admin)
    assert response.json()["detail"]["code"] == "invalid_config"


async def test_publishing_is_refused_while_a_newer_run_has_not_finished(studio: Studio) -> None:
    number = await studio.submit(" Be brief.")
    await studio.evaluate(number)
    assert (await studio.act(number, "approve")).status_code == 200
    queued = await studio.http.post(
        f"{studio.base}/versions/{number}/eval-runs", headers=studio.admin
    )
    assert queued.status_code == 202
    publish = await studio.act(number, "publish")
    assert publish.json()["detail"]["code"] == "eval_in_progress"
    assert await live_number(studio) == 1


async def test_a_crashed_run_is_marked_failed_and_a_job_retry_resumes_it(
    studio: Studio, tmp_path: Path
) -> None:
    number = await studio.submit(" Be brief.")
    response = await studio.http.post(
        f"{studio.base}/versions/{number}/eval-runs", headers=studio.admin
    )
    run_id = UUID(response.json()["id"])
    env = eval_env(pricing_model(), tmp_path / "no-datasets", studio.blobs)
    with pytest.raises(UnknownDataset):
        await run_evaluation(env, studio.org.org_id, run_id)
    async with get_sessionmaker()() as session:
        run = await session.get_one(EvalRun, run_id)
    assert run.status == "failed"
    assert run.error is not None and "UnknownDataset" in run.error
    approve = await studio.act(number, "approve")
    assert approve.json()["detail"]["code"] == "eval_run_crashed"
    await run_evaluation(
        eval_env(pricing_model(), studio.content, studio.blobs), studio.org.org_id, run_id
    )
    async with get_sessionmaker()() as session:
        retried = await session.get_one(EvalRun, run_id)
    assert (retried.status, retried.error) == ("passed", None)
    assert (await studio.act(number, "approve")).status_code == 200


async def seed(org: SeededOrg, instructions: str) -> Agent:
    async with get_sessionmaker()() as session:
        agent, version = await seed_agent(
            session, org.org_id, "sdr", sdr_config(instructions=instructions)
        )
        await session.commit()
    assert version is None
    return agent


async def test_seeding_a_changed_config_updates_the_draft_and_never_publishes(
    fluxgate: SeededOrg,
) -> None:
    before = await seed(fluxgate, sdr_config().instructions)
    agent = await seed(fluxgate, "Changed by content.")
    assert agent.draft_config["instructions"] == "Changed by content."
    assert agent.draft_revision == before.draft_revision + 1
    again = await seed(fluxgate, "Changed by content.")
    assert again.draft_revision == agent.draft_revision
    async with get_sessionmaker()() as session:
        rows = await session.scalar(
            select(func.count()).select_from(Release).where(Release.org_id == fluxgate.org_id)
        )
    assert rows == 1


async def test_seeding_never_replaces_unsubmitted_draft_work(studio: Studio) -> None:
    await seed(studio.org, "Changed by content.")
    agent = await studio.agent()
    config = {**agent["draft_config"], "instructions": "Edited by an Admin."}
    body = {"draft_revision": agent["draft_revision"], "config": config}
    saved = await studio.http.put(f"{studio.base}/draft", json=body, headers=studio.admin)
    assert saved.status_code == 200
    for instructions in ("Changed by content.", "Changed again.", sdr_config().instructions):
        await seed(studio.org, instructions)
    after = await studio.agent()
    assert after["draft_config"]["instructions"] == "Edited by an Admin."
    assert after["draft_revision"] == agent["draft_revision"] + 1


async def test_seeding_starts_even_when_the_stored_draft_no_longer_validates(
    fluxgate: SeededOrg,
) -> None:
    async with get_sessionmaker()() as session:
        agent = await session.get_one(Agent, fluxgate.agent_id)
        agent.draft_config = {"renamed_field": True}
        await session.commit()
    seeded = await seed(fluxgate, "Changed by content.")
    assert seeded.draft_config == {"renamed_field": True}
