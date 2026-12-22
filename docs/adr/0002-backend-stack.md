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

- The app has no login. It listens only on the local computer, unless `APP_HOST` has a different address. A website in the browser of the user must not reach it.
- The app accepts each IP address, `localhost`, and the names in `ALLOWED_HOSTS`. This prevents DNS rebinding, because an attack needs a name. Vite and the backend use the same variable.
- A request that can change data and has an `Origin` header must come from the host of its `Host` header. The port can be different, because a reverse proxy can remove it.
- The development proxy keeps the `Host` header of the browser. A reverse proxy must also keep it.
- The body of a request has a maximum of 64 KiB. The routes for documents and drawings have their own limits.
- A value that PostgreSQL refuses, for example the character U+0000 or an id that is too large, gives the status 422.

### Built frontend

- `python -m api.deploy` adds the built frontend to the API, with `frontend()` of FastAPI. `api.main` contains only the API, so development and tests do not use a build.
- An address that is not a file gives `index.html`, because the frontend has its own routes. An unknown address in `/api` or `/assets` gives the status 404.
- The browser keeps the files in `/assets` for one year, because their names contain a hash. It asks for `index.html` each time, so a new build is visible immediately.
- gzip compresses the text files of the frontend. It does not compress the JSON of the API.
- The Content-Security-Policy is in `index.html`, so it does not depend on the server.
- The process reserves its port before it continues interrupted work. Thus, a second process on the same port stops and does no work.

## Consequences

- Each device that can reach `APP_HOST` can read and change all data.
- A program without an `Origin` header, for example curl, has access from the local computer.
- One process can wait for many slow model requests at the same time.
- A blocking call in an async function stops all requests. The ruff `ASYNC` rules find some of these calls.
- The SQLModel documentation does not describe async sessions. Use the SQLAlchemy async documentation.
