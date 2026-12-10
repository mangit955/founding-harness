from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from founding.api.deps import KnowledgeIngesterDep, RuntimeDep, ViewerDep
from founding.core.db import get_in_org, session_scope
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
    Conversation,
    TurnStatus,
    list_conversations,
    list_messages,
    list_turns,
)

router = APIRouter(prefix="/org", tags=["org"])
SessionDep = Annotated[AsyncSession, Depends(session_scope)]

MARKDOWN_PATH = r"^[A-Za-z0-9][A-Za-z0-9._-]*\.md$"
MAX_DOCUMENT_CHARS = 200_000
MAX_DOCUMENTS = 200


class OrgOut(BaseModel):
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


class VersionOut(BaseModel):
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


class DocumentOut(BaseModel):
    path: str
    title: str


class KnowledgeSourceOut(KnowledgeSourceSummaryOut):
    documents: list[DocumentOut]


class DocumentIn(BaseModel):
    path: str = Field(pattern=MARKDOWN_PATH, max_length=300)
    content: str = Field(max_length=MAX_DOCUMENT_CHARS)


class DocumentsIn(BaseModel):
    documents: list[DocumentIn] = Field(min_length=1, max_length=MAX_DOCUMENTS)


class ConversationSummaryOut(BaseModel):
    id: UUID
    agent_id: UUID
    channel: Channel
    created_at: datetime


class ConversationMessageOut(BaseModel):
    role: Role
    content: str
    citations: list[str]
    intent: str | None
    grounding: str | None


class TurnOut(BaseModel):
    id: UUID
    status: TurnStatus
    model: str
    latency_ms: int | None
    tool_call_count: int
    error_code: str | None


class ConversationOut(ConversationSummaryOut):
    messages: list[ConversationMessageOut]
    turns: list[TurnOut]


@router.get("/me")
async def me(principal: ViewerDep, session: SessionDep) -> MeOut:
    org = await get_org(session, principal.org_id)
    return MeOut(
        name=principal.name,
        kind=principal.kind,
        org=OrgOut(id=org.id, slug=org.slug, name=org.name),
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
        versions=[
            VersionOut(number=v.number, config_hash=v.config_hash, created_at=v.created_at)
            for v in versions
        ],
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
        documents=[DocumentOut(path=doc.path, title=doc.title) for doc in documents],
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
        ConversationSummaryOut(
            id=c.id, agent_id=c.agent_id, channel=c.channel, created_at=c.created_at
        )
        for c in await list_conversations(session, principal.org_id)
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: UUID, principal: ViewerDep, session: SessionDep
) -> ConversationOut:
    conversation = await get_in_org(session, Conversation, principal.org_id, conversation_id)
    messages = await list_messages(session, conversation)
    turns = await list_turns(session, conversation)
    return ConversationOut(
        id=conversation.id,
        agent_id=conversation.agent_id,
        channel=conversation.channel,
        created_at=conversation.created_at,
        messages=[
            ConversationMessageOut(
                role=m.role,
                content=m.content,
                citations=m.citations,
                intent=m.intent,
                grounding=m.grounding,
            )
            for m in messages
        ],
        turns=[
            TurnOut(
                id=t.id,
                status=t.status,
                model=t.model,
                latency_ms=t.latency_ms,
                tool_call_count=t.tool_call_count,
                error_code=t.error_code,
            )
            for t in turns
        ],
    )
