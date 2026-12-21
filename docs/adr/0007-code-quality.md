# 0007: Code checks and git hooks

## Context

All contributors must get the same results from the same checks.

## Decision

| Part | Format | Lint | Types |
| --- | --- | --- | --- |
| Backend | ruff | ruff | ty |
| Frontend | oxfmt | oxlint, ESLint | vue-tsc |

- oxlint checks scripts. ESLint checks only Vue template rules, because oxlint does not read templates.
- lefthook runs the git hooks from `lefthook.yml` in the root. The hooks fix and stage files, and run no tests.
- commitlint enforces Conventional Commits.
- npx runs the frontend and root tools. uvx runs the backend tools, through `backend/Makefile`. All versions are pinned.

## Consequences

- The root needs no `package.json`.
- The lefthook version is in `lefthook.yml` and the root `Makefile`, and must agree.
- The frontend has two linters until oxlint supports template rules.
- oxfmt has no stable release yet, so an update can change the format of many files.
