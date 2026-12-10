from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from founding.core.identity import StaffTokenVerifier

ISSUER = "http://idp.test/realms/founding"
AUDIENCE = "founding-api"
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def local_verifier() -> StaffTokenVerifier:
    public_key = SIGNING_KEY.public_key()
    return StaffTokenVerifier(ISSUER, AUDIENCE, lambda _token: public_key)


def staff_claims(roles: list[str], org: UUID, **overrides: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "org_id": str(org),
        "realm_access": {"roles": roles},
        "preferred_username": "-".join(roles) or "nobody",
    }
    claims.update(overrides)
    return {key: value for key, value in claims.items() if value is not None}


def staff_token(roles: str | list[str], org: UUID, **overrides: Any) -> str:
    role_list = [roles] if isinstance(roles, str) else roles
    return jwt.encode(staff_claims(role_list, org, **overrides), SIGNING_KEY, "RS256")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
