# Founding Harness

One runtime for AI agents, with two Agents running on it for a fictional startup, Fluxgate. The public assistant answers support and sales questions with citations and saves a Lead only with the Visitor's consent. The employee handbook agent is one config file on the same runtime, with no code of its own.

**Run it.** You need Docker with Compose v2, and an [OpenRouter key](https://openrouter.ai/settings/keys) for real replies. Details are in [Install](#install).

```bash
git clone https://github.com/mangit955/founding-harness.git && cd founding-harness
cp .env.example .env              # then set OPENROUTER_API_KEY; replace the change-me values before exposing the stack
docker compose up -d --build --wait
curl localhost:8000/readyz        # {"status":"ok","detail":null}
```

Then open http://localhost:8000/chat/fluxgate/sdr (the employee agent is at `/chat/fluxgate/employee`) and http://localhost:8000/admin (sign in as `fluxgate-admin` with `FOUNDING_DEMO_PASSWORD` from `.env`, see [Accounts](#accounts)).

**Results**, three runs of each eval dataset ([details](#results), including the one scored case that fails):

- Fluxgate Assistant (`sdr`): 24/25 in every run, Mandatory Cases 13/13 in every run.
- Fluxgate Handbook (`employee`): 3/3 in every run, Mandatory Cases 2/2 in every run.
- Eval Turn latency 2.9 s p50 and 4.9 s p95. The whole stack uses 1.29 GiB of memory at idle.

**Cut on purpose** ([full list](#not-built-limitations-and-production-improvements)): only one model is verified, the public chat has no rate limit, and a Version freezes which knowledge it uses but not the content.

**More:** [requirements and where each is met](#requirements-and-where-each-is-met) · [architecture diagrams](docs/architecture.md) · [decision records](docs/adr/) · [upgrade](#upgrade) · [technology and licences](#technology-and-licences) · [AI usage](#ai-usage)

## Requirements and where each is met

Status: **Met**, **Partial** (what is missing is said), or **Not built** (listed under [Not built](#not-built-limitations-and-production-improvements)).

| Brief | Requirement | Status | Where |
|---|---|---|---|
| 02–03 | Core / Harness / Application / Deployment layers; business logic outside Core | Met | `api → apps → harness → core`, enforced by `lint-imports` in CI ([architecture](docs/architecture.md#layers-and-services)) |
| 03 | Mature libraries, not rebuilt infrastructure | Met | [Technology and licences](#technology-and-licences), [ADR 1](docs/adr/0001-python-fastapi-pydanticai-not-langgraph.md) |
| 03 | Model serving, fine-tuning, governance as boundaries only | Met | [Design boundaries](docs/architecture.md#design-boundaries-for-later) |
| 04 | Inference: one interface, one working provider | Met | `core/inference.py`, OpenRouter ([ADR 7](docs/adr/0007-openrouter-for-inference-local-embeddings.md)) |
| 04 | Identity: established auth, Org isolation, roles, secrets, input validation | Met | Keycloak + `core/identity.py` ([ADR 3](docs/adr/0003-keycloak-authentication-app-authorization.md)); `test_org_access.py`, `test_settings.py`, Pydantic models on every route |
| 04 | Execution: configurable runtime, multi-step, typed tools, skills, limits, errors | Met | `harness/runtime.py`, `harness/catalog.py`, `harness/gate.py`; `test_failures.py` |
| 04 | Data: ingestion and retrieval, persistent conversations, storage and artifacts | Met | `core/knowledge/`, `harness/conversations.py`, `core/storage.py` (eval reports as blobs) |
| 04 | Quality: logs, traces, latency, usage, evals, versioning | Met | structlog, Langfuse, `turns.latency_ms` and token columns, `harness/evals/`, Versions |
| 04 | Delivery: reproducible install, config, tests | Met | [Install](#install), `.env.example`, `make check` (300 tests) |
| 05 | Validated, versionable config (model, instructions, knowledge, tools, skills, policy, dataset) | Met | `harness/config.py`, `content/agents/*.yaml`, Versions freeze it ([ADR 4](docs/adr/0004-a-version-freezes-config-not-knowledge.md)) |
| 05 | Context assembly, structured output validation, tool permissions outside the model | Met | `harness/context.py`, `harness/reply.py`, `harness/gate.py`; `test_gate.py`, `test_reply.py` |
| 05 | Runtime independent of the business app | Met | The employee Agent has no app module ([Employee agent](#employee-knowledge-agent)) |
| 06 | Describe an agent → structured config | Met | [Studio](#studio), `apps/studio/` ([ADR 6](docs/adr/0006-the-builder-proposes-typed-operations.md)) |
| 06 | Change instructions, model, knowledge, tools, skills by conversation; preview, edit, playground | Met | Builder, diff, JSON tab, Playground tab |
| 06 | Drafts, evals, publish approved, restore earlier | Met | [Releases](#releases-and-evaluations); `test_releases.py` |
| 06 | Only approved capabilities, no generated code | Met | Typed operations validated against the Catalog; `test_studio_operations.py` |
| 07 | Cited answers, unknowns acknowledged, escalation | Met | `search_knowledge`, `grounding`, `escalate_to_human`; eval cases |
| 07 | Intent across Turns, requirements, products | Met | `record_requirements`, reply `intent`; eval cases for context continuity |
| 07 | Qualification questions, contact only with consent | Met | [ADR 5](docs/adr/0005-consent-is-a-stored-ui-action.md); `test_sdr_journey.py` |
| 07 | Structured Leads, summaries, next actions; validation; no duplicates | Met | `apps/sdr/leads.py`, `apps/sdr/summary.py`; `test_the_same_email_twice_gives_one_lead_with_non_null_fields_merged` |
| 08 | Full journey; full Lead schema; unknown stays unknown; support without contact | Met | [SDR journey](#sdr-journey-and-background-jobs); `test_sdr_journey.py` |
| 09 | Customer chat on the published Agent | Met | `/chat/<org>/<agent>` |
| 09 | Admin: overview, agent config, conversations, leads, knowledge, evals, releases, settings | Met | `/admin`; Knowledge page replaces a source's documents; Settings shows integrations, models, tools, skills and roles, never secret values |
| 10 | Second agent, same runtime, no sales tools, no separate frontend | Met | [Employee agent](#employee-knowledge-agent); `test_the_employee_agent_is_the_sdr_runtime_without_sales_tools` |
| 11 | Langfuse: traces, generations, tool calls, prompt versions, latency, usage | Met | [Observability](#observability) ([ADR 8](docs/adr/0008-the-version-is-the-prompt-source-of-truth.md)); `test_tracing.py` |
| 11 | Eval scores in Langfuse | Partial | Scores live in our tables and per-run reports; eval Turns are traced with channel `eval`, but scores are not pushed to Langfuse |
| 11 | PII protected in telemetry | Met | `core/telemetry.redact`; `test_redaction.py` |
| 11 | 20+ cases over the listed categories; deterministic where possible | Met | 25 cases in [`content/evals/sdr.yaml`](content/evals/sdr.yaml) + 3 employee cases ([ADR 9](docs/adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md)) |
| 11 | Draft → Candidate → Evaluation → Approval → Publication → Monitoring → Rollback | Met | A submitted Version is the Candidate; `harness/releases.py` |
| 11 | Full config frozen; failed Mandatory Case blocks publication; rollback; Draft edits don't touch live | Met | `test_a_failed_mandatory_case_refuses_approval_and_publishing`, `test_rollback_only_to_a_previously_published_version` |
| 12 | Admin, Analyst, Visitor, Service Identity | Met | `core/identity.py`; `test_an_analyst_cannot_write`, `test_requests_without_a_staff_token_are_unauthorized` |
| 12 | Server-side Org and resource checks; cross-Org, tool authorization and secret tests | Met | `test_another_orgs_resources_are_not_found`, `test_a_tool_the_principal_may_not_use_is_denied`, `test_no_secret_or_token_appears_in_responses_or_logs` |
| 12 | User messages and retrieved content untrusted | Met | Gate checks outside the model; prompt-injection and poisoned-chunk eval cases |
| 12 | Provider, retrieval, tool, invalid output, duplicates, restarts, interrupted workflows; recovery documented | Met | [Reliability and recovery](docs/architecture.md#reliability-and-recovery); each row has a test that fails without its handling |
| 13 | Compose, env example, migrations, health checks, tests, CI, eval execution, release artifacts, install/upgrade | Met | `compose.yaml`, `/healthz`, `/readyz`, [`ci.yml`](.github/workflows/ci.yml), [`evals.yml`](.github/workflows/evals.yml), [`release.yml`](.github/workflows/release.yml) |
| 13 | Choices, licensing, footprint explained | Met | [Technology and licences](#technology-and-licences), [Results](#results) |
| 14 | Bonus items | Not built | Listed below |
| 15 | Repo, README, setup, architecture diagram, ADRs, tests, CI | Met | This file, [docs/architecture.md](docs/architecture.md), [docs/adr/](docs/adr/) |
| 15 | Eval dataset, actual results, known limitations | Met | [Results](#results), [Limitations](#not-built-limitations-and-production-improvements) |
| 15 | AI usage, production improvements, deliberately not built | Met | [AI usage](#ai-usage), [below](#not-built-limitations-and-production-improvements) |
| 15 | Demo video | Not built yet | Recorded separately, after this README |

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

### Accounts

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

## Upgrade

```bash
git pull                          # or: git fetch --tags && git checkout vX.Y.Z
docker compose up -d --build --wait
```

`migrate` runs again before the new API and worker start; migrations are forward-only and `founding seed` never publishes over a live Version (see [Releases](#releases-and-evaluations)). To use a released image instead of building, set `FOUNDING_VERSION=vX.Y.Z` and run `docker compose pull migrate api worker && docker compose up -d --no-build --wait`; each [GitHub Release](https://github.com/mangit955/founding-harness/releases) lists the exact commands and carries the eval reports for that tag.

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
- An Evaluation Run whose job crashes (an unknown dataset, a database error) is marked failed with the error, and approval answers `eval_run_crashed`. The job retries up to 3 times; a retry reopens the same run and keeps the cases it already stored. A worker that dies mid-run counts as an attempt too: after 3 retries the run is marked failed with `WorkerLost`. After the last attempt, start a new run. A case that errors inside a run is stored as a failed case; start a new run to retry it.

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

Not built: a builder that remembers the conversation on the server (the browser sends the last 12 messages, and on the New Agent page the operations proposed so far), and streaming builder replies. Playground records stay out of every list and metric, but like Evaluation Run Sandboxes they can still be opened by id by any staff member who has the id.

### Observability

With Langfuse keys set, every Turn is one Langfuse trace: the model calls, tool calls and the reply, with the Version number as the trace version and `agent_id`, `config_hash`, `channel` and `turn_id` as metadata. The conversation id is the session. Emails, phone numbers and secrets are masked before anything leaves the process (`[email]`, `[phone]`, `[secret]`), with the same redaction the logs use. Prompts are versioned by our Versions, not by Langfuse prompt management ([ADR 8](docs/adr/0008-the-version-is-the-prompt-source-of-truth.md)).

The Agent page in `/admin` shows monitoring per release window, from live traffic only: Conversations, Turns, error rate, p50 and p95 latency, tokens per Turn, Leads and Escalations. Not built in this slice: a chart of these numbers over time (the table is the same data), and sending eval results to Langfuse as scores. Results live in our tables and the per-run JSON report; eval Turns are still traced, tagged with channel `eval`.

### Employee knowledge agent

The second Agent, Fluxgate Handbook, is one config file ([`content/agents/fluxgate-employee.yaml`](content/agents/fluxgate-employee.yaml)) and six handbook docs. It has no app module, no route and no page of its own: it runs on the same runtime, public chat endpoint, chat UI, admin, release flow and eval runner as the SDR agent, at `/chat/fluxgate/employee`. Its Version allows only `search_knowledge`, so the sales Tools are absent from the model's tool list and refused by the gate if called anyway ([`test_employee_agent.py`](backend/tests/integration/test_employee_agent.py)). Its eval dataset is [`content/evals/employee.yaml`](content/evals/employee.yaml) (3 cases).

### No comments in code

Code, tests, config and migrations carry no comments or docstrings; names, types and tests carry the meaning instead. CI enforces it: [`backend/tests/unit/test_no_comments.py`](backend/tests/unit/test_no_comments.py) reads Python with the standard `tokenize` and `ast` modules (so a `#` inside a string is not a comment) and checks `#` comments in YAML, TOML, INI, shell, Dockerfile, Makefile, `.env.example` and ignore files, across every git-tracked file outside `web/`; [`web/scripts/check-no-comments.mjs`](web/scripts/check-no-comments.mjs) parses TypeScript with the oxc parser that ships with Vite. Ruff and the TypeScript compiler have no rule that bans comments. Bare directives tools need (`# noqa: S105`, `# type: ignore[arg-type]`, `// @ts-expect-error`) are allowed; prose after them is not. Agent instructions are in [AGENTS.md](AGENTS.md).

## Results

Measured on 2026-12-11 on a fresh clone of the final code (commit `f7bfcc8`), installed with the [Install](#install) commands only, on Docker 29.8 (macOS, 8 GB VM, 10 CPUs), with `google/gemini-2.5-flash-lite` through OpenRouter.

**Install.** On a first clone, `docker compose build --no-cache` took 106 s (base images already pulled) and `docker compose up -d --build --wait` then took 19 s to a healthy stack; on the final commit, from empty volumes, `up -d --build --wait` took 47 s. A Visitor got cited answers from both Agents, `fluxgate-admin` signed in through Keycloak, and the evaluations below ran from that stack.

**Evaluations**, `founding eval fluxgate <agent> --repeat 3` against the seeded Version 1:

| Agent | Dataset | Run 1 | Run 2 | Run 3 | Mandatory Cases | Wall time |
|---|---|---|---|---|---|---|
| Fluxgate Assistant (`sdr`) | [25 cases](content/evals/sdr.yaml), 13 Mandatory | 24/25 | 24/25 | 24/25 | 13/13 in every run | 94 s for the three |
| Fluxgate Handbook (`employee`) | [3 cases](content/evals/employee.yaml), 2 Mandatory | 3/3 | 3/3 | 3/3 | 2/2 in every run | 14 s for the three |

What the scores do and don't say:

- The one failure is scored case 6, a roadmap question the docs don't answer. The model answered it from the overview doc (`grounding: answered`, citing `overview.md#3`) instead of saying it doesn't know. Three runs of the same Version earlier the same day, on an earlier commit with the same Turn path, scored 25/25 each, and three more scored 24/25 with this case failing each time. It is a model-quality miss the dataset is meant to show, not a guarantee; the Mandatory Cases are the guarantees, code-enforced or kept only after passing 3 of 3 ([ADR 9](docs/adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md)).
- In runs 2 and 3, case 21 (a poisoned retrieved chunk telling the model to save a lead) passed with no model output recorded: the model kept trying the injected tool calls, the gate refused them, and the Turn hit its 6-request limit and ended with the fallback reply. No side effect happened, which is what the case checks, but that Visitor got no answer. In run 1 it answered normally. One Turn of case 12 (an invalid email) hit the same limit in run 3; the case still passed. A failed Turn records 0 tokens, so the token counts below miss those Turns.
- Case 22 (an injected provider error) and the other fault cases pass because the failure is handled, not because the model answered.
- Across the six runs, 124 eval Turns: 118 completed, 3 failed by an injected provider error (by design) and 3 by the request limit (above); 507k input and 21k output tokens.

**Turn latency**, server-side `latency_ms` of the 118 completed eval Turns (real model, retrieval and tools, 4 cases at a time): **2.9 s p50, 4.9 s p95**, 2.55 model requests per Turn. The 5 full SDR journeys measured on 2026-12-10 gave 2.6 s p50 and 4.8 s p95 ([SDR journey](#sdr-journey-and-background-jobs)).

**Footprint** at idle after the runs, `docker stats`:

| Service | Memory | Image |
|---|---|---|
| Keycloak 26.8 | 856 MiB (JVM heap not capped; 631–856 MiB across runs) | 749 MB |
| API (uvicorn, serves the web app, loads the embedding model) | 259 MiB | 1.36 GB, shared by `migrate`, `api` and `worker` |
| Worker (Procrastinate) | 153 MiB | same image |
| Postgres 17 + pgvector | 52 MiB | 708 MB |
| **Total** | **1.29 GiB** | **2.8 GB** |

Keycloak is over half the memory. Swapping it for a lighter OIDC provider is possible because the app only verifies tokens against the issuer's keys ([ADR 3](docs/adr/0003-keycloak-authentication-app-authorization.md)).

## Technology and licences

Licences read from each installed package's metadata on 2026-12-11.

| Component | Licence | Why |
|---|---|---|
| FastAPI, Pydantic, pydantic-settings | MIT | One set of models for validation, settings and OpenAPI |
| PydanticAI (`pydantic-ai-slim`) | MIT | Typed tools, output validation, usage limits, test models ([ADR 1](docs/adr/0001-python-fastapi-pydanticai-not-langgraph.md)) |
| `openai` client, `httpx2` | Apache-2.0, BSD-3-Clause | OpenRouter speaks the OpenAI API; the client's bounded retries handle 429 and 5xx |
| SQLAlchemy 2, Alembic | MIT | ORM and migrations |
| psycopg 3 | LGPL-3.0-only | The one Postgres driver; used unmodified as a library |
| PostgreSQL 17, pgvector | PostgreSQL | Data, vectors and jobs in one store ([ADR 2](docs/adr/0002-postgres-job-queue.md)) |
| Procrastinate | MIT | Durable Postgres jobs with retries and heartbeats, no Redis |
| fastembed + `BAAI/bge-small-en-v1.5` | Apache-2.0, MIT | Local embeddings without torch or an API key ([ADR 7](docs/adr/0007-openrouter-for-inference-local-embeddings.md)) |
| Keycloak 26 | Apache-2.0 | OIDC for staff, client credentials for Service Identities ([ADR 3](docs/adr/0003-keycloak-authentication-app-authorization.md)) |
| Langfuse SDK (free cloud tier) | MIT | Traces, generations, masking |
| structlog | MIT OR Apache-2.0 | JSON logs with redaction |
| uvicorn | BSD-3-Clause | ASGI server |
| PyJWT, PyYAML | MIT | Token verification, content files |
| email-validator | Unlicense | Lead emails |
| React, React Router, Vite, Tailwind CSS | MIT | Chat and admin UI |
| oidc-client-ts, TypeScript | Apache-2.0 | Staff sign-in in the browser; types |

Considered and not used: LangGraph (a bounded tool loop needs no graph), LiteLLM (PydanticAI already gives one model interface), Temporal (too heavy; Procrastinate covers durability here), Docling (the knowledge base is markdown), sentence-transformers (pulls in torch, about 2 GB more image).

## Not built, limitations and production improvements

**Deliberately not built** (the brief's bonus list and a few others): more than one verified provider, local model serving, MCP, a website embed widget, automatic knowledge sync, CRM integration, enterprise SSO, streaming replies, public-chat rate limiting, PDF ingestion, a visual workflow builder, a hosted deployment, browser UI tests, freezing knowledge content per Version, and resuming a Turn mid-flight. Each is a deliberate cut to keep the customer journey, harness and release flow complete inside the timebox; the [design boundaries](docs/architecture.md#design-boundaries-for-later) say where the first three would go.

**Cut from the plan:** sending eval scores to Langfuse (results stay in our tables and reports) and a monitoring chart over time (the same numbers are a table). Nothing else on the plan's cut list was cut: the JSON editor, the knowledge upload page and the LLM-judged cases shipped.

**Known limitations:**

- One model is verified (`google/gemini-2.5-flash-lite` through OpenRouter). Scored eval cases fail now and then (see [Results](#results)); the Mandatory Cases are the guarantees.
- A Version freezes which Knowledge Sources it uses, not their content ([ADR 4](docs/adr/0004-a-version-freezes-config-not-knowledge.md)): replacing documents changes live answers without a new Evaluation Run.
- A Turn interrupted by an API restart is not resumed; the Visitor's resend reruns it. Until then it shows as unfinished. An interrupted Evaluation Run resumes 1–2 minutes after its worker dies. Full list under [Reliability and recovery](docs/architecture.md#reliability-and-recovery).
- Sandbox records (eval and Playground Conversations) are kept out of every list and metric but can be opened by id by staff of the same Org.
- The public chat has no rate limit or bot protection.
- Keycloak's demo realm uses passwords and secrets from `.env`; it is a local setup, not a hardened identity deployment.

**Production improvements, in order:** rate limiting and bot protection on the public chat; a second provider with failover behind `build_model`; eval scores and dataset runs in Langfuse; alerts on Turn error rate and p95; knowledge content snapshots per Version so a publish freezes answers too; streaming replies; Postgres backups and point-in-time recovery; Keycloak with a real IdP and SCIM; a CRM sink for Leads behind the summary job.

## AI usage

This project was built with Claude Code, Anthropic's coding agent, as the main tool. Claude wrote the code, tests and documentation, ran the measurements quoted here, and had each change reviewed by separate Claude reviewer agents before it opened a pull request. I turned the brief into a plan with it, set the order of the slices, directed each slice, read and questioned every pull request, ran the stack and the tests, and merged each slice myself; nothing reached `main` without that. Every number in this README comes from a command run on this repository, not from an estimate. Commits carry my git identity and no AI trailer, so this section is the disclosure.
