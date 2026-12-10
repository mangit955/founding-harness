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

### No comments in code

Code, tests, config and migrations carry no comments or docstrings; names, types and tests carry the meaning instead. CI enforces it: [`backend/tests/unit/test_no_comments.py`](backend/tests/unit/test_no_comments.py) reads Python with the standard `tokenize` and `ast` modules (so a `#` inside a string is not a comment) and checks `#` comments in YAML, TOML, INI, shell, Dockerfile, Makefile, `.env.example` and ignore files, across every git-tracked file outside `web/`; [`web/scripts/check-no-comments.mjs`](web/scripts/check-no-comments.mjs) parses TypeScript with the oxc parser that ships with Vite. Ruff and the TypeScript compiler have no rule that bans comments. Bare directives tools need (`# noqa: S105`, `# type: ignore[arg-type]`, `// @ts-expect-error`) are allowed; prose after them is not. Agent instructions are in [AGENTS.md](AGENTS.md).
