import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
import yaml

from founding.core.identity import StaffKind

REPO_ROOT = Path(__file__).resolve().parents[3]
REALM: dict[str, Any] = json.loads((REPO_ROOT / "deploy/keycloak/realm.json").read_text())
SEED_ORGS: list[dict[str, str]] = yaml.safe_load((REPO_ROOT / "content/orgs.yaml").read_text())
ENV_PLACEHOLDER = re.compile(r"^\$\{[A-Z][A-Z0-9_]*\}$")


def _clients() -> dict[str, dict[str, Any]]:
    return {client["clientId"]: client for client in REALM["clients"]}


def _org_of(user: dict[str, Any]) -> str:
    values: list[str] = user["attributes"]["org_id"]
    assert len(values) == 1
    return values[0]


def test_realm_roles_are_exactly_the_staff_kinds() -> None:
    names = {role["name"] for role in REALM["roles"]["realm"]}
    assert names == set(get_args(StaffKind))


@pytest.mark.parametrize("org", SEED_ORGS, ids=lambda org: org["slug"])
def test_each_seeded_org_has_an_admin_an_analyst_and_a_service_identity(
    org: dict[str, str],
) -> None:
    roles = sorted(
        role
        for user in REALM["users"]
        if _org_of(user) == str(org["id"])
        for role in user["realmRoles"]
    )
    assert roles == ["admin", "analyst", "service"]
    service_user = next(
        user
        for user in REALM["users"]
        if user.get("serviceAccountClientId") == f"{org['slug']}-service"
    )
    assert _org_of(service_user) == str(org["id"])


def test_every_keycloak_org_id_is_a_seeded_org() -> None:
    seeded = {str(org["id"]) for org in SEED_ORGS}
    assert {_org_of(user) for user in REALM["users"]} == seeded


@pytest.mark.parametrize("client_id", list(_clients()))
def test_every_client_puts_the_api_audience_and_org_in_its_tokens(client_id: str) -> None:
    mappers = {m["protocolMapper"]: m["config"] for m in _clients()[client_id]["protocolMappers"]}
    audience = mappers["oidc-audience-mapper"]
    org = mappers["oidc-usermodel-attribute-mapper"]
    assert (audience["included.custom.audience"], audience["access.token.claim"]) == (
        "founding-api",
        "true",
    )
    assert (org["user.attribute"], org["claim.name"], org["access.token.claim"]) == (
        "org_id",
        "org_id",
        "true",
    )


def test_the_web_client_uses_code_flow_with_pkce_only() -> None:
    web = _clients()["founding-web"]
    assert web["publicClient"] and web["standardFlowEnabled"]
    assert not web["directAccessGrantsEnabled"] and not web["implicitFlowEnabled"]
    assert web["attributes"]["pkce.code.challenge.method"] == "S256"


def test_service_clients_only_use_client_credentials() -> None:
    services = [c for c in REALM["clients"] if c.get("serviceAccountsEnabled")]
    assert {c["clientId"] for c in services} == {f"{org['slug']}-service" for org in SEED_ORGS}
    for client in services:
        assert not client["publicClient"]
        assert not client["standardFlowEnabled"] and not client["directAccessGrantsEnabled"]


def test_no_secret_value_is_committed() -> None:
    secrets = [c["secret"] for c in REALM["clients"] if "secret" in c]
    passwords = [cred["value"] for u in REALM["users"] for cred in u.get("credentials", [])]
    assert secrets and passwords
    assert all(ENV_PLACEHOLDER.match(value) for value in secrets + passwords)


def _user_profile() -> dict[str, Any]:
    provider = REALM["components"]["org.keycloak.userprofile.UserProfileProvider"][0]
    profile: dict[str, Any] = json.loads(provider["config"]["kc.user.profile.config"][0])
    return profile


def test_only_keycloak_admins_can_change_a_users_org() -> None:
    profile = _user_profile()
    org = next(a for a in profile["attributes"] if a["name"] == "org_id")
    assert org["permissions"]["edit"] == ["admin"]
    assert profile["unmanagedAttributePolicy"] in {"ADMIN_VIEW", "ADMIN_EDIT"}


def test_password_guessing_is_throttled() -> None:
    assert REALM["bruteForceProtected"] is True


def test_staff_sign_in_uses_the_founding_theme_that_compose_mounts() -> None:
    theme = REALM["loginTheme"]
    theme_dir = REPO_ROOT / "deploy/keycloak/themes" / theme / "login"
    assert {"theme.properties", "template.ftl", "login.ftl"} <= {
        p.name for p in theme_dir.iterdir()
    }
    keycloak = yaml.safe_load((REPO_ROOT / "compose.yaml").read_text())["services"]["keycloak"]
    assert (
        f"./deploy/keycloak/themes/{theme}:/opt/keycloak/themes/{theme}:ro" in keycloak["volumes"]
    )
