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
make web      # web: type check and build into web/dist, which the API serves
make web-dev  # web dev server on :5173 with hot reload; API calls go to :8000
```

Domain vocabulary is defined in [CONTEXT.md](CONTEXT.md).
