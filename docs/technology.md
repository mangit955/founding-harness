# Technology and licences

Licences read from each installed package's metadata on 2026-12-11.

| Component | Licence | Why |
|---|---|---|
| FastAPI, Pydantic, pydantic-settings | MIT | One set of models for validation, settings and OpenAPI |
| PydanticAI (`pydantic-ai-slim`) | MIT | Typed tools, output validation, usage limits, test models ([ADR 1](adr/0001-python-fastapi-pydanticai-not-langgraph.md)) |
| `openai` client, `httpx2` | Apache-2.0, BSD-3-Clause | OpenRouter speaks the OpenAI API; the client's bounded retries handle 429 and 5xx |
| SQLAlchemy 2, Alembic | MIT | ORM and migrations |
| psycopg 3 | LGPL-3.0-only | The one Postgres driver; used unmodified as a library |
| PostgreSQL 17, pgvector | PostgreSQL | Data, vectors and jobs in one store ([ADR 2](adr/0002-postgres-job-queue.md)) |
| Procrastinate | MIT | Durable Postgres jobs with retries and heartbeats, no Redis |
| fastembed + `BAAI/bge-small-en-v1.5` | Apache-2.0, MIT | Local embeddings without torch or an API key ([ADR 7](adr/0007-openrouter-for-inference-local-embeddings.md)) |
| Keycloak 26 | Apache-2.0 | OIDC for staff, client credentials for Service Identities ([ADR 3](adr/0003-keycloak-authentication-app-authorization.md)) |
| Langfuse SDK (free cloud tier) | MIT | Traces, generations, masking |
| structlog | MIT OR Apache-2.0 | JSON logs with redaction |
| uvicorn | BSD-3-Clause | ASGI server |
| PyJWT, PyYAML | MIT | Token verification, content files |
| email-validator | Unlicense | Lead emails |
| React, React Router, Vite, Tailwind CSS | MIT | Chat and admin UI |
| oidc-client-ts, TypeScript | Apache-2.0 | Staff sign-in in the browser; types |

Considered and not used: LangGraph (a bounded tool loop needs no graph), LiteLLM (PydanticAI already gives one model interface), Temporal (too heavy; Procrastinate covers durability here), Docling (the knowledge base is markdown), sentence-transformers (pulls in torch, about 2 GB more image).
