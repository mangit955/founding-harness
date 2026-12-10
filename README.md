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

## Development

Requirements: [uv](https://docs.astral.sh/uv/), Docker.

```bash
docker compose up -d postgres --wait
make check    # lint, types, layer rules, tests — the same checks CI runs
```

Domain vocabulary is defined in [CONTEXT.md](CONTEXT.md).
