# ADR 1: Python, FastAPI and PydanticAI, not LangGraph

Status: accepted (slice 0).

## Context

The brief asks for a reusable foundation: one model interface, typed tools, validated structured output, execution limits, error handling and traces. It names LiteLLM, PydanticAI and LangGraph as candidates. The agents we need are bounded tool loops: search, maybe record a fact or save a Lead, then reply. None of them needs branching between agents, human-in-the-loop pauses inside a run, or a long-running graph.

## Decision

**Python 3.12, FastAPI and PydanticAI.**

- **Pydantic everywhere.** `AgentConfig`, `AgentReply`, the API schemas, settings and the builder's operations are Pydantic models. FastAPI validates requests with them and PydanticAI validates model output with them, so there is one definition of each shape.
- **PydanticAI gives the harness what it needs as library features:** `output_type` with an `output_validator` that can send the model back (`ModelRetry`), `UsageLimits` for requests, tool calls and tokens, `run(timeout=...)`, a `WrapperToolset` that our tool gate subclasses, `FunctionModel` for deterministic tests, and OpenTelemetry instrumentation that Langfuse reads.
- **The runtime stays ours.** `harness/runtime.py` builds one PydanticAI `Agent` per Turn from the Version's config: only the Version's tools, wrapped in the gate. The Turn row, idempotency, history and persistence are in our code, so a different agent library would replace one function, not the harness.

We considered:

- **LangGraph.** It's a good fit for graphs with checkpoints. A bounded tool loop does not need one. It would also give us a second state store (its checkpointer) beside our `turns` and `messages` tables.
- **LiteLLM.** A unified model interface is what PydanticAI's `Model` already is. One provider (OpenRouter) covers several model families ([ADR 7](0007-openrouter-for-inference-local-embeddings.md)), so a proxy would be another service with nothing to route.
- **TypeScript end to end.** The web app is TypeScript. The backend's validation, typed tools and test models are more mature in the Pydantic ecosystem.

## Consequences

- Tests run the real runtime against `FunctionModel` scripts, so CI never needs a key.
- We depend on PydanticAI's API, which moves fast. It is pinned in `uv.lock`, and the code that touches it is `harness/runtime.py`, `harness/gate.py`, `core/inference.py` and the Studio builder.
- If a future agent needs a durable multi-step graph, LangGraph or Temporal can run it as one Tool, behind the same gate.
