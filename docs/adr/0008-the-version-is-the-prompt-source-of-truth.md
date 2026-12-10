# ADR 8: The Version, not Langfuse, is the source of truth for prompt versions

Status: accepted (slice 4).

## Context

Langfuse offers prompt management: prompts stored and versioned in Langfuse, fetched by the app at runtime, with labels such as `production`. We already freeze each Agent's config, instructions included, as a Version in Postgres (ADR 4), gate it on an Evaluation Run, and move a live pointer with an audit row.

## Decision

Prompts live in the Version. Langfuse is used for tracing only. Every Turn is one trace whose root observation carries the Version number as the trace `version`, and metadata `agent_id`, `org_id`, `config_hash`, `channel`, `scope` and `turn_id`, plus tags `agent:<id>`, `version:<n>` and the channel. The conversation id is the trace's session.

## Consequences

- One place decides what is live. Two registries (a Version row and a Langfuse label) could disagree, and the one the runtime reads would silently win. With one registry, the eval gate, the approval and the rollback all act on the thing that runs.
- The app runs without Langfuse. With no keys, tracing is a no-op tracer and nothing else changes; a Langfuse outage cannot change or block a prompt. Prompt management would make Langfuse a runtime dependency of every Turn.
- Org isolation stays in our database. Langfuse projects are not Org-scoped in our model; a prompt fetched by name would need its own access rules.
- What Langfuse gives up: its prompt playground and prompt-to-trace linking. The `version` and `config_hash` metadata give the same join from the other side: filter traces by `version:<n>` and compare it with the Version in `/admin`.
- PII and secrets are masked before export. The Langfuse client gets a `mask` function and an OpenTelemetry span patch that apply the same `redact()` the logs use: registered secrets become `[secret]`, emails `[email]`, phone numbers `[phone]`. A live trace on 2026-12-10 shows the Visitor's message as "Hi, I am Dana ([email], [phone]). How much is the Growth plan?", and none of its 7 observations contains the raw email or phone. `test_a_turn_is_traced_with_version_metadata_and_masked_pii` checks this with an in-memory exporter.
- The system prompt, canary included, is visible in traces to anyone with access to the Langfuse project. That access is staff-only; the canary protects against the model leaking it to Visitors, not against operators.
