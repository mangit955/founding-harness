from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from founding.core.identity import (
    AccessDenied,
    IdentityProviderUnavailable,
    InvalidToken,
    Principal,
    StaffTokenVerifier,
)
from tests.staff_tokens import (
    AUDIENCE,
    ISSUER,
    SIGNING_KEY,
    local_verifier,
    staff_claims,
    staff_token,
)

ORG = uuid4()


@pytest.mark.parametrize(
    ("roles", "kind"),
    [
        (["admin"], "admin"),
        (["analyst"], "analyst"),
        (["service"], "service"),
        (["analyst", "admin", "offline_access"], "admin"),
        (["analyst", "service"], "service"),
    ],
)
def test_the_most_privileged_founding_role_becomes_the_principal(
    roles: list[str], kind: str
) -> None:
    principal = local_verifier().verify(staff_token(roles, ORG, preferred_username="ada"))
    assert (principal.kind, principal.org_id, principal.name) == (kind, ORG, "ada")


def test_a_service_token_is_named_after_its_client() -> None:
    token = staff_token("service", ORG, preferred_username=None, azp="fluxgate-service")
    assert local_verifier().verify(token).name == "fluxgate-service"


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "http://keycloak:8080/realms/founding"},
        {"aud": "account"},
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"org_id": None},
        {"org_id": "fluxgate"},
        {"sub": None},
    ],
    ids=["other-issuer", "other-audience", "expired", "no-org", "org-not-a-uuid", "no-subject"],
)
def test_tokens_with_bad_claims_are_invalid(overrides: dict[str, Any]) -> None:
    with pytest.raises(InvalidToken):
        local_verifier().verify(staff_token("admin", ORG, **overrides))


def test_a_token_signed_by_another_key_is_invalid() -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(staff_claims(["admin"], ORG), other, "RS256")
    with pytest.raises(InvalidToken):
        local_verifier().verify(token)


@pytest.mark.parametrize("algorithm", ["HS256", "none"])
def test_only_rs256_is_accepted(algorithm: str) -> None:
    key = None if algorithm == "none" else "a-shared-secret-of-thirty-two-chars!"
    token = jwt.encode(staff_claims(["admin"], ORG), key, algorithm)  # type: ignore[arg-type]
    with pytest.raises(InvalidToken):
        local_verifier().verify(token)


def test_a_visitor_token_is_not_a_staff_token() -> None:
    from founding.core.identity import issue_visitor_token

    with pytest.raises(InvalidToken):
        local_verifier().verify(issue_visitor_token(ORG, uuid4()))


@pytest.mark.parametrize("realm_access", [None, "admin", ["admin"], {"roles": "admin"}])
def test_a_malformed_role_claim_is_denied(realm_access: object) -> None:
    token = staff_token("admin", ORG, realm_access=realm_access)
    with pytest.raises(AccessDenied):
        local_verifier().verify(token)


def test_a_valid_token_without_a_founding_role_is_denied() -> None:
    with pytest.raises(AccessDenied):
        local_verifier().verify(staff_token(["offline_access"], ORG))


def test_an_unreachable_key_endpoint_is_reported_as_unavailable() -> None:
    def unreachable(_token: str) -> Any:
        raise jwt.PyJWKClientConnectionError("connection refused")

    verifier = StaffTokenVerifier(ISSUER, AUDIENCE, unreachable)
    with pytest.raises(IdentityProviderUnavailable):
        verifier.verify(staff_token("admin", ORG))


def test_the_key_lookup_gets_the_token_so_it_can_pick_the_key_by_kid() -> None:
    seen: list[str] = []

    def lookup(token: str) -> Any:
        seen.append(jwt.get_unverified_header(token)["kid"])
        return SIGNING_KEY.public_key()

    token = jwt.encode(staff_claims(["admin"], ORG), SIGNING_KEY, "RS256", headers={"kid": "k1"})
    StaffTokenVerifier(ISSUER, AUDIENCE, lookup).verify(token)
    assert seen == ["k1"]


@pytest.mark.parametrize(
    ("kind", "allowed"),
    [
        ("admin", {"view", "edit_agents", "release_agents", "ingest_knowledge", "run_evals"}),
        ("analyst", {"view"}),
        ("service", {"view", "ingest_knowledge", "run_evals"}),
        ("visitor", set()),
    ],
)
def test_permission_matrix(kind: Any, allowed: set[str]) -> None:
    principal = Principal(kind=kind, org_id=ORG, subject="s")
    every = {"view", "edit_agents", "release_agents", "ingest_knowledge", "run_evals"}
    assert {p for p in every if principal.can(p)} == allowed  # type: ignore[arg-type]
