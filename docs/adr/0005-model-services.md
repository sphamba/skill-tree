# 0005: LLM, embedding and reranker services

## Context

The application must work with different model providers, hosted or local.

## Decision

- Each of the three services has its own endpoint, model and API key variables. The LLM also has an effort variable.
- The LLM service uses the Chat Completions API through the `openai` library, because most compatible servers support this API. It sends `reasoning_effort` only when `LLM_EFFORT` has a value.
- The orchestrator of the ingestion can use a different model and effort at the same endpoint. A variable without a value uses the LLM value.
- Structured answers use the `json_schema` response format. The code also validates them, because not all servers enforce the schema.
- The embedding service uses the `openai` library. It rejects vectors that do not have 4096 dimensions.
- The reranker service sends an HTTP request in the Cohere and Jina format, because the `openai` library has no rerank function.
- All variables are optional. A call to a service without configuration raises an error.

## Consequences

- Contributors can start the application without a model provider.
- The embedding model must return 4096 dimensions. A different size needs a code change and a migration.
- The ingestion, and the correction of drawings and handwritten answers, need an LLM that accepts images.
- A reranker with a different format, such as Hugging Face TEI, needs a code change.
