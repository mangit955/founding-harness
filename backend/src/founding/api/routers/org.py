from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from founding.api.deps import KnowledgeIngesterDep, RuntimeDep, SessionDep, ViewerDep
from founding.api.routers.sdr import EscalationOut, LeadSummaryOut
from founding.api.schemas import FromRow
from founding.apps.sdr.leads import leads_for_conversation, list_escalations
from founding.core.db import get_in_org
from founding.core.identity import PERMISSIONS, Permission, PrincipalKind, get_org
from founding.core.inference import PROVIDER_RETRIES
from founding.core.knowledge.models import KnowledgeSource
from founding.core.knowledge.service import (
    IngestStats,
    ingest_files,
    list_documents,
    list_sources,
)
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.harness.agents import list_agents
from founding.harness.context import ConsentStatus, Role
from founding.harness.conversations import (
    Channel,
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


class IntegrationOut(BaseModel):
    name: str
    configured: bool
    detail: str


class ModelOut(BaseModel):
    id: str
    label: str


class ToolOut(BaseModel):
    id: str
    side_effect: bool
    allowed_principals: list[PrincipalKind]


class SkillOut(BaseModel):
    id: str
    required_tools: list[str]


class SettingsOut(BaseModel):
    org: OrgOut
    integrations: list[IntegrationOut]
    models: list[ModelOut]
    tools: list[ToolOut]
    skills: list[SkillOut]
    roles: dict[PrincipalKind, list[Permission]]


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


@router.get("/settings")
async def get_org_settings(
    principal: ViewerDep, runtime: RuntimeDep, session: SessionDep
) -> SettingsOut:
    settings = get_settings()
    catalog = runtime.catalog
    key = settings.openrouter_api_key
    return SettingsOut(
        org=OrgOut.model_validate(await get_org(session, principal.org_id)),
        integrations=[
            IntegrationOut(
                name="OpenRouter inference",
                configured=key is not None and bool(key.get_secret_value()),
                detail=f"{settings.openrouter_base_url}, {PROVIDER_RETRIES} retries on 429/5xx",
            ),
            IntegrationOut(
                name="Langfuse tracing",
                configured=settings.tracing_configured,
                detail=settings.langfuse_host,
            ),
            IntegrationOut(
                name="Keycloak sign-in",
                configured=True,
                detail=settings.oidc_issuer,
            ),
            IntegrationOut(
                name="Embeddings",
                configured=True,
                detail=f"{settings.embedding_model}, local",
            ),
        ],
        models=[ModelOut(id=m.id, label=m.label) for m in catalog.models.values()],
        tools=[
            ToolOut(
                id=t.id, side_effect=t.side_effect, allowed_principals=sorted(t.allowed_principals)
            )
            for t in catalog.tools.values()
        ],
        skills=[
            SkillOut(id=s.id, required_tools=list(s.required_tools))
            for s in catalog.skills.values()
        ],
        roles={kind: sorted(perms) for kind, perms in PERMISSIONS.items() if perms},
    )
