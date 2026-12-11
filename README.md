<div align="center">

# Founding Harness

**A runtime for AI agents that ship like software: typed tools, a permission gate outside the model, evals that block bad releases, and rollback to any published Version.**

[![ci](https://github.com/mangit955/founding-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/mangit955/founding-harness/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PydanticAI](https://img.shields.io/badge/PydanticAI-E92063?logo=pydantic&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![Postgres + pgvector](https://img.shields.io/badge/Postgres%2017-pgvector-4169E1?logo=postgresql&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker%20Compose-2496ED?logo=docker&logoColor=white)

[Quickstart](#quickstart) · [Architecture](docs/architecture.md) · [How it works](docs/features.md) · [Results](docs/results.md) · [Decisions](docs/adr/) · [Requirements](docs/requirements.md)

</div>

<br>

<p align="center">
  <img src="docs/images/chat.png" alt="The public assistant answers from the docs with numbered citations, then asks for consent before it stores an email" width="100%">
</p>

Two Agents run on the harness for a fictional data-integration startup, Fluxgate:

- **Fluxgate Assistant** answers support and sales questions with citations, qualifies Visitors who ask for a demo, and saves a Lead only after the Visitor clicks consent.
- **Fluxgate Handbook** answers employee questions from the company handbook. It is one YAML file with no code of its own, running on the same runtime, endpoint, UI and release flow.

Admins change an Agent by describing the change in plain words. The Studio turns the request into typed operations, shows the diff, runs the eval suite on the new Version, and refuses to publish it if a Mandatory Case fails.

## Highlights

| | |
|---|---|
| **Guardrails in code, not in the prompt** | A tool gate checks every call against the Version's allowed tools and the caller's permissions. Consent is a stored UI action, so nothing the model says can create a Lead. Poisoned retrieved chunks and prompt injection are eval cases. |
| **Releases with a safety net** | Draft → Version → Evaluation Run → Approval → Publish → Rollback. A Version freezes the full config, and a failed Mandatory Case blocks approval and publishing. |
| **Agents built by conversation** | The Studio builder returns typed operations (`set_policy`, `add_tool`, `attach_knowledge`, ...) validated against a Catalog. It never writes code or free-form config. |
| **Measured** | 25 SDR eval cases (13 Mandatory) and 3 handbook cases run on every `v*` tag. Every Turn records latency, model requests and tokens, and with Langfuse keys set it is traced with PII masked. |
| **Multi-tenant from the start** | Keycloak signs staff in, the API authorizes. Every query is scoped by Org, so another Org's data answers 404. Admin, Analyst and Service Identity roles are tested. |
| **One `docker compose up`** | Postgres holds data, vectors and the job queue. One image runs the API, the worker and migrations. Embeddings run locally, so the only required external service is the chat model. |

<table>
  <tr>
    <td width="50%"><img src="docs/images/admin-overview.png" alt="Admin overview with Leads, Escalations, Turn latency and the live Version's evaluation"></td>
    <td width="50%"><img src="docs/images/studio.png" alt="Studio: the builder proposes two typed policy changes, shown as a diff next to the latest Evaluation Run"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Admin overview</b>: Leads and Escalations that need a person, live latency, and the live Version's eval result</sub></td>
    <td align="center"><sub><b>Studio</b>: a plain-words request becomes typed operations, shown as a diff before anything is saved</sub></td>
  </tr>
</table>

## Quickstart

You need Docker with Compose v2 and an [OpenRouter key](https://openrouter.ai/settings/keys) for real replies.

```bash
git clone https://github.com/mangit955/founding-harness.git && cd founding-harness
cp .env.example .env              # set OPENROUTER_API_KEY; replace the change-me values before exposing the stack
docker compose up -d --build --wait
curl localhost:8000/readyz        # {"status":"ok","detail":null}
```

| Open | What you get |
|---|---|
| http://localhost:8000/chat/fluxgate/sdr | The public Fluxgate Assistant |
| http://localhost:8000/chat/fluxgate/employee | The employee handbook Agent, same UI |
| http://localhost:8000/admin | Admin and Studio. Sign in as `fluxgate-admin` with `FOUNDING_DEMO_PASSWORD` from `.env` |

Run an evaluation from the Agent's page in `/admin`, or with `docker compose exec api founding eval fluxgate sdr`. Accounts, upgrades, configuration and local development are in [Install and operate](docs/operations.md).

## Results

Measured on a fresh clone of the final code with `google/gemini-2.5-flash-lite` through OpenRouter. Full method and caveats are in [Results](docs/results.md).

| | |
|---|---|
| Fluxgate Assistant evals | **24/25** in each of 3 runs, Mandatory Cases **13/13** in every run |
| Fluxgate Handbook evals | **3/3** in each of 3 runs, Mandatory Cases **2/2** in every run |
| Turn latency (118 eval Turns) | **2.9 s** p50, **4.9 s** p95 |
| Cost of one 25-case eval run | about **$0.0175** on OpenRouter |
| Memory at idle, whole stack | **1.29 GiB** |
| Tests | **300**, run by `make check` with mypy strict and import-layer rules |

The one failing case is scored, not Mandatory: a roadmap question the docs don't answer, which the model sometimes answers anyway. [Results](docs/results.md) explains it.

## Architecture

```mermaid
flowchart LR
    visitor["Visitor<br/>/chat"] --> api
    staff["Staff<br/>/admin · Studio"] --> api
    staff -. OIDC .-> kc["Keycloak"]
    subgraph image["One image"]
        api["api<br/>FastAPI"]
        worker["worker<br/>evals · lead summaries"]
    end
    api --> pg[("Postgres + pgvector<br/>data · vectors · jobs")]
    worker --> pg
    api --> or["OpenRouter"]
    worker --> or
    api -.-> lf["Langfuse<br/>(optional)"]
```

The code has four layers, `api → apps → harness → core`. Each module imports only from the layers to its right, and `lint-imports` fails CI otherwise. Business logic such as Leads, consent and the builder lives in `apps`, so the harness runs an Agent without knowing what it sells. Diagrams of a Turn and of the release flow are in [Architecture](docs/architecture.md).

```
backend/src/founding/
  core/      inference, identity, db, storage, knowledge, jobs, tracing, settings
  harness/   config, catalog, runtime, gate, context, reply, releases, evals
  apps/      sdr (tools, leads, summary job), studio (builder, operations)
  api/       FastAPI app and routers
web/src/     chat/, admin/ (including Studio), api/, auth/
content/     Fluxgate docs, handbook, Agent configs, eval datasets
```

## Documentation

| Document | What's in it |
|---|---|
| [Install and operate](docs/operations.md) | Install, accounts, upgrade, development, configuration, identity |
| [How it works](docs/features.md) | SDR journey, releases and evaluations, Studio, observability, the employee Agent |
| [Architecture](docs/architecture.md) | Layers, a Turn, releases, reliability and recovery, security, design boundaries |
| [Results](docs/results.md) | Eval runs, latency and footprint, with method |
| [Requirements](docs/requirements.md) | Each requirement of the brief and where it is met: 38 met, 1 partial, and 2 not built (the bonus list and the demo video) |
| [Decision records](docs/adr/) | Nine ADRs, from PydanticAI over LangGraph to how Mandatory Cases are chosen |
| [Technology and licences](docs/technology.md) | Every dependency, its licence and why it was picked |
| [Model comparison](docs/model-comparison.md) | Two models on the same 8 questions, through the real runtime |
| [CONTEXT.md](CONTEXT.md) | The domain vocabulary: Org, Agent, Version, Turn, Visitor, Catalog, ... |

## Not built, limitations and production improvements

**Deliberately not built** (the brief's bonus list and a few others): more than one verified provider, local model serving, MCP, a website embed widget, automatic knowledge sync, CRM integration, enterprise SSO, streaming replies, public-chat rate limiting, PDF ingestion, a visual workflow builder, a hosted deployment, browser UI tests, freezing knowledge content per Version, and resuming a Turn mid-flight. Each is a deliberate cut to keep the customer journey, harness and release flow complete inside the timebox; the [design boundaries](docs/architecture.md#design-boundaries-for-later) say where the first three would go.

**Cut from the plan:** sending eval scores to Langfuse (results stay in our tables and reports) and a monitoring chart over time (the same numbers are a table). Nothing else on the plan's cut list was cut: the JSON editor, the knowledge upload page and the LLM-judged cases shipped.

**Known limitations:**

- One model is verified (`google/gemini-2.5-flash-lite` through OpenRouter). Scored eval cases fail now and then (see [Results](docs/results.md)); the Mandatory Cases are the guarantees.
- A Version freezes which Knowledge Sources it uses, not their content ([ADR 4](docs/adr/0004-a-version-freezes-config-not-knowledge.md)): replacing documents changes live answers without a new Evaluation Run.
- A Turn interrupted by an API restart is not resumed; the Visitor's resend reruns it. Until then it shows as unfinished. An interrupted Evaluation Run resumes 1–2 minutes after its worker dies. Full list under [Reliability and recovery](docs/architecture.md#reliability-and-recovery).
- Sandbox records (eval and Playground Conversations) are kept out of every list and metric but can be opened by id by staff of the same Org.
- The public chat has no rate limit or bot protection.
- Keycloak's demo realm uses passwords and secrets from `.env`; it is a local setup, not a hardened identity deployment.

**Production improvements, in order:** rate limiting and bot protection on the public chat; a second provider with failover behind `build_model`; eval scores and dataset runs in Langfuse; alerts on Turn error rate and p95; knowledge content snapshots per Version so a publish freezes answers too; streaming replies; Postgres backups and point-in-time recovery; Keycloak with a real IdP and SCIM; a CRM sink for Leads behind the summary job.

## AI usage

This project was built with Claude Code, Anthropic's coding agent, as the main tool. Claude wrote the code, tests and documentation, ran the measurements quoted here, and had each change reviewed by separate Claude reviewer agents before it opened a pull request. I turned the brief into a plan with it, set the order of the slices, directed each slice, read and questioned every pull request, ran the stack and the tests, and merged each slice myself; nothing reached `main` without that. Every number in this README comes from a command run on this repository, not from an estimate. Commits carry my git identity and no AI trailer, so this section is the disclosure.
