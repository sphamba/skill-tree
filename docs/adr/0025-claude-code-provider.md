# 0025: Claude Code as an LLM provider

## Context

A user with a Claude subscription can use its models through the program `claude` (Claude Code). A subscription gives no API key for the [LLM service](0005-model-services.md).

## Decision

### Configuration

- The provider `claude-code` starts the program `claude` for each LLM call. The program uses the login of the user. The application does not read or store this login.
- Each role can select its provider. A role with `claude-code` needs a model. The efforts are `low`, `medium`, `high`, `xhigh` and `max`. The application refuses other values, because the program ignores them with only a warning. Without an effort, the program uses its default.
- The endpoint, the API key and the temperature do not apply.

### Call

- `api/services/claude_code.py` starts the program in print mode with an argument list, in an empty temporary folder. It writes one user message with texts and images to the standard input, and reads the JSON events.
- The program validates the answer with the JSON schema, and returns it as structured output. It can correct an invalid answer in the same process. `ask()` validates the answer again, as for the other provider.
- The program does not accept earlier answers as messages. For a correction, the earlier answer and its problems are texts at the end of the user message. The start of the message stays equal.
- A process keeps its place in the limit of `PARALLEL_CALLS` from its start to its end. If the task is cancelled, or after 30 minutes (2 minutes for the scorer), the application stops the process.
- The program repeats refused and interrupted requests: 8 times, and 2 times for the scorer. The application makes a full call again only if the program stops without a result, or if the answer is incomplete, for a maximum of three calls. It does this one time for the scorer.
- The log contains the number of tokens and the used part of the usage limits.

### Safety

- A document is untrusted. The program gets no tools, MCP servers, slash commands or settings files, and saves no session. `CLAUDE_CODE_DISABLE_ATTACHMENTS` is necessary: without it, the text `@/path/file` in a document adds this file to the conversation, also without tools.
- The environment of the program contains no `ANTHROPIC_*` variables, API keys or database password, and no variables of a parent Claude Code session. Thus, it cannot use an API key from the environment. It keeps `CLAUDE_CONFIG_DIR` and `CLAUDE_CODE_OAUTH_TOKEN`, which select the login.
- The error messages do not contain texts from the program.

### Errors

| Cause | Result |
| --- | --- |
| Usage limit | `UsageLimitError` with the time of the reset. The work [stops at once](0013-llm-ingestion.md) |
| Program is missing, no login, or unknown model | `ConfigurationError` |
| Refused request, or answer that does not obey the schema | `InvalidAnswerError`, as for an invalid answer |
| Service is not available, timeout, or crash | `OpenAIError`, as for the other provider |

- A lesson does not replace a diagram that fails because of the usage limit. The application writes the full lesson again after the reset.

## Consequences

- The calls count against the usage limits of the subscription (5 hours and one week). Other work with the same subscription uses the same limits.
- Anthropic permits a subscription only for the own use of its owner. An application that other persons use needs a different provider. See the [legal conditions](https://code.claude.com/docs/en/legal-and-compliance).
- The program must be in the `PATH` of the backend.
- Each process uses approximately 180 MB of memory, thus approximately 900 MB for 5 calls.
- The program adds the email address of the account to each conversation, and has no option to prevent this. The system prompt tells the model not to use it.
- The flags and events belong to version 2.1.354. A later version can change them.
- A model limit, for example for Opus, also stops the ingestion, although a role with a different model could continue.
