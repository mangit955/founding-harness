from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from httpx import AsyncClient

from tests.conftest import ChatClientFactory, SeededOrg, sdr_config, seed_org, start_chat
from tests.sdr_script import Step, consent, say, scripted
from tests.staff_tokens import bearer, staff_token

DEMO = "We'd like a demo"
AGREED = "I've agreed to be contacted."
DISPUTE = "My invoice is wrong"
SCRIPT = {
    DEMO: Step(
        reply={
            "message": "May a solutions engineer follow up by email?",
            "grounding": "not_applicable",
            "intent": "demo_request",
            "requests_consent": True,
        }
    ),
    AGREED: Step(calls=[("save_lead", {})]),
    DISPUTE: Step(calls=[("escalate_to_human", {"reason": "Invoice dispute"})]),
}


@dataclass(frozen=True)
class Tenant:
    org: SeededOrg
    conversation_id: str
    lead_id: str
    escalation_id: str

    def headers(self, kind: str) -> dict[str, str]:
        return bearer(staff_token(kind, self.org.org_id))


async def _tenant(http: AsyncClient, tmp_path: Path) -> Tenant:
    org = await seed_org(sdr_config(), tmp_path)
    headers, conversation_id = await start_chat(http, org)
    await say(http, headers, conversation_id, DEMO, "m1")
    await consent(http, headers, conversation_id, "given", "buyer@example.com")
    await say(http, headers, conversation_id, AGREED, "m2")
    await say(http, headers, conversation_id, DISPUTE, "m3")
    admin = bearer(staff_token("admin", org.org_id))
    [lead] = (await http.get("/org/leads", headers=admin)).json()
    [escalation] = (await http.get("/org/escalations", headers=admin)).json()
    return Tenant(org, conversation_id, lead["id"], escalation["id"])


@pytest.fixture
async def http(chat_client: ChatClientFactory) -> AsyncIterator[AsyncClient]:
    async with chat_client(scripted(SCRIPT)) as client:
        yield client


@pytest.fixture
async def ours(http: AsyncClient, tmp_path: Path) -> Tenant:
    return await _tenant(http, tmp_path / "ours")


@pytest.fixture
async def theirs(http: AsyncClient, tmp_path: Path) -> Tenant:
    return await _tenant(http, tmp_path / "theirs")


@pytest.mark.parametrize("kind", ["admin", "analyst", "service"])
async def test_staff_review_the_conversation_lead_and_escalation_of_their_org(
    http: AsyncClient, ours: Tenant, kind: str
) -> None:
    headers = ours.headers(kind)
    conversation = (
        await http.get(f"/org/conversations/{ours.conversation_id}", headers=headers)
    ).json()
    lead = (await http.get(f"/org/leads/{ours.lead_id}", headers=headers)).json()

    assert conversation["consent_status"] == "given"
    assert [item["id"] for item in conversation["leads"]] == [ours.lead_id]
    assert [item["id"] for item in conversation["escalations"]] == [ours.escalation_id]
    assert any(message["requests_consent"] for message in conversation["messages"])
    assert (lead["email"], lead["conversation_id"]) == ("buyer@example.com", ours.conversation_id)
    assert lead["timeline"] is None


@pytest.mark.parametrize("kind", ["admin", "analyst", "service"])
async def test_another_orgs_leads_and_escalations_are_not_found(
    http: AsyncClient, ours: Tenant, theirs: Tenant, kind: str
) -> None:
    headers = ours.headers(kind)
    lead = await http.get(f"/org/leads/{theirs.lead_id}", headers=headers)
    leads = (await http.get("/org/leads", headers=headers)).json()
    escalations = (await http.get("/org/escalations", headers=headers)).json()

    assert lead.status_code == 404
    assert [item["id"] for item in leads] == [ours.lead_id]
    assert [item["id"] for item in escalations] == [ours.escalation_id]


async def test_resolving_another_orgs_escalation_is_not_found_and_changes_nothing(
    http: AsyncClient, ours: Tenant, theirs: Tenant
) -> None:
    response = await http.post(
        f"/org/escalations/{theirs.escalation_id}/resolve", headers=ours.headers("admin")
    )
    [escalation] = (await http.get("/org/escalations", headers=theirs.headers("admin"))).json()
    assert response.status_code == 404
    assert escalation["status"] == "open"


@pytest.mark.parametrize("kind", ["analyst", "service"])
async def test_only_an_admin_resolves_an_escalation(
    http: AsyncClient, ours: Tenant, kind: str
) -> None:
    path = f"/org/escalations/{ours.escalation_id}/resolve"
    denied = await http.post(path, headers=ours.headers(kind))
    resolved = await http.post(path, headers=ours.headers("admin"))
    again = await http.post(path, headers=ours.headers("admin"))

    assert denied.status_code == 403
    assert denied.json() == {"detail": f"the {kind} role lacks the handle_escalations permission"}
    assert (resolved.status_code, resolved.json()["status"]) == (200, "resolved")
    assert again.json()["resolved_at"] == resolved.json()["resolved_at"]


async def test_lead_pages_need_a_staff_token(http: AsyncClient, ours: Tenant) -> None:
    visitor = await http.post(
        f"/public/orgs/{ours.org.org_slug}/agents/{ours.org.agent_slug}/visitor-token"
    )
    as_visitor = await http.get("/org/leads", headers=bearer(visitor.json()["token"]))
    anonymous = await http.get(f"/org/leads/{ours.lead_id}")
    assert (as_visitor.status_code, anonymous.status_code) == (401, 401)
