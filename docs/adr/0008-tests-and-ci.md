# 0008: Tests and CI

## Context

The tests must find errors in migrations and vector queries, and in the connection between the parts.

## Decision

- pytest for the backend. The tests create a separate database in the same PostgreSQL server, apply the real migrations, and delete the database at the end.
- Vitest for frontend stores and components.
- Playwright with Chromium for tests of the full application.
- GitHub Actions runs the checks, all tests and the frontend build on pull requests, and on pushes to `main` and `dev`. It uses the same `make` commands as contributors.
- CI does not check commit messages.

## Consequences

- The backend tests need the database container.
- A contributor can bypass the hooks, but CI finds the check errors. It does not find an incorrect commit message.
