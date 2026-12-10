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
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Optional tracing to [Langfuse](https://langfuse.com) (free cloud tier is enough). With either key empty, tracing is off and nothing else changes. |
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
- 20 of 20 Turns completed, at 2.6 s p50 and 4.8 s p95, with 2.4 model requests per Turn on average (server-side `latency_ms` and `requests` from the `turns` table for those 20 Turns).
- 5 of 5 Leads were saved and summarized.
- Summary jobs (29 runs) started within 10 ms of being queued and ran for 1.34 s at p50.

### Releases and evaluations

An Agent has one editable Draft and frozen Versions ([ADR 4](docs/adr/0004-a-version-freezes-config-not-knowledge.md)). In `/admin` → the Agent's page, an Admin edits the Draft's instructions and Execution Policy, submits it as a Version, runs its Evaluation, then approves and publishes it. Any Version that was published before can be rolled back to. Each publish and rollback writes one row in the release log with actor and reason.

| Step | Who | Refused (409) when |
|---|---|---|
| Save Draft | Admin | the Draft changed since it was loaded, or the config is invalid |
| Submit as Version | Admin | the config is invalid; an identical config returns the existing Version |
| Run evaluation | Admin, Service Identity | the Agent has no eval dataset |
| Approve | Admin | no finished run, or the latest run failed a Mandatory Case |
| Publish | Admin | not approved, a later run failed a Mandatory Case, or already live |
| Roll back | Admin | that Version was never published, or is already live |

Analysts can read all of it and change none of it (403). Another Org's Versions, runs and releases answer 404.

An Evaluation Run executes the 25 cases in [`content/evals/sdr.yaml`](content/evals/sdr.yaml) on the `worker`. Each case runs against the real model in its own Sandbox (scope `eval:<id>`), so its Conversations, Leads and Escalations never appear in live lists or monitoring. Cases can inject a provider error, a retrieval error or a poisoned chunk. 13 cases are Mandatory and block approval when they fail; the other 12 are scored. Why the line is drawn there: [ADR 9](docs/adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md).

From the command line:

```bash
cd backend
uv run founding eval fluxgate sdr              # evaluate the live Version; exits 1 if a Mandatory Case fails
uv run founding eval fluxgate sdr --version 3 --repeat 3
uv run founding release fluxgate sdr --reason "new pricing copy"   # submit the Draft, evaluate, approve, publish
```

`founding seed` never publishes over a live Version: it updates the Draft from `content/agents/fluxgate-sdr.yaml`, and `founding release` ships it. It replaces the Draft only when the YAML is new (no Version has it) and the Draft holds no unsubmitted work (the Draft equals some Version). It bumps the Draft revision when it does, so an open editor gets a conflict instead of saving over it. A second YAML change therefore waits until the first one is submitted.

Release rules worth knowing:

- Publishing checks the Version's latest Evaluation Run at the moment of publishing, so a rerun that is still queued or running blocks it.
- Rollback checks only that the Version was published before, not its latest Evaluation Run. It is the fast way back.
- An Evaluation Run whose job crashes (an unknown dataset, a database error) is marked failed with the error, and approval answers `eval_run_crashed`. The job retries up to 3 times; a retry reopens the same run and keeps the cases it already stored. After the last attempt, start a new run. A case that errors inside a run is stored as a failed case; start a new run to retry it.

The [`evals`](.github/workflows/evals.yml) workflow runs the dataset on GitHub Actions on demand (Actions → evals → Run workflow) and on `v*` tags. It needs the repository secret `OPENROUTER_API_KEY`; the Langfuse secrets are optional. The per-case report is uploaded as an artifact.

Measured with `google/gemini-2.5-flash-lite` on 2026-12-10, three CLI runs of Version 1 one after another:

- 25/25, 24/25 and 24/25 cases passed. Every Mandatory Case passed 3 of 3. Two scored cases passed 2 of 3: case 6 (a roadmap question the docs don't answer; the model sometimes answers it from the overview doc) and case 16 (a support question after declining consent).
- 31–50 s per run with 4 cases at a time; 157–182k input and 6.2–6.9k output tokens per run; about $0.0175 per run on OpenRouter.
- 113 Turns: 3.3 s p50, 7.0 s p95, 2.58 model requests per Turn.
- The same dataset through the API and the worker queue (run `e0aa4e6f`): 24/25 in about 33 s, case 6 the only failure.

Case 6 started as Mandatory and was demoted after 2 of 3. The first run scored 20/25 and surfaced a real bug, a poisoned chunk that got the model to record a fabricated fact; `record_requirements` now drops facts whose quote doesn't support the value.

### Studio

In `/admin`, **New Agent from a description** opens the builder. Type what you want, for example the brief's "Create a support agent that answers product questions and qualifies visitors who request a demo.", and the builder proposes a Draft. You see a field-by-field diff (before and after). **Create Draft Agent** creates the Agent with only a Draft; it is not live. On an Agent's page, the Draft panel has three tabs:

- **Builder**: chat to change the Draft ("allow at most 4 tool calls per turn"). Each proposal shows its diff and **Apply to Draft** saves it.
- **JSON**: edit the whole Draft as JSON. The server validates it against the schema and the Catalog before saving.
- **Playground**: chat with the current Draft before submitting it. Playground Conversations run in a Sandbox (scope `playground:<id>`): their Turns, Leads and Escalations never appear in live lists or monitoring.

**Submit as Version** then goes through the release flow above.

The builder never writes code or free-form config. It returns typed operations (`set_instructions`, `add_tool`, `attach_knowledge`, `set_policy`, ...). The server applies them to a copy of the Draft and validates the result against the Catalog, so an unknown tool or Knowledge Source is refused whatever the model says. Nothing is saved until Apply. Apply re-applies the operations on the server and saves them only if the `draft_revision` is still current, checked under the row lock. The builder is one structured-output call through the same inference factory and tracing as a Turn, with its own limits (5 model requests, 80k tokens, 60 s, 4,000 output tokens). It is not a Turn. Save Draft, Submit and the builder share one validation, which also checks that the Eval Dataset exists. Why: [ADR 6](docs/adr/0006-the-builder-proposes-typed-operations.md). Only Admins can use the Studio. Analysts get 403; another Org's Agents get 404.

Measured with `google/gemini-2.5-flash-lite` on 2026-12-10:

- The example sentence produced a valid Draft in 5 of 5 direct calls, at 3.6–7.0 s with 2–4 model calls each (about 5k–12k input tokens). The first call usually leaves out a skill's required tools or the new Agent's instructions; the validator sends it back. In the browser run it took 3 model calls and 5.2 s.
- An edit ("evaluate it with the sdr dataset, and allow at most 4 tool calls per turn") took 1 model call and 1.4 s.
- That generated Agent, submitted as Version 1, passed its Evaluation Run with 22/25 cases and no Mandatory Case failures, in 27 s on the worker.
- Three Playground Turns on its Draft completed in 1.1–4.0 s. The Playground Lead was saved in its Sandbox and summarized; live Leads and live Conversations stayed at 0.

Not built: a builder that remembers the conversation on the server (the browser sends the last 12 messages, and on the New Agent page the operations proposed so far), and streaming builder replies. Playground records stay out of every list and metric, but like Evaluation Run Sandboxes they can still be opened by id by any staff member who has the id. Nothing from the slice was cut; the JSON editor shipped.

### Observability

With Langfuse keys set, every Turn is one Langfuse trace: the model calls, tool calls and the reply, with the Version number as the trace version and `agent_id`, `config_hash`, `channel` and `turn_id` as metadata. The conversation id is the session. Emails, phone numbers and secrets are masked before anything leaves the process (`[email]`, `[phone]`, `[secret]`), with the same redaction the logs use. Prompts are versioned by our Versions, not by Langfuse prompt management ([ADR 8](docs/adr/0008-the-version-is-the-prompt-source-of-truth.md)).

The Agent page in `/admin` shows monitoring per release window, from live traffic only: Conversations, Turns, error rate, p50 and p95 latency, tokens per Turn, Leads and Escalations. Not built in this slice: a chart of these numbers over time (the table is the same data), and sending eval results to Langfuse as scores (PLAN §7). Results live in our tables and the per-run JSON report; eval Turns are still traced, tagged with channel `eval`.

### Footprint

Measured with `docker stats` on Docker 29.8 (macOS, 8 GB VM), idle, across four runs of the stack on 2026-12-10: Keycloak 666–842 MiB (its JVM heap is not capped, so it varies by run), API 246–253 MiB, Postgres 33–52 MiB.

### No comments in code

Code, tests, config and migrations carry no comments or docstrings; names, types and tests carry the meaning instead. CI enforces it: [`backend/tests/unit/test_no_comments.py`](backend/tests/unit/test_no_comments.py) reads Python with the standard `tokenize` and `ast` modules (so a `#` inside a string is not a comment) and checks `#` comments in YAML, TOML, INI, shell, Dockerfile, Makefile, `.env.example` and ignore files, across every git-tracked file outside `web/`; [`web/scripts/check-no-comments.mjs`](web/scripts/check-no-comments.mjs) parses TypeScript with the oxc parser that ships with Vite. Ruff and the TypeScript compiler have no rule that bans comments. Bare directives tools need (`# noqa: S105`, `# type: ignore[arg-type]`, `// @ts-expect-error`) are allowed; prose after them is not. Agent instructions are in [AGENTS.md](AGENTS.md).
