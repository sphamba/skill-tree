# 0002: Backend stack

## Context

The backend gives an HTTP API, stores data in PostgreSQL, and calls model services that can answer slowly.

## Decision

- Python 3.14, with uv for the packages.
- FastAPI, with uvicorn as the server. All API routes start with `/api`.
- SQLModel for tables, and Alembic for migrations.
- Async database sessions with psycopg 3. The application and Alembic use the same driver.
- pydantic-settings reads `.env` with python-dotenv. Environment variables override the file.
- The `api` package has `views/` for routes, `services/` for logic, and `models/` for tables.

## Consequences

- One process can wait for many slow model requests at the same time.
- A blocking call in an async function stops all requests. The ruff `ASYNC` rules find some of these calls.
- The SQLModel documentation does not describe async sessions. Use the SQLAlchemy async documentation.
