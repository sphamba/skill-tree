# Architecture decision records

Each file records one decision and its reasons. The records always describe the current implementation. A record of a decision without an implementation says so in a Status section.

## Rules

- When a decision changes, edit its record in the same pull request as the code. Git keeps the history.
- When a decision no longer applies, delete its record and its line in this list.
- For a new decision, use the next number and the sections Context, Decision and Consequences.

## Records

| Number | Decision |
| --- | --- |
| [0001](0001-monorepo-and-make.md) | Monorepo with Make commands |
| [0002](0002-backend-stack.md) | Backend stack |
| [0003](0003-frontend-stack.md) | Frontend stack |
| [0004](0004-database.md) | PostgreSQL with VectorChord |
| [0005](0005-model-services.md) | LLM, embedding and reranker services |
| [0006](0006-api-types.md) | Generated API types |
| [0007](0007-code-quality.md) | Code checks and git hooks |
| [0008](0008-tests-and-ci.md) | Tests and CI |
| [0009](0009-license.md) | GPL-3.0-or-later license |
| [0010](0010-data-model.md) | Data model |
| [0011](0011-file-storage.md) | File storage |
| [0012](0012-document-ingestion.md) | Document conversion with docling |
| [0013](0013-llm-ingestion.md) | Ingestion with an LLM orchestrator |
| [0014](0014-drawings.md) | SVG drawings and icons |
| [0015](0015-frontend-style.md) | Frontend style |
| [0016](0016-markdown-and-equations.md) | Markdown and equations |
| [0017](0017-lessons.md) | Lessons |
| [0018](0018-skill-tree-display.md) | Skill tree display |
| [0019](0019-script-sandbox.md) | Sandbox for scripts |
| [0020](0020-repetition.md) | Repetition of completed concepts |
| [0021](0021-motion.md) | Motion |
| [0022](0022-exercise-variants.md) | Variants of exercises |
| [0023](0023-number-and-formula-answers.md) | Number and formula answers |
| [0024](0024-writing-style.md) | Writing style and glossary |
| [0025](0025-claude-code-provider.md) | Claude Code as an LLM provider |
