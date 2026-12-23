# 0005: LLM, embedding and reranker services

## Context

The application must work with different model providers, hosted or local.

## Decision

- Each of the three services has its own endpoint, model and API key variables. The LLM also has an effort variable.
- `LLM_PROVIDER` selects how the application calls the LLM: `openai` (default) or `claude-code`. This record describes `openai`. [0025](0025-claude-code-provider.md) describes the differences of `claude-code`.
- The LLM service uses the Chat Completions API through the `openai` library, because most compatible servers support this API. It sends `reasoning_effort` only when an effort is set.
- Each LLM call has one of six roles:

  | Role | Function | Variables |
  | --- | --- | --- |
  | Reader | Reads the pages and formulas of a document | `READER_*` |
  | Orchestrator | Builds the skill tree from the page results | `ORCHESTRATOR_*` |
  | Writer | Writes concept descriptions, [lessons](0017-lessons.md), exercises and their scripts | `WRITER_*` |
  | Drawer | Makes the [drawings](0014-drawings.md) | `DRAWER_*` |
  | Recipe | Writes the [variants](0022-exercise-variants.md) of exercises without a script | `RECIPE_*` |
  | Scorer | Scores the texts and drawings of a learner, and reads drawings of [numbers and formulas](0023-number-and-formula-answers.md) | `SCORER_*` |

- Each role has its own optional provider, endpoint, API key, model and effort. A variable without a value uses the `LLM_*` value.
- A role with a provider that is different from `LLM_PROVIDER` uses no other `LLM_*` value, because these values belong to a different service.
- `LLM_API_KEY` is only for `LLM_ENDPOINT`. If a role has its own endpoint, the application sends only the key of the role.
- The LLM service sends its answer as a stream. In a test with a hosted service, calls without a stream failed after 120 seconds with the status 504, and calls with a stream continued for more than 160 seconds.
- Structured answers use the `json_schema` response format. The code also validates them, because not all servers enforce the schema.
- `PARALLEL_CALLS` is one limit for the calls of the backend process to all services: all LLM roles, embeddings and reranker. The default is 5, because some hosted services refuse more calls of one user.
- The limit is in the HTTP transport of the clients, in `api/services/calls.py`. Each request has its own place, so a call cannot wait for a different call that waits for a place. A stream keeps its place until its end. A call that waits before a new attempt has no place during this time.
- A free place goes to the call with the highest priority: first the calls that a learner waits for (the score of an answer, the text of a drawing, and the approval of a draft), then the lessons that a learner requested and the variants of exercises, then the ingestions. A running call is not stopped, so an answer can wait for the end of one call.
- The scorer uses the temperature 0, so that the same answer gets almost always the same score. If the model refuses the parameter, the application sends the call again without it. The other roles use the default of the model.
- A call waits and tries again for approximately 45 seconds after a connection error, a timeout, or the status 5xx. After the status 429 (busy), it tries again for up to approximately 10 minutes. The scorer tries again only two times, because the learner waits.
- An answer can have a maximum of 32,000 tokens, with the reasoning, because the LLM sometimes writes an answer that does not end. The parameter is `max_completion_tokens`. If the model refuses it, the application sends the call again without it.
- If a stream stops before its end, reaches this maximum or has an invalid event, the application makes the full call again, for a maximum of three calls. The scorer does not do this.
- `ask()` refuses control characters and tabs in the texts of an answer, and line breaks in the name of a LaTeX command. They show that the LLM wrote a backslash of LaTeX only one time in JSON, for example `\frac` as a form feed and `rac`. PostgreSQL also refuses U+0000. This check is not for drawings, because an SVG has no LaTeX and can contain tabs. The LLM gets the problem and corrects its answer.
- `ask()` also refuses a formula with two backslashes before a command, for example `\\mu`, because the LLM escaped it two times. `\\` is also a line break, so there are limits. One letter after `\\` is always valid. In a formula with `\begin` or `\substack`, only a name with a brace, for example `\\frac{`, is refused. There, `\\mu` can be a new line with a product, so the application accepts it.
- The embedding service uses the `openai` library. The texts go in batches of 32. It rejects vectors that do not have 4096 dimensions.
- The reranker service sends an HTTP request in the Cohere and Jina format, because the `openai` library has no rerank function.
- All variables are optional. A call to a service without configuration raises an error.

## Consequences

- The command `make ingest` is a separate process, so it has its own limit.
- Contributors can start the application without a model provider.
- The LLM server must support streams.
- At the start of a line in a block equation, the code cannot see the difference between a damaged `\nu`, `\ne` or `\ni` and a variable. It accepts the text.
- The embedding model must return 4096 dimensions. A different size needs a code change and a migration.
- The reader, the writer, the drawer and the scorer need an LLM that accepts images.
- If `LLM_EFFORT` has a value, a role with the same provider cannot omit the effort. It can only use a different value.
- A reranker with a different format, such as Hugging Face TEI, needs a code change.
