# Founding Harness

A lightweight, reusable foundation for AI applications, demonstrated with a support & sales-development agent for a fictional startup (Fluxgate) and an employee knowledge agent on the same runtime.

> Work in progress. Full documentation, architecture diagram and evaluation results land with the final release.

## Quickstart

Requirements: Docker with Compose v2.

```bash
cp .env.example .env
docker compose up -d --build --wait
curl localhost:8000/readyz   # {"status":"ok"}
```

Then open the Fluxgate assistant at http://localhost:8000/chat/fluxgate/sdr (set `OPENROUTER_API_KEY` in `.env` for real replies).

Staff sign in at http://localhost:8000/admin through Keycloak (http://localhost:8080). The realm in [`deploy/keycloak/realm.json`](deploy/keycloak/realm.json) seeds two Orgs, Fluxgate and Quillstone, each with:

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

Upgrading a stack that was started before identity existed: the seeded Org ids are now fixed so Keycloak tokens can name them, and `founding seed` stops if Fluxgate already exists with another id. Reset the local data once with `docker compose down -v`.

## Development

Requirements: [uv](https://docs.astral.sh/uv/), Docker, Node 24.

```bash
docker compose up -d postgres --wait
make check    # backend: lint, types, layer rules, tests — the same checks CI runs
make web      # web: comment check, type check and build into web/dist, which the API serves
make web-dev  # web dev server on :5173 with hot reload; API calls go to :8000
```

Domain vocabulary is defined in [CONTEXT.md](CONTEXT.md).

### Configuration

`.env` (copied from `.env.example`, never committed) holds:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Used by the CLI and tests outside Docker. Compose sets its own value for containers. |
| `OPENROUTER_API_KEY` | Chat inference ([get a key](https://openrouter.ai/settings/keys)). Without it, chat replies with a fallback message and the Turn is recorded as failed (`inference_not_configured`). |
| `VISITOR_TOKEN_SECRET` | Signs Visitor tokens. Any long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Required when `ENVIRONMENT=production`. |
| `OIDC_ISSUER` | Issuer of staff tokens as the browser sees it. The API container fetches signing keys over the compose network (`OIDC_JWKS_URL`, set in `compose.yaml`). |
| `KEYCLOAK_ADMIN_PASSWORD` | Keycloak's own console (`admin` at http://localhost:8080). |
| `FOUNDING_DEMO_PASSWORD` | Password of the seeded Admin and Analyst accounts. Keycloak reads it at realm import; no app code reads it. |
| `FLUXGATE_SERVICE_SECRET`, `QUILLSTONE_SERVICE_SECRET` | Client secrets of the two Service Identities. Keycloak reads them at realm import; no app code reads them. |

Replace every `change-me` value before exposing the stack beyond your machine.

### Identity

Keycloak authenticates; the API authorizes. Tokens carry a role (`admin`, `analyst`, `service`) and an `org_id` claim, and every query is filtered by the caller's Org, so another Org's data answers 404 and a missing permission answers 403. Visitors never touch Keycloak: the API signs their tokens itself. The reasoning is in [ADR 3](docs/adr/0003-keycloak-authentication-app-authorization.md).

### SDR journey and background jobs

The Fluxgate Assistant answers from the docs with citations. When a Visitor asks for a demo, it is told to ask up to two qualifying questions (current systems and timeline) before requesting consent; with `gemini-2.5-flash-lite` it sometimes skips straight to the consent request. The chat shows a consent card that collects the email. Only after that click can `save_lead` store a Lead. The model never sees the email, and nothing it says can create a Lead without the stored click ([ADR 5](docs/adr/0005-consent-is-a-stored-ui-action.md)). If the Visitor declines, support carries on and nothing is saved.

Once a Lead is saved, the `worker` service writes its summary, commercial intent and next action (`book_demo`, `send_pricing`, `route_to_support` or `nurture`) in a Procrastinate job on the same Postgres ([ADR 2](docs/adr/0002-postgres-job-queue.md)). Admins and Analysts review Conversations, Leads and Escalations in `/admin`. Only Admins can resolve an Escalation.

Measured on the compose stack with `google/gemini-2.5-flash-lite` on 2026-12-10, across 5 full journeys (question, demo request, qualifying answer, consent, confirmation):
- 20 of 20 Turns completed, at 3.1 s p50 and 5.3 s p95, with 2.7 model requests per Turn on average (server-side `latency_ms` and `requests` from the `turns` table for those 20 Turns).
- 5 of 5 Leads were saved and summarized.
- Summary jobs (22 runs) started within 10 ms of being queued and ran for 1.35 s at p50.

### Footprint

Measured with `docker stats` on Docker 29.8 (macOS, 8 GB VM), idle, across four runs of the stack on 2026-12-10: Keycloak 666–842 MiB (its JVM heap is not capped, so it varies by run), API 246–253 MiB, Postgres 33–52 MiB.

### No comments in code

Code, tests, config and migrations carry no comments or docstrings; names, types and tests carry the meaning instead. CI enforces it: [`backend/tests/unit/test_no_comments.py`](backend/tests/unit/test_no_comments.py) reads Python with the standard `tokenize` and `ast` modules (so a `#` inside a string is not a comment) and checks `#` comments in YAML, TOML, INI, shell, Dockerfile, Makefile, `.env.example` and ignore files, across every git-tracked file outside `web/`; [`web/scripts/check-no-comments.mjs`](web/scripts/check-no-comments.mjs) parses TypeScript with the oxc parser that ships with Vite. Ruff and the TypeScript compiler have no rule that bans comments. Bare directives tools need (`# noqa: S105`, `# type: ignore[arg-type]`, `// @ts-expect-error`) are allowed; prose after them is not. Agent instructions are in [AGENTS.md](AGENTS.md).
