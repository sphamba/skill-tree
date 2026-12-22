LEFTHOOK := npx --yes lefthook@2.3.2

.DEFAULT_GOAL := help
.PHONY: help setup env hooks db-up db-stop migrate ingest run deploy dev-backend dev-frontend \
	sandbox-check api-types api-types-check check fix test test-e2e

help: ## Show the available commands
	@grep -hE '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-18s %s\n", $$1, $$2}'

setup: env ## Create .env if it is missing, install dependencies and git hooks
	$(MAKE) -C backend setup
	$(MAKE) -C frontend setup
	$(MAKE) hooks

env:
	@test -e .env || cp .env.example .env

hooks:
	$(LEFTHOOK) install

db-up: ## Start the database and wait until it is ready
	docker compose up --detach --wait

db-stop: ## Stop the database and keep its data
	docker compose stop

migrate: db-up ## Apply the database migrations
	$(MAKE) -C backend migrate

ingest: migrate ## Ingest a document: make ingest file=book.pdf subject="Mathematics"
	$(MAKE) -C backend ingest file="$(abspath $(file))" subject="$(subject)"

run: ## Start all parts, reload on change, and stop all on Ctrl+C
	@trap 'docker compose stop' EXIT; trap 'exit 130' INT TERM; \
	$(MAKE) migrate && $(MAKE) --jobs=3 sandbox-check dev-backend dev-frontend

deploy: ## Build the frontend, start the app without reload, and stop all on Ctrl+C
	$(MAKE) -C frontend build
	@trap 'docker compose stop' EXIT; trap 'exit 130' INT TERM; \
	$(MAKE) migrate && $(MAKE) sandbox-check && $(MAKE) -C backend deploy

dev-backend:
	$(MAKE) -C backend dev

dev-frontend:
	$(MAKE) -C frontend dev

sandbox-check:
	@$(MAKE) -s --no-print-directory -C backend sandbox-check

api-types: ## Generate the frontend API types from the backend
	@set -e; schema=$$(mktemp); trap 'rm -f "$$schema"' EXIT; \
	$(MAKE) -s --no-print-directory -C backend openapi > "$$schema"; \
	cd frontend && pnpm --silent api-types < "$$schema"

api-types-check: api-types
	git diff --exit-code -- frontend/src/api/schema.d.ts

check: ## Run all checks and change no files
	$(MAKE) -C backend check
	$(MAKE) -C frontend check

fix: ## Format the code and fix lint errors
	$(MAKE) -C backend fix
	$(MAKE) -C frontend fix

test: db-up ## Run the backend and frontend tests
	$(MAKE) -C backend test
	$(MAKE) -C frontend test

test-e2e: migrate ## Run the end-to-end tests
	$(MAKE) -C frontend test-e2e
