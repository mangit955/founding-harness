from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from founding.api.deps import AgentEditorDep, RuntimeDep, SessionDep
from founding.api.routers.agents import DraftOut, refused
from founding.api.routers.public_chat import (
    ConsentIn,
    ConsentOut,
    SendMessageIn,
    TurnOut,
    answer,
    decide_consent,
)
from founding.apps.studio.builder import (
    MAX_HISTORY,
    BuilderFailed,
    BuilderMessage,
    propose,
)
from founding.apps.studio.operations import Operation
from founding.apps.studio.studio import (
    STARTER_DRAFT,
    StudioCatalog,
    apply_to_draft,
    field_changes,
    new_agent_config,
    revise,
    studio_catalog,
)
from founding.core.db import NotFound, get_in_org
from founding.core.identity import Principal
from founding.core.settings import get_settings
from founding.core.tracing import TraceContext
from founding.harness.agents import Agent, create_draft_agent
from founding.harness.config import AgentConfig
from founding.harness.conversations import (
    DRAFT_LABEL,
    Conversation,
    start_playground_conversation,
)
from founding.harness.releases import DraftConflict, ReleaseRefused
from founding.harness.runtime import TurnRuntime

router = APIRouter(prefix="/org", tags=["studio"])
MAX_BASE_OPERATIONS = 100


class BuilderIn(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[BuilderMessage] = Field(default_factory=list, max_length=MAX_HISTORY)


class NewAgentBuilderIn(BuilderIn):
    base_operations: list[Operation] = Field(
        default_factory=list,
        max_length=MAX_BASE_OPERATIONS,
        description="The operations of the proposal being refined; empty for a first proposal",
    )


class FieldChangeOut(BaseModel):
    field: str
    before: Any
    after: Any


class ProposalOut(BaseModel):
    reply: str
    operations: list[Operation]
    changes: list[FieldChangeOut]
    config: dict[str, object]
    base_revision: int | None
    model_calls: int
    input_tokens: int
    output_tokens: int
    latency_ms: int


class OperationsIn(BaseModel):
    draft_revision: int
    operations: list[Operation] = Field(min_length=1)


class NewAgentIn(BaseModel):
    operations: list[Operation] = Field(min_length=1)


class NewAgentOut(BaseModel):
    id: UUID
    slug: str


class PlaygroundOut(BaseModel):
    id: UUID


async def _studio(session: SessionDep, runtime: TurnRuntime, org_id: UUID) -> StudioCatalog:
    return await studio_catalog(session, runtime.catalog, org_id, get_settings().content_dir)


async def _proposal(
    runtime: TurnRuntime,
    studio: StudioCatalog,
    principal: Principal,
    agent: Agent | None,
    body: BuilderIn,
    base_operations: list[Operation],
) -> ProposalOut:
    starter = STARTER_DRAFT.model_dump(mode="json")
    before = agent.draft_config if agent else starter
    try:
        draft = (
            before if agent else revise(studio, starter, base_operations).model_dump(mode="json")
        )
    except ReleaseRefused as error:
        raise refused(error) from error
    subject = str(agent.id) if agent else "new"
    trace = TraceContext(
        name="builder",
        session_id=f"studio:{principal.org_id}:{subject}",
        version=DRAFT_LABEL,
        metadata={"org_id": str(principal.org_id), "agent_id": subject, "channel": "studio"},
        tags=["studio", f"agent:{subject}"],
        input=body.message,
    )
    try:
        proposal = await propose(
            studio,
            runtime.model_factory(get_settings().builder_model),
            runtime.tracer,
            trace,
            draft,
            agent is None,
            body.message,
            body.history,
        )
    except BuilderFailed as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": error.code, "message": f"The builder found no valid Draft: {error}"},
        ) from error
    changes = field_changes(AgentConfig.model_validate(before), proposal.config)
    return ProposalOut(
        reply=proposal.reply,
        operations=[*base_operations, *proposal.operations],
        changes=[FieldChangeOut(**vars(change)) for change in changes],
        config=proposal.config.model_dump(mode="json"),
        base_revision=agent.draft_revision if agent else None,
        model_calls=proposal.model_calls,
        input_tokens=proposal.input_tokens,
        output_tokens=proposal.output_tokens,
        latency_ms=proposal.latency_ms,
    )


