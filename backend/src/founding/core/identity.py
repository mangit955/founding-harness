"""Identity: the Org tenant boundary, the Principal making a request, and Visitor tokens.

Admin, Analyst and Service Identity authentication (Keycloak) arrives in slice 2.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, IdMixin, TimestampMixin
from founding.core.settings import get_settings

PrincipalKind = Literal["visitor", "admin", "analyst", "service"]


class Org(IdMixin, TimestampMixin, Base):
    __tablename__ = "orgs"

    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))


@dataclass(frozen=True)
class Principal:
    """Who is making a request. Every permission check starts from this."""

    kind: PrincipalKind
    org_id: UUID
    subject: str  # visitor id, or the Keycloak user / client id
    agent_id: UUID | None = None  # Visitors are limited to one Agent


class InvalidToken(Exception):
    pass


_VISITOR_AUDIENCE = "founding:visitor"


def issue_visitor_token(org_id: UUID, agent_id: UUID) -> tuple[str, str]:
    """Sign a short-lived token that lets one anonymous Visitor chat with one Agent.

    Returns (token, visitor_id). The visitor id is random; it ties Conversations to this Visitor.
    """
    settings = get_settings()
    visitor_id = str(uuid4())
    now = datetime.now(UTC)
    claims = {
        "sub": visitor_id,
        "org": str(org_id),
        "agent": str(agent_id),
        "aud": _VISITOR_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=settings.visitor_token_ttl_minutes),
    }
    token = jwt.encode(claims, settings.visitor_token_secret.get_secret_value(), "HS256")
    return token, visitor_id


def verify_visitor_token(token: str) -> Principal:
    secret = get_settings().visitor_token_secret.get_secret_value()
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], audience=_VISITOR_AUDIENCE)
        return Principal(
            kind="visitor",
            org_id=UUID(claims["org"]),
            agent_id=UUID(claims["agent"]),
            subject=str(claims["sub"]),
        )
    except (jwt.PyJWTError, KeyError, ValueError) as error:
        raise InvalidToken(str(error)) from error
