.PHONY: up down check test fmt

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
