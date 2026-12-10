.PHONY: up down check test fmt web web-dev

up:
	docker compose up -d --build --wait

down:
	docker compose down

check:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run lint-imports && uv run pytest -q

test:
	cd backend && uv run pytest -q

fmt:
	cd backend && uv run ruff format . && uv run ruff check . --fix

web:
	cd web && npm ci && npm run check:comments && npm run build

web-dev:
	cd web && npm run dev
