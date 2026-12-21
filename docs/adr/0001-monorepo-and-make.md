# 0001: Monorepo with Make commands

## Context

The frontend and the backend change together. Contributors need the same short commands for both parts.

## Decision

- One repository contains `backend/` and `frontend/`.
- Each part has its own Makefile. The root Makefile calls them, and adds the commands that involve more than one part.
- One `.env` file in the root configures the database, the backend and the frontend servers. `.env.example` is its template.
- docker-compose runs only the database. The backend and the frontend run directly on the computer.
- `make run-all` starts all parts, and Ctrl+C stops them.
- Contributors branch from `dev`. Maintainers merge `dev` into `main` for a release.

## Consequences

- Reload is fast, because the servers do not run in containers.
- Contributors must install uv, Node.js and pnpm.
- There is no production deployment yet.
