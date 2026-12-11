import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select

from founding.core.db import get_sessionmaker
from founding.core.settings import get_settings
from founding.harness.agents import AgentVersion, Release, seed_agent
from founding.harness.evals.models import EvalRun
from founding.harness.evals.runner import create_run
from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, seed_org, start_chat
from tests.fakes import grounded_model
from tests.staff_tokens import bearer, staff_token

PRICING = "# Pricing\n\n## Growth\n\nGrowth costs $499 per month.\n"


@dataclass(frozen=True)
class Tenant:
    org: SeededOrg
    conversation_id: str
    eval_run_id: str

    def resource_paths(self) -> list[str]:
        agent = f"/org/agents/{self.org.agent_id}"
        return [
            agent,
            f"/org/knowledge-sources/{self.org.source_id}",
            f"/org/conversations/{self.conversation_id}",
            f"{agent}/versions/1",
            f"{agent}/releases",
            f"{agent}/monitoring",
            f"/org/eval-runs/{self.eval_run_id}",
        ]

    def release_writes(self, draft_revision: int = 1) -> list[tuple[str, str, object]]:
        agent = f"/org/agents/{self.org.agent_id}"
        reason = {"reason": "access test"}
        return [
            (
                "PUT",
                f"{agent}/draft",
                {"draft_revision": draft_revision, "config": sdr_config().model_dump()},
            ),
            ("POST", f"{agent}/versions", None),
            ("POST", f"{agent}/versions/1/eval-runs", None),
            ("POST", f"{agent}/versions/1/approve", None),
            ("POST", f"{agent}/versions/1/publish", reason),
            ("POST", f"{agent}/versions/1/rollback", reason),
        ]


