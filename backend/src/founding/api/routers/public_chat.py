"""Public chat API for Visitors: get a token, start a Conversation, send messages.

Visitors only ever talk to an Agent's Live Version. A token is scoped to one Org and one Agent,
and a Conversation can only be read or written with the token that started it.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from founding.api.deps import RuntimeDep, VisitorDep
from founding.core.db import session_scope
from founding.core.identity import issue_visitor_token
from founding.core.knowledge.service import CitedSource, describe_refs
from founding.harness.agents import Agent, find_live_agent
from founding.harness.conversations import (
    ConversationNotFound,
    get_own_conversation,
    list_messages,
    start_conversation,
)
from founding.harness.runtime import TurnInProgress, TurnRejected

router = APIRouter(prefix="/public", tags=["public chat"])
SessionDep = Annotated[AsyncSession, Depends(session_scope)]


class VisitorTokenOut(BaseModel):
    token: str
    agent_name: str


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


class TurnOut(BaseModel):
    turn_id: UUID
    status: str
    reply: MessageOut


def _citations(cited: list[CitedSource]) -> list[CitationOut]:
    return [CitationOut(ref=c.ref, title=c.document_title, heading=c.heading) for c in cited]


@router.post("/orgs/{org_slug}/agents/{agent_slug}/visitor-token")
async def create_visitor_token(
    org_slug: str, agent_slug: str, session: SessionDep
) -> VisitorTokenOut:
    found = await find_live_agent(session, org_slug, agent_slug)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
    agent, _version = found
    token = issue_visitor_token(agent.org_id, agent.id)
    return VisitorTokenOut(token=token, agent_name=agent.name)


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(principal: VisitorDep, session: SessionDep) -> ConversationOut:
    agent = await session.get(Agent, principal.agent_id)
    if agent is None or agent.org_id != principal.org_id or agent.live_version_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
    conversation = await start_conversation(session, principal, agent.live_version_id)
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
    out = []
    for message in await list_messages(session, conversation):
        cited = await describe_refs(session, principal.org_id, message.citations)
        out.append(
            MessageOut(
                role=message.role,
                content=message.content,
                citations=_citations(cited),
                intent=message.intent,
                grounding=message.grounding,
                requests_consent=message.requests_consent,
            )
        )
    return out


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID,
    body: SendMessageIn,
    principal: VisitorDep,
    runtime: RuntimeDep,
    session: SessionDep,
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

    reply = result.reply
    cited = await describe_refs(session, principal.org_id, reply.citations)
    return TurnOut(
        turn_id=result.turn_id,
        status=result.status,
        reply=MessageOut(
            role="assistant",
            content=reply.message,
            citations=_citations(cited),
            intent=reply.intent,
            grounding=reply.grounding.value,
            requests_consent=reply.requests_consent,
        ),
    )
