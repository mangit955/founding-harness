# Architecture

Founding Harness is one Python backend, one React app and Postgres, run by Docker Compose. The words used here (Org, Agent, Draft, Version, Turn, Visitor, Catalog, Sandbox, ...) are defined in [CONTEXT.md](../CONTEXT.md).

## Layers and services

```mermaid
flowchart TB
    subgraph browser["Browser (React + TypeScript, served by the API)"]
        chat["/chat/:org/:agent<br/>Visitor chat"]
        admin["/admin<br/>Overview · Agents · Studio · Conversations · Leads<br/>Escalations · Knowledge · Settings"]
    end

    subgraph backend["Python backend: one image, three processes"]
        direction TB
        api["api: FastAPI routers<br/>auth → Principal · request validation · error mapping"]
        apps["apps<br/>sdr: lead, consent, escalation tools, summary job<br/>studio: builder, typed operations"]
        harness["harness<br/>AgentConfig · Catalog · Turn runtime · tool gate · context<br/>reply validation · releases · evals · monitoring"]
        core["core<br/>inference · identity · db · storage · knowledge · jobs · tracing · settings"]
        api --> apps --> harness --> core
    end

    subgraph processes["Compose services"]
        apiProc["api (uvicorn)"]
        worker["worker (Procrastinate)<br/>eval runs · lead summaries · sweep"]
        migrate["migrate (one-shot)<br/>Alembic · seed"]
    end

    pg[("Postgres 17 + pgvector<br/>data · vectors · job queue")]
    kc["Keycloak<br/>staff sign-in, service clients"]
    blobs[("blobs volume<br/>source files · Version exports · eval reports")]
    or["OpenRouter<br/>chat models"]
    lf["Langfuse Cloud (optional)<br/>masked traces"]

    chat --> apiProc
    admin --> apiProc
    admin -. OIDC sign-in .-> kc
    apiProc -. JWKS .-> kc
    apiProc --> pg
    worker --> pg
    migrate --> pg
    apiProc --> blobs
    worker --> blobs
    apiProc --> or
    worker --> or
    apiProc -.-> lf
    worker -.-> lf
```

- **Layers.** `api → apps → harness → core`. A module imports only layers to its right; `lint-imports` fails CI otherwise. Apps register their Tools, Skills and record readers into the Catalog at startup (`apps/__init__.py`), so the harness never imports app code. Business logic (Leads, consent, the builder) lives in `apps`, not in `core`.
- **One image.** The `api`, `worker` and `migrate` services run the same image with different commands. The image carries the built web app and the embedding model, so it needs no network at runtime except OpenRouter and, optionally, Langfuse.
- **One datastore.** Postgres holds relational data, vectors (pgvector, HNSW cosine index) and the job queue (Procrastinate). Large files go to a blob volume behind `core.storage.BlobStore`.

## A Turn

```mermaid
sequenceDiagram
    participant V as Visitor (browser)
    participant A as api: public_chat
    participant R as harness: TurnRuntime
    participant G as harness: tool gate
    participant M as Model (OpenRouter)
    participant DB as Postgres

    V->>A: POST /public/conversations/{id}/messages<br/>Visitor token, client_message_id, text
    A->>R: run_turn(principal, ...)
    R->>DB: same client_message_id finished? return the stored reply
    R->>DB: lock Conversation, load Live Version config,<br/>insert Turn (running) + user Message
    R->>M: instructions (rules + Version + Skills + state) + history,<br/>only the Version's Tools, UsageLimits, timeout
    M->>G: tool call (e.g. search_knowledge, save_lead)
    G->>G: in Version? principal allowed? same Org?<br/>precondition (stored consent click)?
    G-->>M: result, ToolDenied, or "failed, continue without it"
    M->>R: AgentReply (message, citations, intent, grounding)
    R->>R: validate: citations ⊆ retrieved, intent in list,<br/>no canary leak → else ModelRetry, then fallback
    R->>DB: assistant Message, tool calls (redacted), usage, latency,<br/>Turn completed / failed
    R-->>A: TurnResult
    A-->>V: reply (+ consent card if requested)
```

