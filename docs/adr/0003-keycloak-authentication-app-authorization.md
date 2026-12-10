# ADR 3: Keycloak authenticates staff; the app authorizes and isolates Orgs

Status: accepted (slice 2). Numbered after the plan's ADR list; ADRs 1, 2 and 4 to 9 arrive with the final documentation.

## Context

Admins, Analysts and Service Identities need to sign in, and each belongs to exactly one Org. Visitors are anonymous and must never need an account. The app must not store passwords, and any request for another Org's data must look like the data does not exist.

## Decision

**Keycloak handles authentication only.** It holds the users, passwords and service-client secrets. The API checks the token and decides everything else: which Org the caller is in, what they may do, and which rows they can see.

**The realm is a file, imported at startup.** `deploy/keycloak/realm.json` is mounted into the Keycloak container and loaded with `start-dev --import-realm`. It defines:

- the `founding` realm with three realm roles: `admin`, `analyst` and `service`;
- per Org, one Admin, one Analyst and one confidential service client whose service account holds the `service` role;
- a public `founding-web` client for the browser, which only allows Authorization Code with PKCE (S256). Password grant and implicit flow are off;
- on every client, two token mappers: an audience mapper that adds `aud: founding-api`, and a user-attribute mapper that copies the user's `org_id` attribute into an `org_id` claim. Service accounts carry the same attribute, so one mechanism covers people and services.

The file holds no secret values. Passwords and client secrets are `${ENV}` placeholders that Keycloak fills from `.env` at import. The Org UUIDs in the realm match `content/orgs.yaml`, which `founding seed` uses to create the Orgs with those ids. `tests/unit/test_realm.py` fails if the two drift, if a client loses a mapper, or if a literal secret is committed.

We chose a file import over configuring Keycloak with a script or Terraform because it has the fewest moving parts: one JSON file, reviewed in git, applied on every start of a fresh container. The cost is that changes to an existing realm are not applied, since import skips a realm that already exists. That is acceptable while Keycloak runs in dev mode with its own throwaway storage.

**Tokens are verified with PyJWT.** PyJWT was already a dependency for Visitor tokens. `PyJWKClient` fetches and caches the signing keys. `StaffTokenVerifier` (`core/identity.py`) accepts only RS256, and requires `exp`, `iat`, `iss`, `aud`, `sub` and `org_id`. The issuer must be the public one and the audience must be `founding-api`. The verifier takes a key-lookup function, so tests sign tokens with a local RSA key and `make check` never needs a running Keycloak.

**One public issuer, one internal key URL.** The browser reaches Keycloak at `localhost:8080`, and the API container reaches it at `keycloak:8080`. Keycloak runs with `KC_HOSTNAME=http://localhost:8080`, so every token has the issuer `http://localhost:8080/realms/founding`, whichever URL issued it. `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true` lets the API fetch keys from `OIDC_JWKS_URL=http://keycloak:8080/.../certs` over the compose network. The API checks the issuer against `OIDC_ISSUER`, which is the browser's URL.

**The web app uses oidc-client-ts.** The SPA reads the issuer and client id from `GET /public/auth-config`, so one image works with any Keycloak URL. It then runs the Authorization Code + PKCE flow and keeps the tokens in `sessionStorage`. We considered a backend-for-frontend, where the API runs the code flow and holds the tokens behind an HttpOnly cookie. It keeps tokens out of JavaScript, but it needs server sessions, CSRF protection and a callback route. For an internal admin console with short-lived (5-minute) access tokens, the SPA flow is the smaller, standard choice. If the console ever handles untrusted content that could run script, moving to a BFF is the upgrade path.

**Authorization lives in the app.**

- `core.identity.PERMISSIONS` maps each principal kind to permissions: Admin has all of them, Analyst has `view`, and Service has `view`, `ingest_knowledge` and `run_evals`. A Visitor has none on `/org`.
- Routers state what they need with `require("<permission>")`. A missing permission returns 403.
- A token with several roles counts as the most privileged one (`admin` > `service` > `analyst`). A token with no founding role gets 403.
- Only a Keycloak administrator can change a user's `org_id`: the realm's user profile grants edit rights on it to `admin` only, and users cannot add unmanaged attributes. `tests/unit/test_realm.py` pins both, plus brute-force protection on logins.
- Every tenant table except `orgs` inherits `OrgScoped`, which adds an `org_id` column. `get_in_org` looks a row up by id and Org together, so a row in another Org is simply not found (404). `tests/unit/test_org_scoping.py` fails if a new table lacks `org_id`.

**Visitors are unchanged.** They keep API-signed HS256 tokens with their own audience, scoped to one Org and Agent. A staff token is rejected on `/public` and a Visitor token on `/org`. Inside its Org, a Visitor token for one Agent used on another Agent's Conversation gets 403. Another Visitor's Conversation, and any other Org's, stays 404. The 403 tells the caller that the Conversation id exists in this Org; ids are random UUIDs, so that reveals nothing an attacker can enumerate.

## Consequences

- Keycloak runs in dev mode with in-container storage. Users created in its console are lost when the container is recreated, and the realm file is the source of truth. A production deployment would run `start` with a database, TLS and a real hostname. App code would not change.
- The Org UUIDs are fixed. A database seeded before slice 2 has a random Fluxgate id, so `founding seed` stops with a message to reset the volume (`docker compose down -v`) rather than mint tokens for an Org that does not match.
- Keycloak is the largest container: 666–842 MiB idle across three runs (`docker stats`), because its JVM heap is not capped. Capping it with `JAVA_OPTS_KC_HEAP` is the lever if memory is tight.
- Single sign-on and identity-provider federation are Keycloak configuration, with no app changes, as long as the federated user ends up with an `org_id` attribute and a role.
