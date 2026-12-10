from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from founding.api.deps import SessionDep, ViewerDep, require
from founding.apps.sdr.leads import (
    CommercialIntent,
    EscalationStatus,
    Lead,
    NextAction,
    list_escalations,
    list_leads,
    resolve_escalation,
)
from founding.core.db import get_in_org
from founding.core.identity import Principal

router = APIRouter(prefix="/org", tags=["sdr"])

EscalationHandlerDep = Annotated[Principal, Depends(require("handle_escalations"))]


class FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LeadSummaryOut(FromRow):
    id: UUID
    email: str
    name: str | None
    company: str | None
    commercial_intent: CommercialIntent | None
    next_action: NextAction | None
    conversation_id: UUID | None
    updated_at: datetime


class LeadOut(LeadSummaryOut):
    designation: str | None
    industry: str | None
    product_interest: str | None
    business_problem: str | None
    existing_systems: str | None
    timeline: str | None
    consent_at: datetime
    consent_text: str
    summary: str | None
    next_action_note: str | None
    revision: int
    summarized_revision: int | None
    created_at: datetime


class EscalationOut(FromRow):
    id: UUID
    conversation_id: UUID
    reason: str
    status: EscalationStatus
    created_at: datetime
    resolved_at: datetime | None
    resolved_by: str | None


@router.get("/leads")
async def get_leads(principal: ViewerDep, session: SessionDep) -> list[LeadSummaryOut]:
    return [
        LeadSummaryOut.model_validate(lead) for lead in await list_leads(session, principal.org_id)
    ]


@router.get("/leads/{lead_id}")
async def get_lead(lead_id: UUID, principal: ViewerDep, session: SessionDep) -> LeadOut:
    return LeadOut.model_validate(await get_in_org(session, Lead, principal.org_id, lead_id))


@router.get("/escalations")
async def get_escalations(principal: ViewerDep, session: SessionDep) -> list[EscalationOut]:
    return [
        EscalationOut.model_validate(e) for e in await list_escalations(session, principal.org_id)
    ]


@router.post("/escalations/{escalation_id}/resolve")
async def resolve(
    escalation_id: UUID, principal: EscalationHandlerDep, session: SessionDep
) -> EscalationOut:
    escalation = await resolve_escalation(session, principal.org_id, escalation_id, principal.name)
    await session.commit()
    return EscalationOut.model_validate(escalation)
