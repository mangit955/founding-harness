from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args
from uuid import UUID, uuid4

import jwt
from sqlalchemy import String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, IdMixin, NotFound, TimestampMixin
from founding.core.settings import get_settings

StaffKind = Literal["admin", "service", "analyst"]
PrincipalKind = Literal["visitor", StaffKind]
STAFF_KINDS_MOST_PRIVILEGED_FIRST: tuple[StaffKind, ...] = get_args(StaffKind)

Permission = Literal[
    "view", "edit_agents", "release_agents", "ingest_knowledge", "run_evals", "handle_escalations"
]
PERMISSIONS: Mapping[PrincipalKind, frozenset[Permission]] = {
    "visitor": frozenset(),
    "admin": frozenset(get_args(Permission)),
    "analyst": frozenset({"view"}),
    "service": frozenset({"view", "ingest_knowledge", "run_evals"}),
}


class Org(IdMixin, TimestampMixin, Base):
    __tablename__ = "orgs"

    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))


async def find_org(session: AsyncSession, slug: str) -> Org | None:
    return await session.scalar(select(Org).where(Org.slug == slug))


async def get_org(session: AsyncSession, org_id: UUID) -> Org:
    org = await session.get(Org, org_id)
    if org is None:
        raise NotFound("Org")
    return org


class OrgIdMismatch(Exception):
    pass


async def get_or_create_org(
    session: AsyncSession, slug: str, name: str, org_id: UUID | None = None
) -> Org:
    org = await find_org(session, slug)
    if org is None:
        org = Org(id=org_id or uuid4(), slug=slug, name=name)
        session.add(org)
        await session.flush()
    elif org_id is not None and org.id != org_id:
        raise OrgIdMismatch(f"org {slug} exists with id {org.id}, expected {org_id}")
    return org


@dataclass(frozen=True)
class Principal:
    kind: PrincipalKind
    org_id: UUID
    subject: str
    agent_id: UUID | None = None
    name: str = ""

    def can(self, permission: Permission) -> bool:
        return permission in PERMISSIONS[self.kind]


class InvalidToken(Exception):
    pass


class AccessDenied(Exception):
    pass


class IdentityProviderUnavailable(Exception):
    pass


SigningKeyLookup = Callable[[str], Any]
STAFF_TOKEN_ALGORITHMS = ["RS256"]
REQUIRED_STAFF_CLAIMS = ["exp", "iat", "iss", "aud", "sub", "org_id"]


def staff_kind(roles: object) -> StaffKind | None:
    held = set(roles) if isinstance(roles, list) else set()
    return next((kind for kind in STAFF_KINDS_MOST_PRIVILEGED_FIRST if kind in held), None)


@dataclass(frozen=True)
class StaffTokenVerifier:
    issuer: str
    audience: str
    signing_key: SigningKeyLookup

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.signing_key(token),
                algorithms=STAFF_TOKEN_ALGORITHMS,
                issuer=self.issuer,
                audience=self.audience,
                options={"require": REQUIRED_STAFF_CLAIMS},
            )
            org_id = UUID(str(claims["org_id"]))
        except jwt.PyJWKClientConnectionError as error:
            raise IdentityProviderUnavailable(str(error)) from error
        except (jwt.PyJWTError, ValueError) as error:
            raise InvalidToken(str(error)) from error
        realm_access = claims.get("realm_access")
        roles = realm_access.get("roles") if isinstance(realm_access, dict) else None
        kind = staff_kind(roles)
        if kind is None:
            raise AccessDenied("the token carries no Admin, Analyst or Service role")
        name = claims.get("preferred_username") or claims.get("azp") or claims["sub"]
        return Principal(kind=kind, org_id=org_id, subject=str(claims["sub"]), name=str(name))


def jwks_verifier(issuer: str, audience: str, jwks_url: str) -> StaffTokenVerifier:
    client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)
    return StaffTokenVerifier(
        issuer, audience, lambda token: client.get_signing_key_from_jwt(token).key
    )


_VISITOR_AUDIENCE = "founding:visitor"


def issue_visitor_token(org_id: UUID, agent_id: UUID) -> str:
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
    return jwt.encode(claims, settings.visitor_token_secret.get_secret_value(), "HS256")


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
