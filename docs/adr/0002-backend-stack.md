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

### Access

- The app has no login, and its server listens only on the local computer. A website in the browser of the user must not reach it.
- The API accepts only the host names `localhost`, `127.0.0.1` and `[::1]`, and those in `ALLOWED_HOSTS`. This prevents DNS rebinding.
- A request that can change data and has an `Origin` header must come from one of these hosts. The port can be different, because the development proxy has its own port.
- The development proxy sends its own `Host` to the API. Vite examines the `Host` of the browser.
- The body of a request has a maximum of 64 KiB. The routes for documents and drawings have their own limits.
- A value that PostgreSQL refuses, for example the character U+0000 or an id that is too large, gives the status 422.

## Consequences

- A device in the local network can change data only if the address of the app is in `ALLOWED_HOSTS`.
- A program without an `Origin` header, for example curl, has access from the local computer.
- One process can wait for many slow model requests at the same time.
- A blocking call in an async function stops all requests. The ruff `ASYNC` rules find some of these calls.
- The SQLModel documentation does not describe async sessions. Use the SQLAlchemy async documentation.
