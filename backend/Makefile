RUFF := uvx ruff@0.17.8
TY := uvx ty@1.5.0

PORT = $(or $(BACKEND_PORT),$(shell sed -n 's/^BACKEND_PORT=[^0-9]*\([0-9]*\).*/\1/p' ../.env 2>/dev/null | tail -n 1),8000)
FILES ?= .

.PHONY: setup dev deploy migrate migration ingest lint format typecheck check fix test openapi sandbox-check

setup:
	uv sync
	@$(MAKE) -s --no-print-directory sandbox-check

# Show a warning if the scripts of exercises cannot run in a sandbox
sandbox-check:
	-@uv run python -m api.services.sandbox

dev:
	uv run uvicorn api.main:app --reload --reload-dir api --host 127.0.0.1 --port $(PORT)

deploy:
	uv run python -m api.deploy

migrate:
	uv run alembic upgrade head

# Usage: make migration m="add skill table"
migration:
	$(if $(m),,$(error Set the message: make migration m="..."))
	uv run alembic revision --autogenerate -m "$(m)"
	$(MAKE) fix FILES=migrations/versions

# Usage: make ingest file=/path/to/file.pdf subject="Linear algebra"
ingest:
	$(if $(and $(file),$(subject)),,$(error Usage: make ingest file=/path/to/file.pdf subject="..."))
	uv run python -m api.ingest "$(abspath $(file))" "$(subject)"

lint:
	$(RUFF) check $(FILES)

format:
	$(RUFF) format $(FILES)

typecheck:
	$(TY) check

check: lint typecheck
	$(RUFF) format --check $(FILES)

fix:
	$(RUFF) check --fix $(FILES)
	$(RUFF) format $(FILES)

test:
	uv run pytest

openapi:
	@uv run python -c 'import json; from api.main import app; print(json.dumps(app.openapi(), indent=2))'