@router.post("/builder")
async def propose_new_agent(
    body: NewAgentBuilderIn, principal: AgentEditorDep, runtime: RuntimeDep, session: SessionDep
) -> ProposalOut:
    studio = await _studio(session, runtime, principal.org_id)
    return await _proposal(runtime, studio, principal, None, body, body.base_operations)


@router.post("/agents", status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: NewAgentIn, principal: AgentEditorDep, runtime: RuntimeDep, session: SessionDep
) -> NewAgentOut:
    studio = await _studio(session, runtime, principal.org_id)
    try:
        config = new_agent_config(studio, body.operations)
    except ReleaseRefused as error:
        raise refused(error) from error
    agent = await create_draft_agent(session, principal.org_id, config)
    await session.commit()
    return NewAgentOut(id=agent.id, slug=agent.slug)


@router.post("/agents/{agent_id}/builder")
async def propose_draft_edits(
    agent_id: UUID,
    body: BuilderIn,
    principal: AgentEditorDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> ProposalOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    studio = await _studio(session, runtime, principal.org_id)
    return await _proposal(runtime, studio, principal, agent, body, [])


@router.post("/agents/{agent_id}/draft/operations")
async def apply_operations(
    agent_id: UUID,
    body: OperationsIn,
    principal: AgentEditorDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> DraftOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    studio = await _studio(session, runtime, principal.org_id)
    try:
        agent = await apply_to_draft(session, studio, agent, body.operations, body.draft_revision)
    except (ReleaseRefused, DraftConflict) as error:
        raise refused(error) from error
    await session.commit()
    return DraftOut(draft_revision=agent.draft_revision, draft_config=agent.draft_config)


def _tester(principal: Principal, agent_id: UUID) -> Principal:
    return Principal(
        kind="visitor", org_id=principal.org_id, subject=principal.subject, agent_id=agent_id
    )


async def _playground(
    session: SessionDep, principal: Principal, agent_id: UUID, conversation_id: UUID
) -> Principal:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    conversation = await get_in_org(session, Conversation, principal.org_id, conversation_id)
    tester = _tester(principal, agent.id)
    mine = conversation.agent_id == agent.id and conversation.visitor_id == tester.subject
    if conversation.channel != "playground" or not mine:
        raise NotFound("Playground conversation")
    await session.rollback()
    return tester


@router.post("/agents/{agent_id}/playground", status_code=status.HTTP_201_CREATED)
async def start_playground(
    agent_id: UUID, principal: AgentEditorDep, session: SessionDep
) -> PlaygroundOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    conversation = await start_playground_conversation(session, _tester(principal, agent.id))
    await session.commit()
    return PlaygroundOut(id=conversation.id)


@router.post("/agents/{agent_id}/playground/{conversation_id}/messages")
async def send_playground_message(
    agent_id: UUID,
    conversation_id: UUID,
    body: SendMessageIn,
    principal: AgentEditorDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> TurnOut:
    tester = await _playground(session, principal, agent_id, conversation_id)
    return await answer(runtime, session, tester, conversation_id, body)


@router.post("/agents/{agent_id}/playground/{conversation_id}/consent")
async def decide_playground_consent(
    agent_id: UUID,
    conversation_id: UUID,
    body: ConsentIn,
    principal: AgentEditorDep,
    session: SessionDep,
) -> ConsentOut:
    tester = await _playground(session, principal, agent_id, conversation_id)
    return await decide_consent(session, tester, conversation_id, body)
