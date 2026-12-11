# Requirements and where each is met

Each requirement of the brief, its status (**Met**, **Partial** with what is missing, or **Not built**) and where to see it.

| Brief | Requirement | Status | Where |
|---|---|---|---|
| 02–03 | Core / Harness / Application / Deployment layers; business logic outside Core | Met | `api → apps → harness → core`, enforced by `lint-imports` in CI ([architecture](architecture.md#layers-and-services)) |
| 03 | Mature libraries, not rebuilt infrastructure | Met | [Technology and licences](technology.md#technology-and-licences), [ADR 1](adr/0001-python-fastapi-pydanticai-not-langgraph.md) |
| 03 | Model serving, fine-tuning, governance as boundaries only | Met | [Design boundaries](architecture.md#design-boundaries-for-later) |
| 04 | Inference: one interface, one working provider | Met | `core/inference.py`, OpenRouter ([ADR 7](adr/0007-openrouter-for-inference-local-embeddings.md)) |
| 04 | Identity: established auth, Org isolation, roles, secrets, input validation | Met | Keycloak + `core/identity.py` ([ADR 3](adr/0003-keycloak-authentication-app-authorization.md)); `test_org_access.py`, `test_settings.py`, Pydantic models on every route |
| 04 | Execution: configurable runtime, multi-step, typed tools, skills, limits, errors | Met | `harness/runtime.py`, `harness/catalog.py`, `harness/gate.py`; `test_failures.py` |
| 04 | Data: ingestion and retrieval, persistent conversations, storage and artifacts | Met | `core/knowledge/`, `harness/conversations.py`, `core/storage.py` (eval reports as blobs) |
| 04 | Quality: logs, traces, latency, usage, evals, versioning | Met | structlog, Langfuse, `turns.latency_ms` and token columns, `harness/evals/`, Versions |
| 04 | Delivery: reproducible install, config, tests | Met | [Install](operations.md#install), `.env.example`, `make check` (300 tests) |
| 05 | Validated, versionable config (model, instructions, knowledge, tools, skills, policy, dataset) | Met | `harness/config.py`, `content/agents/*.yaml`, Versions freeze it ([ADR 4](adr/0004-a-version-freezes-config-not-knowledge.md)) |
| 05 | Context assembly, structured output validation, tool permissions outside the model | Met | `harness/context.py`, `harness/reply.py`, `harness/gate.py`; `test_gate.py`, `test_reply.py` |
| 05 | Runtime independent of the business app | Met | The employee Agent has no app module ([Employee agent](features.md#employee-knowledge-agent)) |
| 06 | Describe an agent → structured config | Met | [Studio](features.md#studio), `apps/studio/` ([ADR 6](adr/0006-the-builder-proposes-typed-operations.md)) |
| 06 | Change instructions, model, knowledge, tools, skills by conversation; preview, edit, playground | Met | Builder, diff, JSON tab, Playground tab |
| 06 | Drafts, evals, publish approved, restore earlier | Met | [Releases](features.md#releases-and-evaluations); `test_releases.py` |
| 06 | Only approved capabilities, no generated code | Met | Typed operations validated against the Catalog; `test_studio_operations.py` |
| 07 | Cited answers, unknowns acknowledged, escalation | Met | `search_knowledge`, `grounding`, `escalate_to_human`; eval cases |
| 07 | Intent across Turns, requirements, products | Met | `record_requirements`, reply `intent`; eval cases for context continuity |
| 07 | Qualification questions, contact only with consent | Met | [ADR 5](adr/0005-consent-is-a-stored-ui-action.md); `test_sdr_journey.py` |
| 07 | Structured Leads, summaries, next actions; validation; no duplicates | Met | `apps/sdr/leads.py`, `apps/sdr/summary.py`; `test_the_same_email_twice_gives_one_lead_with_non_null_fields_merged` |
| 08 | Full journey; full Lead schema; unknown stays unknown; support without contact | Met | [SDR journey](features.md#sdr-journey-and-background-jobs); `test_sdr_journey.py` |
| 09 | Customer chat on the published Agent | Met | `/chat/<org>/<agent>` |
| 09 | Admin: overview, agent config, conversations, leads, knowledge, evals, releases, settings | Met | `/admin`; Knowledge page replaces a source's documents; Settings shows integrations, models, tools, skills and roles, never secret values |
| 10 | Second agent, same runtime, no sales tools, no separate frontend | Met | [Employee agent](features.md#employee-knowledge-agent); `test_the_employee_agent_is_the_sdr_runtime_without_sales_tools` |
| 11 | Langfuse: traces, generations, tool calls, prompt versions, latency, usage | Met | [Observability](features.md#observability) ([ADR 8](adr/0008-the-version-is-the-prompt-source-of-truth.md)); `test_tracing.py` |
| 11 | Eval scores in Langfuse | Partial | Scores live in our tables and per-run reports; eval Turns are traced with channel `eval`, but scores are not pushed to Langfuse |
| 11 | PII protected in telemetry | Met | `core/telemetry.redact`; `test_redaction.py` |
| 11 | 20+ cases over the listed categories; deterministic where possible | Met | 25 cases in [`content/evals/sdr.yaml`](../content/evals/sdr.yaml) + 3 employee cases ([ADR 9](adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md)) |
| 11 | Draft → Candidate → Evaluation → Approval → Publication → Monitoring → Rollback | Met | A submitted Version is the Candidate; `harness/releases.py` |
| 11 | Full config frozen; failed Mandatory Case blocks publication; rollback; Draft edits don't touch live | Met | `test_a_failed_mandatory_case_refuses_approval_and_publishing`, `test_rollback_only_to_a_previously_published_version` |
| 12 | Admin, Analyst, Visitor, Service Identity | Met | `core/identity.py`; `test_an_analyst_cannot_write`, `test_requests_without_a_staff_token_are_unauthorized` |
| 12 | Server-side Org and resource checks; cross-Org, tool authorization and secret tests | Met | `test_another_orgs_resources_are_not_found`, `test_a_tool_the_principal_may_not_use_is_denied`, `test_no_secret_or_token_appears_in_responses_or_logs` |
| 12 | User messages and retrieved content untrusted | Met | Gate checks outside the model; prompt-injection and poisoned-chunk eval cases |
| 12 | Provider, retrieval, tool, invalid output, duplicates, restarts, interrupted workflows; recovery documented | Met | [Reliability and recovery](architecture.md#reliability-and-recovery); each row has a test that fails without its handling |
| 13 | Compose, env example, migrations, health checks, tests, CI, eval execution, release artifacts, install/upgrade | Met | `compose.yaml`, `/healthz`, `/readyz`, [`ci.yml`](../.github/workflows/ci.yml), [`evals.yml`](../.github/workflows/evals.yml), [`release.yml`](../.github/workflows/release.yml) |
| 13 | Choices, licensing, footprint explained | Met | [Technology and licences](technology.md#technology-and-licences), [Results](results.md#results) |
| 14 | Bonus items | Not built | Listed below |
| 15 | Repo, README, setup, architecture diagram, ADRs, tests, CI | Met | This file, [docs/architecture.md](architecture.md), [docs/adr/](adr/) |
| 15 | Eval dataset, actual results, known limitations | Met | [Results](results.md#results), [Limitations](../README.md#not-built-limitations-and-production-improvements) |
| 15 | AI usage, production improvements, deliberately not built | Met | [AI usage](../README.md#ai-usage), [below](../README.md#not-built-limitations-and-production-improvements) |
| 15 | Demo video | Not built yet | Recorded separately, after this README |
