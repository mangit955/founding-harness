from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from founding.api.deps import KnowledgeIngesterDep, RuntimeDep, SessionDep, ViewerDep
from founding.api.routers.sdr import EscalationOut, LeadSummaryOut
from founding.apps.sdr.leads import leads_for_conversation, list_escalations
from founding.core.db import get_in_org
from founding.core.identity import PERMISSIONS, Permission, PrincipalKind, get_org
from founding.core.knowledge.models import KnowledgeSource
from founding.core.knowledge.service import (
    IngestStats,
    ingest_files,
    list_documents,
    list_sources,
)
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.harness.agents import Agent, list_agents, list_versions
from founding.harness.context import Role
from founding.harness.conversations import (
    Channel,
    ConsentStatus,
    Conversation,
    TurnStatus,
    list_conversations,
    list_messages,
    list_turns,
)

router = APIRouter(prefix="/org", tags=["org"])

MARKDOWN_PATH = r"^[A-Za-z0-9][A-Za-z0-9._-]*\.md$"
MAX_DOCUMENT_CHARS = 200_000
MAX_DOCUMENTS = 200


class FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OrgOut(FromRow):
    id: UUID
    slug: str
    name: str


class MeOut(BaseModel):
    name: str
    kind: PrincipalKind
    org: OrgOut
    permissions: list[Permission]


class AgentSummaryOut(BaseModel):
    id: UUID
    slug: str
    name: str
    live_version: int | None


class VersionOut(FromRow):
    number: int
    config_hash: str
    created_at: datetime


class AgentOut(AgentSummaryOut):
    draft_revision: int
    draft_config: dict[str, object]
    versions: list[VersionOut]


class KnowledgeSourceSummaryOut(BaseModel):
    id: UUID
    slug: str
    name: str
    document_count: int


class DocumentOut(FromRow):
    path: str
    title: str


class KnowledgeSourceOut(KnowledgeSourceSummaryOut):
    documents: list[DocumentOut]


class DocumentIn(BaseModel):
    path: str = Field(pattern=MARKDOWN_PATH, max_length=300)
    content: str = Field(max_length=MAX_DOCUMENT_CHARS)


class DocumentsIn(BaseModel):
    documents: list[DocumentIn] = Field(min_length=1, max_length=MAX_DOCUMENTS)


class ConversationSummaryOut(FromRow):
    id: UUID
    agent_id: UUID
    channel: Channel
    consent_status: ConsentStatus | None
    created_at: datetime


class ConversationMessageOut(FromRow):
    role: Role
    content: str
    citations: list[str]
    intent: str | None
    grounding: str | None
    requests_consent: bool


class TurnOut(FromRow):
    id: UUID
    status: TurnStatus
    model: str
    latency_ms: int | None
    tool_call_count: int
    error_code: str | None


class ConversationOut(ConversationSummaryOut):
    consent_at: datetime | None
    state: dict[str, object]
    messages: list[ConversationMessageOut]
    turns: list[TurnOut]
    leads: list[LeadSummaryOut]
    escalations: list[EscalationOut]


@router.get("/me")
async def me(principal: ViewerDep, session: SessionDep) -> MeOut:
    org = await get_org(session, principal.org_id)
    return MeOut(
        name=principal.name,
        kind=principal.kind,
        org=OrgOut.model_validate(org),
        permissions=sorted(PERMISSIONS[principal.kind]),
    )


@router.get("/agents")
async def get_agents(principal: ViewerDep, session: SessionDep) -> list[AgentSummaryOut]:
    return [
        AgentSummaryOut(id=agent.id, slug=agent.slug, name=agent.name, live_version=live)
        for agent, live in await list_agents(session, principal.org_id)
    ]


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: UUID, principal: ViewerDep, session: SessionDep) -> AgentOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    versions = await list_versions(session, agent)
    live = next((v.number for v in versions if v.id == agent.live_version_id), None)
    return AgentOut(
        id=agent.id,
        slug=agent.slug,
        name=agent.name,
        live_version=live,
        draft_revision=agent.draft_revision,
        draft_config=agent.draft_config,
        versions=[VersionOut.model_validate(v) for v in versions],
    )


@router.get("/knowledge-sources")
async def get_knowledge_sources(
    principal: ViewerDep, session: SessionDep
) -> list[KnowledgeSourceSummaryOut]:
    return [
        KnowledgeSourceSummaryOut(
            id=source.id, slug=source.slug, name=source.name, document_count=count
        )
        for source, count in await list_sources(session, principal.org_id)
    ]


@router.get("/knowledge-sources/{source_id}")
async def get_knowledge_source(
    source_id: UUID, principal: ViewerDep, session: SessionDep
) -> KnowledgeSourceOut:
    source = await get_in_org(session, KnowledgeSource, principal.org_id, source_id)
    documents = await list_documents(session, source)
    return KnowledgeSourceOut(
        id=source.id,
        slug=source.slug,
        name=source.name,
        document_count=len(documents),
        documents=[DocumentOut.model_validate(doc) for doc in documents],
    )


@router.put("/knowledge-sources/{source_id}/documents")
async def replace_documents(
    source_id: UUID,
    body: DocumentsIn,
    principal: KnowledgeIngesterDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> IngestStats:
    source = await get_in_org(session, KnowledgeSource, principal.org_id, source_id)
    files = {doc.path: doc.content.encode() for doc in body.documents}
    blobs = LocalBlobStore(get_settings().blob_dir)
    stats = await ingest_files(session, runtime.embedder, blobs, source, files)
    await session.commit()
    return stats


@router.get("/conversations")
async def get_conversations(
    principal: ViewerDep, session: SessionDep
) -> list[ConversationSummaryOut]:
    return [
        ConversationSummaryOut.model_validate(c)
        for c in await list_conversations(session, principal.org_id)
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: UUID, principal: ViewerDep, session: SessionDep
) -> ConversationOut:
    conversation = await get_in_org(session, Conversation, principal.org_id, conversation_id)
    messages = await list_messages(session, conversation)
    turns = await list_turns(session, conversation)
    leads = await leads_for_conversation(session, conversation)
    escalations = await list_escalations(session, principal.org_id, conversation.id)
    summary = ConversationSummaryOut.model_validate(conversation)
    return ConversationOut(
        **summary.model_dump(),
        consent_at=conversation.consent_at,
        state=conversation.state,
        messages=[ConversationMessageOut.model_validate(m) for m in messages],
        turns=[TurnOut.model_validate(t) for t in turns],
        leads=[LeadSummaryOut.model_validate(lead) for lead in leads],
        escalations=[EscalationOut.model_validate(e) for e in escalations],
    )
