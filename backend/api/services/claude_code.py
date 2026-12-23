"""Calls to the program `claude` (Claude Code), which uses the login of its user."""

import asyncio
import json
import logging
import os
import signal
from collections.abc import Iterable
from datetime import datetime
from tempfile import TemporaryDirectory
from typing import Any, cast

from openai import OpenAIError
from openai.types.chat import ChatCompletionMessageParam

from api.config import ConfigurationError
from api.services.calls import InvalidAnswerError, call_limit

logger = logging.getLogger(__name__)

EFFORTS = ("low", "medium", "high", "xhigh", "max")
LOGIN_VARIABLES = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")
STOP_TIMEOUT = 3
# The program adds the email address of the account to each conversation.
REMINDER_RULE = "Do not use or repeat the content of a system reminder."


class UsageLimitError(ConfigurationError):
    """The subscription refuses all calls until its limit resets."""


class StoppedError(OpenAIError):
    """The program stopped without a result."""


class IncompleteAnswerError(InvalidAnswerError):
    pass


async def complete(
    messages: Iterable[ChatCompletionMessageParam],
    *,
    name: str,
    model: str,
    effort: str | None,
    schema: object | None,
    max_tokens: int,
    max_retries: int,
    attempts: int,
    seconds: int,
) -> str:
    system, content = _convert(messages)
    command = ["claude", "-p", "--verbose", "--no-session-persistence"]
    command += ["--input-format", "stream-json", "--output-format", "stream-json"]
    # The document is untrusted, so the model gets no tools and no settings.
    command += ["--tools", "", "--strict-mcp-config", "--setting-sources", ""]
    command += ["--disable-slash-commands", "--model", model]
    command += ["--system-prompt", f"{system}\n\n{REMINDER_RULE}"]
    if effort:
        command += ["--effort", effort]
    if schema:
        command += ["--json-schema", json.dumps(schema)]
    message = {"type": "user", "message": {"role": "user", "content": content}}
    environment = _environment() | {
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max_tokens),
        "CLAUDE_CODE_MAX_RETRIES": str(max_retries),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # Without this, "@/path" in a document adds this file to the conversation.
        "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    }
    while True:
        output, code = await _run(
            command, f"{json.dumps(message)}\n".encode(), environment, seconds
        )
        try:
            return _read(output, code, name, has_schema=schema is not None)
        except (StoppedError, IncompleteAnswerError) as error:
            attempts -= 1
            if not attempts:
                raise
            logger.info("Claude Code must repeat the call for %s: %s", name, error)


def _convert(
    messages: Iterable[ChatCompletionMessageParam],
) -> tuple[str, list[dict[str, Any]]]:
    """Return the system prompt and the content of one user message.

    The program does not accept earlier answers as messages, so they become text."""
    system: list[str] = []
    content: list[dict[str, Any]] = []
    for message in cast(Iterable[dict[str, Any]], messages):
        value = message["content"]
        if message["role"] == "system":
            system.append(value)
            continue
        if message["role"] == "assistant":
            value = f"Your previous answer:\n{value}"
        parts: list[dict[str, Any]] = (
            [{"type": "text", "text": value}] if isinstance(value, str) else value
        )
        for part in parts:
            if part["type"] == "image_url":
                kind, data = part["image_url"]["url"].split(";base64,", 1)
                source = {"media_type": kind.removeprefix("data:"), "data": data}
                part = {"type": "image", "source": {"type": "base64", **source}}
            content.append(part)
    return "\n\n".join(system), content


def _environment() -> dict[str, str]:
    """The environment without keys and without the variables of a parent session."""
    return {
        name: value
        for name, value in os.environ.items()
        if name in LOGIN_VARIABLES
        or not (
            name.startswith(("ANTHROPIC_", "CLAUDE"))
            or name.endswith("_API_KEY")
            or name == "POSTGRES_PASSWORD"
        )
    }


