import re
from typing import Annotated

from pydantic import BaseModel, Field
from pydantic_ai import RunContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.apps.sdr.leads import (
    REQUIREMENTS_KEY,
    RequirementField,
    record_escalation,
    sandbox_escalations,
    sandbox_leads,
    upsert_lead,
)
from founding.apps.sdr.summary import defer_summary
from founding.core.identity import PrincipalKind
from founding.core.telemetry import get_logger
from founding.harness.catalog import Catalog, SkillSpec, ToolSpec
from founding.harness.conversations import Conversation, Message
from founding.harness.deps import ToolRefused, TurnDeps

log = get_logger(__name__)

TOOL_PRINCIPALS: frozenset[PrincipalKind] = frozenset({"visitor", "admin", "service"})
MIN_QUOTE_CHARS = 3
_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"[^\W_]{3,}")


NOT_THE_VISITORS_WORDS = (
    "Not recorded: {fields}, because the quote is not the Visitor's own words stating that "
    "value. Record only facts the Visitor wrote, never facts from documents; do not retry."
)


class StatedFact(BaseModel):
    field: RequirementField
    value: str = Field(min_length=1, max_length=300, description="The fact, briefly")
    quote: str = Field(
        min_length=MIN_QUOTE_CHARS,
        max_length=300,
        description="The Visitor's own words that state this fact, copied exactly from a message",
    )


def _plain(text: str) -> str:
    return _SPACE.sub(" ", text).strip().casefold()


def quote_supports_value(quote: str, value: str) -> bool:
    value_words = set(_WORD.findall(_plain(value)))
    if not value_words:
        return _plain(value) in _plain(quote)
    return bool(value_words & set(_WORD.findall(_plain(quote))))


async def _own_conversation(session: AsyncSession, deps: TurnDeps) -> Conversation:
    conversation = await session.scalar(
        select(Conversation)
        .where(Conversation.id == deps.conversation_id, Conversation.org_id == deps.org_id)
        .with_for_update()
    )
    if conversation is None:
        raise ToolRefused("This conversation no longer exists.")
    return conversation


async def _visitor_words(session: AsyncSession, conversation: Conversation) -> str:
    texts = await session.scalars(
        select(Message.content).where(
            Message.org_id == conversation.org_id,
            Message.conversation_id == conversation.id,
            Message.role == "user",
        )
    )
    return "\n".join(_plain(text) for text in texts)


async def record_requirements(
    ctx: RunContext[TurnDeps],
    facts: Annotated[
        list[StatedFact],
        Field(min_length=1, max_length=8, description="Facts the Visitor stated in this chat"),
    ],
) -> str:
    async with ctx.deps.sessions() as session:
        conversation = await _own_conversation(session, ctx.deps)
        said = await _visitor_words(session, conversation)
        recorded = dict(conversation.state.get(REQUIREMENTS_KEY, {}))
        kept: list[str] = []
        rejected: list[str] = []
        for fact in facts:
            if _plain(fact.quote) in said and quote_supports_value(fact.quote, fact.value):
                recorded[fact.field] = {"value": fact.value, "quote": fact.quote}
                kept.append(fact.field)
            else:
                rejected.append(fact.field)
        if not kept:
            raise ToolRefused(NOT_THE_VISITORS_WORDS.format(fields=", ".join(rejected)))
        conversation.state = {**conversation.state, REQUIREMENTS_KEY: recorded}
        await session.commit()
    result = f"Recorded: {', '.join(kept)}."
    if rejected:
        result += " " + NOT_THE_VISITORS_WORDS.format(fields=", ".join(rejected))
    return result


async def save_lead(ctx: RunContext[TurnDeps]) -> str:
    deps = ctx.deps
    async with deps.sessions() as session:
        conversation = await _own_conversation(session, deps)
        if conversation.consent_status == "declined":
            raise ToolRefused(
                "The Visitor declined to be contacted, so no lead is saved and nobody will "
                "follow up. Never say that anyone will contact them; answer their latest message."
            )
        if conversation.consent_status != "given" or conversation.consent_email is None:
            raise ToolRefused(
                "The Visitor has not used the consent form, so no lead is saved and nobody will "
                "follow up. Agreeing in a chat message is not consent. Never say that anyone will "
                "contact them. Reply with requests_consent = true and ask them to share their "
                "email in the consent form shown in the chat.",
                needs_consent=True,
            )
        lead_id, revision = await upsert_lead(session, conversation)
        await session.commit()
    try:
        await defer_summary(deps.jobs, deps.org_id, lead_id)
    except Exception:
        log.exception("summary_defer_failed", lead_id=str(lead_id), revision=revision)
    return "Saved. Tell the Visitor a solutions engineer will follow up by email."


