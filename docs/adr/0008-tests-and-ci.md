# 0008: Tests and CI

## Context

The tests must find errors in migrations and vector queries, and in the connection between the parts.

## Decision

- pytest for the backend. The tests create a separate database in the same PostgreSQL server, apply the real migrations, and delete the database at the end.
- Vitest for the logic and the components of the frontend.
- Playwright with Chromium for tests of the pages. The tests supply the answers of the API, so that they need no model service and do not change the database. One test reads the data of the backend.
- GitHub Actions runs the checks, all tests and the frontend build on pull requests, and on pushes to `main` and `dev`. It uses the same `make` commands as contributors.
- CI installs bubblewrap and turns off the AppArmor restriction of user namespaces, so that the tests of the [sandbox](0019-script-sandbox.md) run. In CI, a sandbox that does not work is an error. On other computers, these tests are skipped.
- CI does not check commit messages.

## Consequences

- The backend tests need the database container.
- A contributor can bypass the hooks, but CI finds the check errors. It does not find an incorrect commit message.
