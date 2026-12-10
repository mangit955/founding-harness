.PHONY: up down check test fmt web web-dev

up:      ## build and start the stack, wait until healthy
	docker compose up -d --build --wait

down:    ## stop the stack (keeps data volumes)
	docker compose down

check:   ## everything CI runs for the backend
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run lint-imports && uv run pytest -q

test:
	cd backend && uv run pytest -q

fmt:
	cd backend && uv run ruff format . && uv run ruff check . --fix

web:     ## type check and build the web app (the API serves web/dist)
	cd web && npm ci && npm run build

web-dev: ## web dev server on :5173, forwarding API calls to :8000
	cd web && npm run dev