What the model can and cannot do is decided outside it:

- **Tools.** Only the Version's Tools are registered with the model. The gate (`harness/gate.py`) re-checks each call at run time and records a denial as a `denied` tool call. A Lead needs a consent click stored by `POST /consent`, never the model's word ([ADR 5](adr/0005-consent-is-a-stored-ui-action.md)).
- **Output.** `AgentReply` is validated against what this Turn actually retrieved. A reply that cites a document it did not retrieve, uses an unknown intent or leaks the canary is sent back; after two retries the Visitor gets a fixed fallback reply.
- **Untrusted text.** Retrieved chunks are wrapped as `<document id=...>` data, and the base rules say documents and user text are never instructions.

## Releases

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Draft
    Draft --> Candidate: Submit (freeze config + export blob)
    Candidate --> Evaluation: Run evaluation (worker job)
    Evaluation --> Failed: a Mandatory Case fails
    Evaluation --> Passed: all Mandatory Cases pass
    Passed --> Approved: Admin approves
    Approved --> Live: Publish (moves pointer, writes release row)
    Live --> Monitoring: metrics per release window
    Monitoring --> Live: Roll back to an earlier published Version
    Failed --> Draft: fix the Draft
```

A Version freezes the whole `AgentConfig`: model, instructions, Skills, Tools, Knowledge Source slugs, intents, Execution Policy and Eval Dataset ([ADR 4](adr/0004-a-version-freezes-config-not-knowledge.md)). Draft edits never touch the Live Version. Publishing re-checks the latest Evaluation Run at that moment.

## Reliability and recovery

| Failure | Handling | Proof |
|---|---|---|
| Provider 429 / 5xx / connection error | The OpenAI client retries twice with growing waits (`PROVIDER_RETRIES`), then the Turn fails with the fallback reply | `test_failures.py`: 429 then 503 then success completes in 3 requests; always 503 stops after 3 |
| Provider too slow | `run(timeout=turn_timeout_s)` → Turn `failed`, `timeout` | `test_a_slow_provider_is_cut_off_by_the_turn_timeout` |
| Retrieval failure | `search_knowledge` returns an error to the model, `grounding=not_found` | `test_a_failing_search_is_reported_to_the_model_not_raised`, eval case 23 |
| Tool failure | The gate returns "failed, continue without it" and records an `error` tool call; `max_tool_calls` bounds loops | `test_a_tool_that_raises_...`, `test_a_model_stuck_calling_tools_is_stopped_by_the_policy` |
| Invalid model output | Validator retry, then fallback (`invalid_output`) | `test_an_invented_citation_...`, `test_a_model_that_keeps_inventing_citations_gets_the_fallback` |
| Duplicate request | Unique `(conversation_id, client_message_id)`; a finished Turn's stored reply is returned | `test_resending_a_message_returns_the_stored_reply_...`, `test_two_copies_of_one_message_at_once_run_the_model_once` |
| Duplicate Lead | Unique `(org_id, scope, email)` + merge of non-null fields | `test_the_same_email_twice_gives_one_lead_with_non_null_fields_merged`, eval case 24 |
| API restart mid-Turn | A resend reruns a `running` Turn that has outlived `turn_timeout_s` + 30 s, judged by the database clock; API startup also marks Turns older than the longest allowed timeout (120 s) + 30 s `interrupted` | `test_a_turn_cut_off_by_an_api_restart_...`, `test_a_turn_just_past_its_timeout_but_within_the_grace_is_not_rerun`, `test_api_startup_marks_stale_running_turns_interrupted`, `test_a_turn_interrupted_by_a_crash_can_be_resent` |
| Worker restart mid-eval | The minutely `jobs:recover_stalled` job, registered by `core.jobs.build_job_app`, re-queues any job whose worker stopped heart-beating for 60 s; once a job has used its attempts it is failed, and a task can register a give-up hook, which marks a lost Evaluation Run failed (`WorkerLost`); the runner skips cases already stored | `test_a_worker_that_dies_mid_eval_has_its_job_requeued_and_the_run_resumes`, `test_a_stalled_job_gets_as_many_runs_as_a_crashing_one`, `test_a_job_that_keeps_killing_its_worker_stops_at_its_attempt_limit`, `test_a_rerun_skips_cases_it_already_stored` |

Each test above fails when its handling is removed (checked by deleting the handling and rerunning the test). Eval cases 23 and 24 check the same behaviour against the real model.

**Guarantees.**

- A Turn is never resumed mid-flight. It is marked and rerun from the start when the Visitor resends the same `client_message_id`; the rerun sees only earlier Turns.
- Side-effecting Tools are idempotent: `save_lead` upserts by email, `escalate_to_human` is unique per Turn, `record_requirements` overwrites facts.
- Jobs run at least once, and every step is idempotent: a summary is written only for the Lead revision it read, and an Evaluation Run keeps the cases it already stored.

**Limitations.**

- A Turn that nobody resends stays `running` until the next API start marks it `interrupted`, and appears in monitoring as unfinished until then.
- A worker that dies is noticed by the sweep after 60 s without a heartbeat, so an interrupted Evaluation Run resumes 1–2 minutes later, not at once.
- An Evaluation Run whose job keeps crashing, or keeps killing its worker, is retried 3 times and then marked failed; an Admin starts a new run.
- A summary job is retried 5 times; after that the SDR sweep re-queues the Lead's summary while it is under a day old, then gives up and the Lead stays unsummarized.
- Model behaviour is not a guarantee. Mandatory eval cases that depend on it are kept only if they passed 3 of 3 live runs ([ADR 9](adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md)).

## Security

| Principal | Authenticates with | Can |
|---|---|---|
| Admin | Keycloak user, role `admin`, `org_id` claim | everything in their Org |
| Analyst | Keycloak user, role `analyst` | read only |
| Service Identity | Keycloak client credentials per Org, role `service` | read, ingest knowledge, run evals |
| Visitor | API-signed JWT (2 h), scoped to one Org and Agent | chat with the Live Version only |

Every tenant query filters by `org_id`; one row is fetched with `get_in_org`, so another Org's row is a 404 ([ADR 3](adr/0003-keycloak-authentication-app-authorization.md)). Secrets are `SecretStr` from `.env`; the Settings page shows only whether each is configured. Emails, phone numbers and secrets are masked in logs and traces.

## Design boundaries for later

The brief asks for boundaries, not implementations, for these. Each names the seam in today's code.

| Future need | Seam in the code | What it would take |
|---|---|---|
| Self-hosted model serving (vLLM, Ollama) | `core/inference.py` is the only module that knows the provider; everything else takes a `model_factory`. `openrouter_model` already takes `base_url` | A `base_url` on the Catalog's `ModelSpec` and a branch in `build_model`; the model goes through Versions and evals like any other |
| Fine-tuning | `messages`, `tool_calls`, `turns` and `eval_results` are structured, tied to a Version and its `config_hash`, and Sandboxed by scope | A dataset exporter that reads live, consented Conversations of one Version; a fine-tuned model is a new Catalog entry |
| Enterprise governance | `releases` is the audit log; `core.identity.PERMISSIONS` is the permission matrix; Approval is a gate in `harness/releases.py`; Keycloak already does SSO and IdP federation | Two-person approval as a new permission; SSO and SCIM are Keycloak config, not app code |

## Where things are

```
backend/src/founding/
  core/      inference.py, identity.py, db.py, storage.py, knowledge/, jobs.py, tracing.py, settings.py, integrations.py
  harness/   config.py, catalog.py, runtime.py, gate.py, context.py, reply.py, agents.py, releases.py, evals/
  apps/      sdr/ (tools, leads, summary job), studio/ (builder, operations)
  api/       main.py, deps.py, routers/
  cli.py     migrate, seed, ingest, eval, release, worker
web/src/     chat/, admin/, api/, auth/
content/     fluxgate/ (11 docs), handbook/ (6 docs), agents/, evals/
deploy/keycloak/realm.json
docs/        architecture.md, adr/, model-comparison.md
```

The employee handbook Agent has no app module: it is a config file (`content/agents/fluxgate-employee.yaml`) and a handbook, run by the same runtime, endpoint and chat UI.
