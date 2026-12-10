# AGENTS.md

Agent-only. Every line here steers an agent; prose for human readers belongs in `README.md` or `docs/`.

## Commands

- Postgres for tests: `docker compose up -d postgres --wait`
- Backend gates: `make check` (ruff, ruff format, mypy strict, import-linter, pytest). Run from the repo root.
- Web gates: `make web` (comment check, `tsc`, Vite build into `web/dist`).
- Real stack: `docker compose up -d --build --wait`, then `curl localhost:8000/readyz`. Behaviour claims are proven here, not only in tests.
- Settings read the repo-root `.env`; `OPENROUTER_API_KEY` lives there and is gitignored.

## Layers

`api → apps → harness → core` (`cli` and `migrations` sit with `api`). A module imports only layers to its right. `lint-imports` enforces it; a broken contract is a design error, never a config edit.

## Comments

No comments of any kind in code, tests, config or migrations: no `#` comments, no docstrings, no `//` or `/* */`, no JSDoc. Keep only directives a tool needs (`# type: ignore[...]`, `# noqa`, `// @ts-expect-error`, shebangs). Names and tests carry the meaning.

- A thought that wants a comment becomes a name (a constant, a `Literal` alias, a helper), a type, or a test that fails without the behaviour.
- Model-facing text (tool descriptions, parameter descriptions) is explicit data: `ToolSpec.description`, `Annotated[..., Field(description=...)]`. PydanticAI would otherwise read docstrings.
- `alembic revision --autogenerate` writes `# ### commands auto generated ...` markers; delete them.
- Guards: `backend/tests/unit/test_no_comments.py` (Python via `tokenize` + `ast`, config via `#`) and `web/scripts/check-no-comments.mjs` (oxc parser via `rolldown/utils`). Both run in CI.
- `README.md`, `docs/` and `CONTEXT.md` are human documents and stay prose.

## Per-slice protocol

`PLAN.md` §16 decides scope and cut order (not committed; its path comes with the task). One slice is one PR.

1. Branch `slice/<n>-<name>` from `origin/main` after the previous slice's PR has merged. Never stack on an unmerged branch.
2. Build with tests; `make check` and `make web` green locally.
3. Prove the behaviour on the real stack; measure every number the PR or README states.
4. Open the PR. The user merges; a merge is their sign-off. Never merge.
5. Hand the user a walkthrough: key files, how a request flows through them, 2–3 likely interview questions with answers. The user has not written Python before.

## Conventions

- Domain words come from `CONTEXT.md` (Org, Agent, Version, Turn, Visitor, Catalog, ...). Use them in names, routes and copy.
- Commits use the user's git identity and carry no `Co-Authored-By` or other AI trailer.
- Every query that touches tenant data filters by `org_id`.
- Status columns are typed `Literal` aliases (`TurnStatus`, `Channel`, `Role`, `ToolCallStatus`); extend the alias, not a bare `str`.
- Spending beyond OpenRouter usage needs the user's approval.