async def _tenant(http: AsyncClient, tmp_path: Path) -> Tenant:
    org = await seed_org(sdr_config(), tmp_path)
    headers, conversation_id = await start_chat(http, org)
    response = await http.post(
        f"/public/conversations/{conversation_id}/messages",
        json={"client_message_id": "m1", "text": "How much is Growth?"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    async with get_sessionmaker()() as session:
        version = await session.scalar(
            select(AgentVersion).where(AgentVersion.agent_id == org.agent_id)
        )
        assert version is not None
        run = await create_run(session, version, "access test")
        await session.commit()
    return Tenant(org, conversation_id, str(run.id))


@pytest.fixture
async def http(chat_client: ChatClientFactory) -> AsyncIterator[AsyncClient]:
    async with chat_client(grounded_model()) as client:
        yield client


@pytest.fixture
async def ours(http: AsyncClient, tmp_path: Path) -> Tenant:
    return await _tenant(http, tmp_path / "ours")


@pytest.fixture
async def theirs(http: AsyncClient, tmp_path: Path) -> Tenant:
    return await _tenant(http, tmp_path / "theirs")


def as_(kind: str, tenant: Tenant) -> dict[str, str]:
    return bearer(staff_token(kind, tenant.org.org_id))


def _documents(*paths: str) -> dict[str, list[dict[str, str]]]:
    return {"documents": [{"path": path, "content": PRICING} for path in paths]}


@pytest.mark.parametrize("kind", ["admin", "analyst", "service"])
async def test_each_staff_kind_reads_every_resource_of_its_own_org(
    http: AsyncClient, ours: Tenant, kind: str
) -> None:
    for path in ours.resource_paths():
        response = await http.get(path, headers=as_(kind, ours))
        assert response.status_code == 200, (path, response.text)


@pytest.mark.parametrize("kind", ["admin", "analyst", "service"])
async def test_another_orgs_resources_are_not_found(
    http: AsyncClient, ours: Tenant, theirs: Tenant, kind: str
) -> None:
    for path in theirs.resource_paths():
        response = await http.get(path, headers=as_(kind, ours))
        assert response.status_code == 404, (path, response.text)


@pytest.mark.parametrize("kind", ["admin", "analyst", "service"])
async def test_lists_show_only_the_callers_org(
    http: AsyncClient, ours: Tenant, theirs: Tenant, kind: str
) -> None:
    headers = as_(kind, ours)
    agents = (await http.get("/org/agents", headers=headers)).json()
    sources = (await http.get("/org/knowledge-sources", headers=headers)).json()
    conversations = (await http.get("/org/conversations", headers=headers)).json()
    assert [a["id"] for a in agents] == [str(ours.org.agent_id)]
    assert [s["id"] for s in sources] == [str(ours.org.source_id)]
    assert [c["id"] for c in conversations] == [ours.conversation_id]


async def test_me_names_the_principal_its_org_and_permissions(
    http: AsyncClient, ours: Tenant
) -> None:
    response = await http.get("/org/me", headers=as_("analyst", ours))
    body = response.json()
    assert (body["kind"], body["org"]["id"], body["permissions"]) == (
        "analyst",
        str(ours.org.org_id),
        ["view"],
    )


async def test_an_analyst_cannot_write(http: AsyncClient, ours: Tenant) -> None:
    path = f"/org/knowledge-sources/{ours.org.source_id}/documents"
    response = await http.put(path, json=_documents("pricing.md"), headers=as_("analyst", ours))
    assert response.status_code == 403
    assert response.json() == {"detail": "the analyst role lacks the ingest_knowledge permission"}
    source = await http.get(
        f"/org/knowledge-sources/{ours.org.source_id}", headers=as_("analyst", ours)
    )
    assert source.json()["document_count"] > 1


@pytest.mark.parametrize("kind", ["admin", "service"])
async def test_admins_and_service_identities_ingest_into_their_own_org(
    http: AsyncClient, ours: Tenant, kind: str
) -> None:
    path = f"/org/knowledge-sources/{ours.org.source_id}/documents"
    response = await http.put(path, json=_documents("pricing.md"), headers=as_(kind, ours))
    assert response.status_code == 200, response.text
    assert response.json()["removed"] > 0
    source = await http.get(f"/org/knowledge-sources/{ours.org.source_id}", headers=as_(kind, ours))
    assert [d["path"] for d in source.json()["documents"]] == ["pricing.md"]


@pytest.mark.parametrize("kind", ["admin", "service"])
async def test_writing_into_another_org_is_not_found_and_changes_nothing(
    http: AsyncClient, ours: Tenant, theirs: Tenant, kind: str
) -> None:
    path = f"/org/knowledge-sources/{theirs.org.source_id}/documents"
    response = await http.put(path, json=_documents("pricing.md"), headers=as_(kind, ours))
    assert response.status_code == 404
    source = await http.get(
        f"/org/knowledge-sources/{theirs.org.source_id}", headers=as_(kind, theirs)
    )
    assert source.json()["document_count"] > 1


async def test_an_empty_document_list_is_rejected_rather_than_emptying_the_source(
    http: AsyncClient, ours: Tenant
) -> None:
    response = await http.put(
        f"/org/knowledge-sources/{ours.org.source_id}/documents",
        json={"documents": []},
        headers=as_("admin", ours),
    )
    assert response.status_code == 422


@pytest.mark.parametrize("path", ["../escape.md", "notes.txt", ".hidden.md"])
async def test_document_paths_must_be_plain_markdown_names(
    http: AsyncClient, ours: Tenant, path: str
) -> None:
    response = await http.put(
        f"/org/knowledge-sources/{ours.org.source_id}/documents",
        json=_documents(path),
        headers=as_("admin", ours),
    )
    assert response.status_code == 422


async def test_requests_without_a_staff_token_are_unauthorized(
    http: AsyncClient, ours: Tenant
) -> None:
    visitor = await http.post(
        f"/public/orgs/{ours.org.org_slug}/agents/{ours.org.agent_slug}/visitor-token"
    )
    visitor_headers = bearer(visitor.json()["token"])
    missing = await http.get("/org/agents")
    as_visitor = await http.get("/org/agents", headers=visitor_headers)
    forged = await http.get("/org/agents", headers=bearer("not-a-token"))
    assert (missing.status_code, as_visitor.status_code, forged.status_code) == (401, 401, 401)
    assert missing.headers["www-authenticate"] == "Bearer"


async def test_a_staff_token_is_not_a_visitor_token(http: AsyncClient, ours: Tenant) -> None:
    response = await http.post("/public/conversations", headers=as_("admin", ours))
    assert response.status_code == 401


async def test_a_token_without_a_founding_role_is_forbidden(
    http: AsyncClient, ours: Tenant
) -> None:
    response = await http.get(
        "/org/agents", headers=bearer(staff_token(["offline_access"], ours.org.org_id))
    )
    assert response.status_code == 403


async def test_a_visitor_token_for_one_agent_cannot_use_another_agents_conversation(
    http: AsyncClient, ours: Tenant
) -> None:
    async with get_sessionmaker()() as session:
        await seed_agent(session, ours.org.org_id, "second", sdr_config(name="Second"))
        await session.commit()
    token = await http.post(f"/public/orgs/{ours.org.org_slug}/agents/second/visitor-token")
    other_agent = bearer(token.json()["token"])
    path = f"/public/conversations/{ours.conversation_id}/messages"
    read = await http.get(path, headers=other_agent)
    write = await http.post(
        path, json={"client_message_id": "x", "text": "hi"}, headers=other_agent
    )
    assert (read.status_code, write.status_code) == (403, 403)


async def test_a_visitor_cannot_reach_another_orgs_conversation(
    http: AsyncClient, ours: Tenant, theirs: Tenant
) -> None:
    headers, _ = await start_chat(http, ours.org)
    response = await http.get(
        f"/public/conversations/{theirs.conversation_id}/messages", headers=headers
    )
    assert response.status_code == 404


SENTINEL_API_KEY = "sk-or-v1-" + secrets.token_hex(24)
SENTINEL_LANGFUSE_KEY = "sk-lf-" + secrets.token_hex(16)


async def _send(
    http: AsyncClient, method: str, path: str, body: object, headers: dict[str, str]
) -> int:
    response = await http.request(method, path, json=body, headers=headers)
    return response.status_code


async def test_an_analyst_cannot_edit_evaluate_or_release(http: AsyncClient, ours: Tenant) -> None:
    analyst = as_("analyst", ours)
    codes = [await _send(http, *write, analyst) for write in ours.release_writes()]
    assert codes == [403] * len(codes)


async def test_a_service_identity_can_run_evals_but_not_release(
    http: AsyncClient, ours: Tenant
) -> None:
    service = as_("service", ours)
    codes = {
        path.rsplit("/", 1)[-1]: await _send(http, m, path, b, service)
        for m, path, b in ours.release_writes()
    }
    assert codes == {
        "draft": 403,
        "versions": 403,
        "eval-runs": 202,
        "approve": 403,
        "publish": 403,
        "rollback": 403,
    }


async def _release_state(org: SeededOrg) -> tuple[int, int, int]:
    async with get_sessionmaker()() as session:
        versions = await session.scalar(
            select(func.count()).select_from(AgentVersion).where(AgentVersion.org_id == org.org_id)
        )
        releases = await session.scalar(
            select(func.count()).select_from(Release).where(Release.org_id == org.org_id)
        )
        runs = await session.scalar(
            select(func.count()).select_from(EvalRun).where(EvalRun.org_id == org.org_id)
        )
    return versions or 0, releases or 0, runs or 0


async def test_release_writes_into_another_org_are_not_found_and_change_nothing(
    http: AsyncClient, ours: Tenant, theirs: Tenant
) -> None:
    before = await _release_state(theirs.org)
    admin = as_("admin", ours)
    codes = [await _send(http, *write, admin) for write in theirs.release_writes()]
    assert codes == [404] * len(codes)
    assert await _release_state(theirs.org) == before


async def test_no_secret_or_token_appears_in_responses_or_logs(
    http: AsyncClient,
    ours: Tenant,
    theirs: Tenant,
    capfd: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "openrouter_api_key", SecretStr(SENTINEL_API_KEY))
    monkeypatch.setattr(settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(settings, "langfuse_secret_key", SecretStr(SENTINEL_LANGFUSE_KEY))
    admin, analyst = as_("admin", ours), as_("analyst", ours)
    visitor = await http.post(
        f"/public/orgs/{ours.org.org_slug}/agents/{ours.org.agent_slug}/visitor-token"
    )
    visitor_token = visitor.json()["token"]
    capfd.readouterr()

    bodies: list[str] = []
    for headers in (admin, analyst, bearer("not-a-token"), {}):
        for path in [
            "/org/me",
            "/org/agents",
            "/org/settings",
            "/public/auth-config",
            *ours.resource_paths(),
        ]:
            bodies.append((await http.get(path, headers=headers)).text)
        for path in theirs.resource_paths():
            bodies.append((await http.get(path, headers=headers)).text)
        bodies.append(
            (
                await http.put(
                    f"/org/knowledge-sources/{ours.org.source_id}/documents",
                    json=_documents("pricing.md"),
                    headers=headers,
                )
            ).text
        )
    headers, conversation_id = await start_chat(http, ours.org)
    reply = await http.post(
        f"/public/conversations/{conversation_id}/messages",
        json={"client_message_id": "m1", "text": "Growth price?"},
        headers=headers,
    )
    bodies.append(reply.text)

    captured = capfd.readouterr()
    output = "\n".join([*bodies, captured.out, captured.err])
    secrets = {
        "openrouter key": SENTINEL_API_KEY,
        "langfuse secret key": SENTINEL_LANGFUSE_KEY,
        "visitor signing secret": settings.visitor_token_secret.get_secret_value(),
        "admin token": admin["Authorization"].removeprefix("Bearer "),
        "analyst token": analyst["Authorization"].removeprefix("Bearer "),
        "visitor token": visitor_token,
    }
    leaked = [name for name, value in secrets.items() if value in output]
    assert "turn_finished" in captured.out
    assert leaked == []


async def test_settings_say_what_is_configured_without_any_value(
    http: AsyncClient, ours: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "openrouter_api_key", SecretStr(SENTINEL_API_KEY))
    monkeypatch.setattr(settings, "langfuse_public_key", None)
    for kind in ("admin", "analyst"):
        response = await http.get("/org/settings", headers=as_(kind, ours))
        assert response.status_code == 200
        body = response.json()
        configured = {item["name"]: item["configured"] for item in body["integrations"]}
        assert configured["OpenRouter inference"] is True
        assert configured["Langfuse tracing"] is False
        assert body["org"]["slug"] == ours.org.org_slug
        assert "save_lead" in {tool["id"] for tool in body["tools"]}
        assert SENTINEL_API_KEY not in response.text
    assert (await http.get("/org/settings")).status_code == 401


async def test_the_web_app_gets_the_issuer_and_public_client_id(http: AsyncClient) -> None:
    response = await http.get("/public/auth-config")
    settings = get_settings()
    assert response.json() == {
        "issuer": settings.oidc_issuer,
        "client_id": settings.oidc_web_client_id,
    }
