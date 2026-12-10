from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from founding.api.deps import RuntimeDep, SessionDep, VisitorDep
from founding.core.identity import Principal, issue_visitor_token
from founding.core.knowledge.service import CitedSource, describe_refs
from founding.core.settings import get_settings
from founding.harness.agents import find_live_agent
from founding.harness.consent import (
    CONSENT_TEXT,
    ConsentConflict,
    InvalidEmail,
    record_consent,
)
from founding.harness.context import ConsentStatus
from founding.harness.conversations import (
    AgentNotLive,
    ConversationNotFound,
    get_own_conversation,
    list_messages,
    reply_from_message,
    start_live_conversation,
)
from founding.harness.reply import AgentReply
from founding.harness.runtime import TurnInProgress, TurnRejected, TurnRuntime

router = APIRouter(prefix="/public", tags=["public chat"])


class VisitorTokenOut(BaseModel):
    token: str
    agent_name: str


class AuthConfigOut(BaseModel):
    issuer: str
    client_id: str


class ConversationOut(BaseModel):
    id: UUID


class SendMessageIn(BaseModel):
    client_message_id: str = Field(
        min_length=1, max_length=100, description="Chosen by the client; resending it is safe"
    )
    text: str = Field(min_length=1)


class CitationOut(BaseModel):
    ref: str
    title: str
    heading: str


class MessageOut(BaseModel):
    role: str
    content: str
    citations: list[CitationOut] = []
    intent: str | None = None
    grounding: str | None = None
    requests_consent: bool = False


class ConsentIn(BaseModel):
    decision: ConsentStatus
    email: str | None = Field(default=None, max_length=320)


class ConsentOut(BaseModel):
    status: ConsentStatus | None
    text: str


class TurnOut(BaseModel):
    turn_id: UUID
    status: str
    reply: MessageOut


def _message_out(
    role: str, content: str, reply: AgentReply | None, cited: dict[str, CitedSource]
) -> MessageOut:
    if reply is None:
        return MessageOut(role=role, content=content)
    citations = [
        CitationOut(ref=ref, title=cited[ref].document_title, heading=cited[ref].heading)
        for ref in reply.citations
        if ref in cited
    ]
    return MessageOut(
        role=role,
        content=content,
        citations=citations,
        intent=reply.intent,
        grounding=reply.grounding.value,
        requests_consent=reply.requests_consent,
    )


async def _cited_sources(
    session: AsyncSession, org_id: UUID, refs: list[str]
) -> dict[str, CitedSource]:
    return {source.ref: source for source in await describe_refs(session, org_id, refs)}


@router.get("/auth-config")
async def auth_config() -> AuthConfigOut:
    settings = get_settings()
    return AuthConfigOut(issuer=settings.oidc_issuer, client_id=settings.oidc_web_client_id)


@router.post("/orgs/{org_slug}/agents/{agent_slug}/visitor-token")
async def create_visitor_token(
    org_slug: str, agent_slug: str, session: SessionDep
) -> VisitorTokenOut:
    agent = await find_live_agent(session, org_slug, agent_slug)
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
    token = issue_visitor_token(agent.org_id, agent.id)
    return VisitorTokenOut(token=token, agent_name=agent.name)


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(principal: VisitorDep, session: SessionDep) -> ConversationOut:
    try:
        conversation = await start_live_conversation(session, principal)
    except AgentNotLive as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found") from error
    await session.commit()
    return ConversationOut(id=conversation.id)


@router.get("/conversations/{conversation_id}/messages")
async def get_messages(
    conversation_id: UUID, principal: VisitorDep, session: SessionDep
) -> list[MessageOut]:
    try:
        conversation = await get_own_conversation(session, principal, conversation_id)
    except ConversationNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found") from error
    messages = await list_messages(session, conversation)
    all_refs = [ref for message in messages for ref in message.citations]
    cited = await _cited_sources(session, principal.org_id, all_refs)
    out = []
    for message in messages:
        reply = reply_from_message(message) if message.role == "assistant" else None
        out.append(_message_out(message.role, message.content, reply, cited))
    return out


async def answer(
    runtime: TurnRuntime,
    session: AsyncSession,
    principal: Principal,
    conversation_id: UUID,
    body: SendMessageIn,
) -> TurnOut:
    try:
        result = await runtime.run_turn(
            principal, conversation_id, body.client_message_id, body.text
        )
    except ConversationNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found") from error
    except TurnInProgress as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "this message is already being answered; resend it shortly to get the reply",
        ) from error
    except TurnRejected as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": error.code, "message": str(error)}
        ) from error

    cited = await _cited_sources(session, principal.org_id, result.reply.citations)
    reply = _message_out("assistant", result.reply.message, result.reply, cited)
    return TurnOut(turn_id=result.turn_id, status=result.status, reply=reply)


async def decide_consent(
    session: AsyncSession, principal: Principal, conversation_id: UUID, body: ConsentIn
) -> ConsentOut:
    try:
        conversation = await record_consent(
            session, principal, conversation_id, body.decision, body.email
        )
    except ConversationNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found") from error
    except InvalidEmail as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": "invalid_email", "message": str(error)}
        ) from error
    except ConsentConflict as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "consent_conflict", "message": str(error)}
        ) from error
    await session.commit()
    return ConsentOut(status=conversation.consent_status, text=CONSENT_TEXT)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID,
    body: SendMessageIn,
    principal: VisitorDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> TurnOut:
    return await answer(runtime, session, principal, conversation_id, body)


@router.get("/conversations/{conversation_id}/consent")
async def get_consent(
    conversation_id: UUID, principal: VisitorDep, session: SessionDep
) -> ConsentOut:
    try:
        conversation = await get_own_conversation(session, principal, conversation_id)
    except ConversationNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found") from error
    return ConsentOut(status=conversation.consent_status, text=CONSENT_TEXT)


@router.post("/conversations/{conversation_id}/consent")
async def give_or_decline_consent(
    conversation_id: UUID, body: ConsentIn, principal: VisitorDep, session: SessionDep
) -> ConsentOut:
    return await decide_consent(session, principal, conversation_id, body)
