from datetime import UTC, datetime
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.identity import Principal
from founding.harness.context import ConsentStatus
from founding.harness.conversations import Conversation, Message, get_own_conversation

CONSENT_TEXT = (
    "I agree that this company may store my email address and what I shared in this chat, "
    "and contact me about my enquiry."
)

ConsentDecision = ConsentStatus


class InvalidEmail(ValueError):
    pass


class ConsentNotRequested(Exception):
    pass


class ConsentAlreadyGiven(Exception):
    pass


def normalize_email(raw: str) -> str:
    try:
        return validate_email(raw.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as error:
        raise InvalidEmail(str(error)) from error


async def consent_was_requested(session: AsyncSession, conversation: Conversation) -> bool:
    asked = await session.scalar(
        select(
            exists().where(
                Message.org_id == conversation.org_id,
                Message.conversation_id == conversation.id,
                Message.role == "assistant",
                Message.requests_consent.is_(True),
            )
        )
    )
    return bool(asked)


async def record_consent(
    session: AsyncSession,
    principal: Principal,
    conversation_id: UUID,
    decision: ConsentDecision,
    email: str | None,
) -> Conversation:
    conversation = await get_own_conversation(session, principal, conversation_id, lock=True)
    if not await consent_was_requested(session, conversation):
        raise ConsentNotRequested("the assistant has not asked for consent in this conversation")
    if decision == "declined":
        if conversation.consent_status == "given":
            raise ConsentAlreadyGiven("consent was already given in this conversation")
        conversation.consent_status = "declined"
        conversation.consent_at = datetime.now(UTC)
        conversation.consent_text = None
        conversation.consent_email = None
        return conversation
    if email is None:
        raise InvalidEmail("an email address is required to give consent")
    conversation.consent_email = normalize_email(email)
    conversation.consent_status = "given"
    conversation.consent_at = datetime.now(UTC)
    conversation.consent_text = CONSENT_TEXT
    return conversation
