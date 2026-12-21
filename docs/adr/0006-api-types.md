# 0006: Generated API types

## Context

The frontend types must agree with the backend API.

## Decision

- FastAPI produces the OpenAPI schema. `openapi-typescript` converts it to `frontend/src/api/schema.d.ts`.
- `make api-types` does this without a server or a database.
- The file is in git. The `pre-commit` hook generates and stages it when the backend changes.
- CI fails if the file is not up to date.

## Consequences

- An API change that breaks the frontend causes a type error in the same commit.
- A commit that changes the backend needs the frontend dependencies.