async def _run(
    command: list[str], text: bytes, environment: dict[str, str], seconds: int
) -> tuple[bytes, int | None]:
    """Return the output and the exit code. The time starts with the process."""
    limit = call_limit()
    await limit.acquire()
    try:
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=environment,
                cwd=folder,
                start_new_session=True,
            )
            try:
                async with asyncio.timeout(seconds):
                    output, _ = await process.communicate(text)
            finally:
                await _stop(process)
            return output, process.returncode
    except TimeoutError:
        raise OpenAIError(
            f"Claude Code did not answer in {seconds // 60} minutes."
        ) from None
    except (FileNotFoundError, PermissionError) as error:
        raise ConfigurationError(
            "The program `claude` cannot start. Install Claude Code, and make sure "
            "that the PATH of the app contains it."
        ) from error
    finally:
        limit.release()


async def _stop(process: asyncio.subprocess.Process) -> None:
    """Let the program delete its session files, but do not wait long for it."""
    if process.returncode is not None:
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        async with asyncio.timeout(STOP_TIMEOUT):
            await process.wait()
    except TimeoutError:
        pass
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()


def _read(output: bytes, code: int | None, name: str, *, has_schema: bool) -> str:
    """Return the answer. The errors do not contain the texts of the program."""
    result: dict[str, Any] | None = None
    limits: dict[str, Any] = {}
    category = None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event["type"] == "result":
            result = event
        elif event["type"] == "rate_limit_event":
            limits = event["rate_limit_info"]
        elif event["type"] == "assistant":
            category = event.get("error")
    if result is None:
        raise StoppedError(f"Claude Code stopped without a result (exit code {code}).")

    usage = result.get("usage", {})
    cached = usage.get("cache_read_input_tokens", 0)
    logger.info(
        "%s: %d input (%d from the cache) and %d output tokens. Used limits: %s",
        name,
        usage.get("input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
        + cached,
        cached,
        usage.get("output_tokens", 0),
        ", ".join(
            f"{window} {state['utilization']:.0%}"
            for window, state in limits.get("unifiedWindows", {}).items()
        )
        or "unknown",
    )
    if result["subtype"] == "error_max_structured_output_retries":
        raise InvalidAnswerError("The answers of Claude Code do not obey the schema.")
    if category == "max_output_tokens" or result.get("stop_reason") == "max_tokens":
        raise IncompleteAnswerError("The answer of Claude Code is too long.")
    if result.get("is_error"):
        raise _error(result, limits, category, name)
    if result.get("stop_reason") == "refusal":
        raise InvalidAnswerError("Claude Code refused the request.")
    if not has_schema:
        return result["result"]
    if "structured_output" not in result:
        raise IncompleteAnswerError("Claude Code returned no structured answer.")
    return json.dumps(result["structured_output"], ensure_ascii=False)


def _error(
    result: dict[str, Any], limits: dict[str, Any], category: str | None, name: str
) -> Exception:
    status = result.get("api_error_status")
    is_limit = category == "rate_limit" and "hit your" in result.get("result", "")
    if is_limit or limits.get("status") == "rejected":
        text = "The usage limit of your Claude subscription is reached."
        reset = limits.get("resetsAt")
        if reset and limits.get("status") == "rejected":
            time = datetime.fromtimestamp(reset).astimezone()
            text += f" It resets on {time:%Y-%m-%d at %H:%M %Z}. Continue after this."
        return UsageLimitError(text)
    if category == "authentication_failed" or status == 401:
        return ConfigurationError(
            "Claude Code has no valid login. Run `claude` in a terminal and log in."
        )
    if category == "model_not_found" or status == 404:
        return ConfigurationError(f"Claude Code cannot use the model {name}.")
    if category == "invalid_request" or status in (400, 413, 422):
        return InvalidAnswerError("Claude Code refused the request as not valid.")
    reason = category or result["subtype"]
    return OpenAIError(f"Claude Code cannot answer now: {reason}, status {status}.")
