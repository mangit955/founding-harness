from datetime import UTC, datetime, timedelta
from typing import Literal, get_args
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, OrgScoped, TimestampMixin, get_in_org
from founding.harness.catalog import SandboxRecords
from founding.harness.conversations import LIVE_SCOPE, Conversation
from founding.harness.monitoring import ReleaseWindow, in_window, live_conversations_of

NextAction = Literal["book_demo", "send_pricing", "route_to_support", "nurture"]
CommercialIntent = Literal["low", "medium", "high"]
EscalationStatus = Literal["open", "resolved"]
RequirementField = Literal[
    "name",
    "company",
    "designation",
    "industry",
    "product_interest",
    "business_problem",
    "existing_systems",
    "timeline",
]
REQUIREMENT_FIELDS: tuple[RequirementField, ...] = get_args(RequirementField)
REQUIREMENTS_KEY = "requirements"
RECENT_ROWS = 100


class Lead(OrgScoped, TimestampMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (UniqueConstraint("org_id", "scope", "email"),)

    scope: Mapped[str] = mapped_column(String(64))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    designation: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    product_interest: Mapped[str | None] = mapped_column(Text)
    business_problem: Mapped[str | None] = mapped_column(Text)
    existing_systems: Mapped[str | None] = mapped_column(Text)
    timeline: Mapped[str | None] = mapped_column(Text)
    commercial_intent: Mapped[CommercialIntent | None] = mapped_column(String(16))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consent_text: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    next_action: Mapped[NextAction | None] = mapped_column(String(32))
    next_action_note: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    summarized_revision: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Escalation(OrgScoped, TimestampMixin, Base):
    __tablename__ = "escalations"

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    turn_id: Mapped[UUID] = mapped_column(ForeignKey("turns.id", ondelete="CASCADE"), unique=True)
    scope: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[EscalationStatus] = mapped_column(String(16), default="open")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(200))


def stated_requirements(conversation: Conversation) -> dict[RequirementField, str]:
    recorded = conversation.state.get(REQUIREMENTS_KEY, {})
    return {
        field: str(recorded[field]["value"]) for field in REQUIREMENT_FIELDS if field in recorded
    }


async def upsert_lead(session: AsyncSession, conversation: Conversation) -> tuple[UUID, int]:
    assert conversation.consent_email is not None and conversation.consent_at is not None
    assert conversation.consent_text is not None
    requirements = stated_requirements(conversation)
    values: dict[str, object] = {
        "org_id": conversation.org_id,
        "scope": conversation.scope,
        "conversation_id": conversation.id,
        "email": conversation.consent_email,
        "consent_at": conversation.consent_at,
        "consent_text": conversation.consent_text,
        "revision": 1,
        **{field: requirements.get(field) for field in REQUIREMENT_FIELDS},
    }
    insert_lead = insert(Lead).values(**values)
    excluded = insert_lead.excluded
    merged = {
        field: func.coalesce(excluded[field], Lead.__table__.c[field])
        for field in REQUIREMENT_FIELDS
    }
    statement = insert_lead.on_conflict_do_update(
        index_elements=["org_id", "scope", "email"],
        set_={
            **merged,
            "conversation_id": excluded.conversation_id,
            "consent_at": excluded.consent_at,
            "consent_text": excluded.consent_text,
            "revision": Lead.__table__.c.revision + 1,
            "updated_at": func.now(),
        },
    ).returning(Lead.id, Lead.revision)
    row = (await session.execute(statement)).one()
    return row.id, row.revision


async def record_escalation(
    session: AsyncSession, conversation: Conversation, turn_id: UUID, reason: str
) -> bool:
    statement = (
        insert(Escalation)
        .values(
            org_id=conversation.org_id,
            conversation_id=conversation.id,
            turn_id=turn_id,
            scope=conversation.scope,
            reason=reason,
        )
        .on_conflict_do_nothing(index_elements=["turn_id"])
        .returning(Escalation.id)
    )
    return (await session.execute(statement)).scalar() is not None


async def list_leads(session: AsyncSession, org_id: UUID) -> list[Lead]:
    return list(
        await session.scalars(
            select(Lead)
            .where(Lead.org_id == org_id, Lead.scope == LIVE_SCOPE)
            .order_by(Lead.updated_at.desc())
            .limit(RECENT_ROWS)
        )
    )


async def leads_for_conversation(session: AsyncSession, conversation: Conversation) -> list[Lead]:
    return list(
        await session.scalars(
            select(Lead).where(
                Lead.org_id == conversation.org_id, Lead.conversation_id == conversation.id
            )
        )
    )


async def list_escalations(
    session: AsyncSession, org_id: UUID, conversation_id: UUID | None = None
) -> list[Escalation]:
    query = select(Escalation).where(Escalation.org_id == org_id, Escalation.scope == LIVE_SCOPE)
    if conversation_id is not None:
        query = query.where(Escalation.conversation_id == conversation_id)
    return list(
        await session.scalars(query.order_by(Escalation.created_at.desc()).limit(RECENT_ROWS))
    )


async def resolve_escalation(
    session: AsyncSession, org_id: UUID, escalation_id: UUID, resolved_by: str
) -> Escalation:
    escalation = await get_in_org(session, Escalation, org_id, escalation_id)
    if escalation.status == "open":
        escalation.status = "resolved"
        escalation.resolved_at = datetime.now(UTC)
        escalation.resolved_by = resolved_by
    return escalation


async def unsummarized_leads(
    session: AsyncSession, quiet_for: timedelta, give_up_after: timedelta
) -> list[tuple[UUID, UUID]]:
    now = func.now()
    rows = await session.execute(
        select(Lead.org_id, Lead.id).where(
            Lead.summarized_revision.is_distinct_from(Lead.revision),
            Lead.updated_at < now - quiet_for,
            Lead.updated_at > now - give_up_after,
        )
    )
    return [(org_id, lead_id) for org_id, lead_id in rows]


async def sandbox_leads(session: AsyncSession, org_id: UUID, scope: str) -> SandboxRecords:
    leads = await session.scalars(select(Lead).where(Lead.org_id == org_id, Lead.scope == scope))
    return [
        {"email": lead.email, **{field: getattr(lead, field) for field in REQUIREMENT_FIELDS}}
        for lead in leads
    ]


async def sandbox_escalations(session: AsyncSession, org_id: UUID, scope: str) -> SandboxRecords:
    rows = await session.scalars(
        select(Escalation).where(Escalation.org_id == org_id, Escalation.scope == scope)
    )
    return [{"reason": row.reason, "status": row.status} for row in rows]


async def release_counts(
    session: AsyncSession, org_id: UUID, window: ReleaseWindow
) -> tuple[int, int]:
    version_id = window.release.version_id
    leads = await session.scalar(
        select(func.count())
        .select_from(Lead)
        .join(Conversation, Conversation.id == Lead.conversation_id)
        .where(
            Lead.org_id == org_id,
            Lead.scope == LIVE_SCOPE,
            live_conversations_of(org_id, version_id),
            in_window(Lead.created_at, window.starts_at, window.ends_at),
        )
    )
    escalations = await session.scalar(
        select(func.count())
        .select_from(Escalation)
        .join(Conversation, Conversation.id == Escalation.conversation_id)
        .where(
            Escalation.org_id == org_id,
            Escalation.scope == LIVE_SCOPE,
            live_conversations_of(org_id, version_id),
            in_window(Escalation.created_at, window.starts_at, window.ends_at),
        )
    )
    return leads or 0, escalations or 0
