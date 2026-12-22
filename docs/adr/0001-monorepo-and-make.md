# 0001: Monorepo with Make commands

## Context

The frontend and the backend change together. Contributors need the same short commands for both parts.

## Decision

- One repository contains `backend/` and `frontend/`.
- Each part has its own Makefile. The root Makefile calls them, and adds the commands that involve more than one part.
- One `.env` file in the root configures the database, the backend and the frontend servers. `.env.example` is its template.
- docker-compose runs only the database. The backend and the frontend run directly on the computer.
- `make run` starts all parts and reloads them on a change. `make deploy` builds the frontend, and starts one process that gives the built frontend and the API. Ctrl+C stops all parts.
- `APP_HOST` and `FRONTEND_PORT` are the address of the app for both commands. `APP_HOST` is an IP address, and its default is 127.0.0.1. The backend port of `make run` is always on 127.0.0.1.
- A failed build or migration stops `make deploy` before the app starts.
- Contributors branch from `dev`. Maintainers merge `dev` into `main` for a release.

## Consequences

- Reload is fast, because the servers do not run in containers.
- Contributors must install uv, Node.js and pnpm.
- `make deploy` operates until the user stops it. It does not start again with the computer.
- A new build replaces the files of a deployed app that operates at that time.
