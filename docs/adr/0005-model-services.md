# 0005: LLM, embedding and reranker services

## Context

The application must work with different model providers, hosted or local.

## Decision

- Each of the three services has its own endpoint, model and API key variables. The LLM also has an effort variable.
- The LLM service uses the Chat Completions API through the `openai` library, because most compatible servers support this API. It sends `reasoning_effort` only when an effort is set.
- Each LLM call has one of five roles:

  | Role | Function | Variables |
  | --- | --- | --- |
  | Reader | Reads the pages and formulas of a document | `READER_*` |
  | Orchestrator | Builds the skill tree from the page results | `ORCHESTRATOR_*` |
  | Writer | Writes concept descriptions, exercises and [drawings](0014-drawings.md) | `WRITER_*` |
  | Recipe | Makes questions from exercise recipes. No code uses it yet. | `RECIPE_*` |
  | Scorer | Scores the texts and drawings of a learner | `SCORER_*` |

- Each role has its own optional endpoint, API key, model and effort. A variable without a value uses the `LLM_*` value.
- `LLM_API_KEY` is only for `LLM_ENDPOINT`. If a role has its own endpoint, the application sends only the key of the role.
- Structured answers use the `json_schema` response format. The code also validates them, because not all servers enforce the schema.
- The embedding service uses the `openai` library. It rejects vectors that do not have 4096 dimensions.
- The reranker service sends an HTTP request in the Cohere and Jina format, because the `openai` library has no rerank function.
- All variables are optional. A call to a service without configuration raises an error.

## Consequences

- Contributors can start the application without a model provider.
- The embedding model must return 4096 dimensions. A different size needs a code change and a migration.
- The reader, the writer and the scorer need an LLM that accepts images.
- If `LLM_EFFORT` has a value, a role cannot omit the effort. It can only use a different value.
- A reranker with a different format, such as Hugging Face TEI, needs a code change.