async def escalate_to_human(
    ctx: RunContext[TurnDeps],
    reason: Annotated[
        str, Field(min_length=1, max_length=500, description="Why a person is needed, briefly")
    ],
) -> str:
    async with ctx.deps.sessions() as session:
        conversation = await _own_conversation(session, ctx.deps)
        created = await record_escalation(session, conversation, ctx.deps.turn_id, reason)
        await session.commit()
    if not created:
        return "Already escalated in this turn. A teammate will review this conversation."
    return "Escalated. Tell the Visitor a teammate will review this conversation."


LEAD_QUALIFICATION = SkillSpec(
    id="lead_qualification",
    guidance=(
        "Help first, and never ask for contact details when the Visitor only wants support.\n"
        "When the Visitor's latest message states new facts about themselves or their needs "
        "(name, company, role, industry, product interest, business problem, existing systems, "
        "timeline), call record_requirements once with all of them, each with the Visitor's exact "
        "words as the quote. Skip facts already in the conversation state. Never record guesses.\n"
        "When the Visitor asks for a demo, a quote or to talk to sales:\n"
        "1. If you don't yet know their current systems and their timeline, ask about one of "
        "them in a short question. Ask at most two such questions in the whole conversation, "
        "and skip anything they already told you. A reply that asks a question has "
        "requests_consent = false.\n"
        "2. When the Visitor has answered your question, or you already know both, reply with "
        "requests_consent = true and no document search, and ask in one sentence whether a "
        "solutions engineer may follow up by email. The chat shows a consent form that collects "
        "the email, so never ask the Visitor to type their email.\n"
        "If the Visitor agrees in a chat message, that is not consent yet: reply with "
        "requests_consent = true and ask them to share their email in the consent form, and do "
        "not say anyone will contact them.\n"
        "Call save_lead only when the conversation state says consent was given; then confirm "
        "that a solutions engineer will be in touch. When consent was declined, never call "
        "save_lead, never say anyone will contact them, do not ask again, and keep helping exactly "
        "as before: search the documents and answer the Visitor's latest message with citations."
    ),
    required_tools=("record_requirements", "save_lead"),
)

ESCALATION = SkillSpec(
    id="escalation",
    guidance=(
        "Call escalate_to_human when the Visitor asks for a person, or has a problem with their "
        "own account, invoice or setup that the documents cannot resolve. Give a short reason, "
        "then tell them a teammate will review the conversation."
    ),
    required_tools=("escalate_to_human",),
)


def register_sdr(catalog: Catalog) -> None:
    catalog.add_tool(
        ToolSpec(
            id="record_requirements",
            function=record_requirements,
            description="Record facts the Visitor stated about their needs, with their own words.",
            side_effect=True,
            allowed_principals=TOOL_PRINCIPALS,
        )
    )
    catalog.add_tool(
        ToolSpec(
            id="save_lead",
            function=save_lead,
            description=(
                "Save the Visitor as a lead for sales follow-up. Works only after the Visitor "
                "has given consent through the consent form."
            ),
            side_effect=True,
            allowed_principals=TOOL_PRINCIPALS,
        )
    )
    catalog.add_tool(
        ToolSpec(
            id="escalate_to_human",
            function=escalate_to_human,
            description="Ask a human teammate to review this conversation.",
            side_effect=True,
            allowed_principals=TOOL_PRINCIPALS,
        )
    )
    catalog.add_skill(LEAD_QUALIFICATION)
    catalog.add_skill(ESCALATION)
    catalog.add_record_reader("leads", sandbox_leads)
    catalog.add_record_reader("escalations", sandbox_escalations)
