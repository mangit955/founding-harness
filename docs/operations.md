# Install and operate

Installing, signing in, upgrading, developing and configuring the stack.

## Install

Requirements: Docker with Compose v2 (2.8 GB of images, about 1.3 GB of RAM at idle), and an [OpenRouter key](https://openrouter.ai/settings/keys) for real replies. Nothing else is installed on the host.

```bash
git clone https://github.com/mangit955/founding-harness.git && cd founding-harness
cp .env.example .env              # then set OPENROUTER_API_KEY; replace the change-me values before exposing the stack
docker compose up -d --build --wait
curl localhost:8000/readyz        # {"status":"ok","detail":null}
```

`up` builds one image for `migrate`, `api` and `worker`, starts Postgres and Keycloak, and runs `migrate` once (Alembic migrations, the job-queue schema, then `founding seed`: the two Orgs, the Fluxgate docs and handbook, both Agents and their first published Version) before the API and worker start.

Then:

- Fluxgate's public assistant: http://localhost:8000/chat/fluxgate/sdr
- Fluxgate's employee handbook agent, same UI and endpoint: http://localhost:8000/chat/fluxgate/employee
- Admin: http://localhost:8000/admin, signing in as `fluxgate-admin` with `FOUNDING_DEMO_PASSWORD` from `.env` ([accounts](#accounts))
- An evaluation run: on the Agent's page in `/admin` → **Run evaluation**, or `docker compose exec api founding eval fluxgate sdr`

The Compose project is named `founding`, and the stack uses ports 8000, 8080 and 5432. If another `founding` stack already exists on the machine, stop it, or set `COMPOSE_PROJECT_NAME=founding-2` so this clone gets its own containers and volumes instead of reusing that stack's data.

Without `OPENROUTER_API_KEY`, everything runs, and each Turn answers with a fallback message and is recorded as failed (`inference_not_configured`).

## Accounts

Staff sign in at http://localhost:8000/admin through Keycloak (http://localhost:8080). The realm in [`deploy/keycloak/realm.json`](../deploy/keycloak/realm.json) seeds two Orgs, Fluxgate and Quillstone, each with:

| Account | Kind | Signs in with |
|---|---|---|
| `<org>-admin` | Admin | browser, password `FOUNDING_DEMO_PASSWORD` from `.env` |
| `<org>-analyst` | Analyst (read-only) | browser, password `FOUNDING_DEMO_PASSWORD` from `.env` |
| `<org>-service` | Service Identity | client credentials, secret `<ORG>_SERVICE_SECRET` from `.env` |

A Service Identity gets a token and calls the API like this:

```bash
set -a; . ./.env; set +a
TOKEN=$(curl -s -d grant_type=client_credentials -d client_id=fluxgate-service \
  --data-urlencode client_secret=$FLUXGATE_SERVICE_SECRET \
  localhost:8080/realms/founding/protocol/openid-connect/token | jq -r .access_token)
curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/org/me
```

## Upgrade

```bash
git pull                          # or: git fetch --tags && git checkout vX.Y.Z
docker compose up -d --build --wait
```

`migrate` runs again before the new API and worker start; migrations are forward-only and `founding seed` never publishes over a live Version (see [Releases](features.md#releases-and-evaluations)). To use a released image instead of building, set `FOUNDING_VERSION=vX.Y.Z` and run `docker compose pull migrate api worker && docker compose up -d --no-build --wait`; each [GitHub Release](https://github.com/mangit955/founding-harness/releases) lists the exact commands and carries the eval reports for that tag.

Upgrading a stack that was started before identity existed: the seeded Org ids are now fixed so Keycloak tokens can name them, and `founding seed` stops if Fluxgate already exists with another id. Reset the local data once with `docker compose down -v`.

## Development

Requirements: [uv](https://docs.astral.sh/uv/), Docker, Node 24.

```bash
docker compose up -d postgres --wait
make check    # backend: lint, types, layer rules, tests — the same checks CI runs
make web      # web: comment check, type check and build into web/dist, which the API serves
make web-dev  # web dev server on :5173 with hot reload; API calls go to :8000
```

Domain vocabulary is defined in [CONTEXT.md](../CONTEXT.md).

## Configuration

`.env` (copied from `.env.example`, never committed) holds:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Used by the CLI and tests outside Docker. Compose sets its own value for containers. |
| `OPENROUTER_API_KEY` | Chat inference ([get a key](https://openrouter.ai/settings/keys)). Without it, chat replies with a fallback message and the Turn is recorded as failed (`inference_not_configured`). |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Optional tracing to [Langfuse](https://langfuse.com) (free cloud tier is enough). With either key empty, tracing is off and nothing else changes. |
| `VISITOR_TOKEN_SECRET` | Signs Visitor tokens. Any long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Required when `ENVIRONMENT=production`. |
| `OIDC_ISSUER` | Issuer of staff tokens as the browser sees it. The API container fetches signing keys over the compose network (`OIDC_JWKS_URL`, set in `compose.yaml`). |
| `KEYCLOAK_ADMIN_PASSWORD` | Keycloak's own console (`admin` at http://localhost:8080). |
| `FOUNDING_DEMO_PASSWORD` | Password of the seeded Admin and Analyst accounts. Keycloak reads it at realm import; no app code reads it. |
| `FLUXGATE_SERVICE_SECRET`, `QUILLSTONE_SERVICE_SECRET` | Client secrets of the two Service Identities. Keycloak reads them at realm import; no app code reads them. |

Replace every `change-me` value before exposing the stack beyond your machine.

## Identity

Keycloak authenticates; the API authorizes. Tokens carry a role (`admin`, `analyst`, `service`) and an `org_id` claim, and every query is filtered by the caller's Org, so another Org's data answers 404 and a missing permission answers 403. Visitors never touch Keycloak: the API signs their tokens itself. The reasoning is in [ADR 3](adr/0003-keycloak-authentication-app-authorization.md).
