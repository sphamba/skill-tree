import json
import logging
import re
from collections.abc import AsyncIterable, Awaitable, Callable, Iterable, Iterator
from inspect import isawaitable
from typing import Annotated, Any, Literal, cast

from openai import (
    APIError,
    BadRequestError,
    RateLimitError,
    UnprocessableEntityError,
    omit,
)
from openai.types.chat import ChatCompletionChunk, ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat
from openai.types.shared_params import ReasoningEffort
from pydantic import AfterValidator, BaseModel

from api.config import get_settings
from api.services.openai_client import MAX_RETRIES, openai_client

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
# A busy service can refuse a call for minutes, while it does the calls of other users.
# Each round has all the retries of the library, which is approximately 45 seconds.
BUSY_ROUNDS = 15
# The library does not repeat a call that stops after the start of its stream.
STREAM_ATTEMPTS = 3
# Some answers do not end. This is more than the longest correct answers need.
MAX_OUTPUT_TOKENS = 32_000

type Role = Literal["reader", "orchestrator", "writer", "drawer", "recipe", "scorer"]


class InvalidAnswerError(ValueError):
    pass


async def complete(
    messages: Iterable[ChatCompletionMessageParam],
    *,
    role: Role,
    response_format: ResponseFormat | None = None,
) -> str:
    settings = get_settings()
    endpoint, api_key, model, effort = (
        getattr(settings, f"{role}_{name}")
        for name in ("endpoint", "api_key", "model", "effort")
    )
    if not endpoint:
        endpoint = settings.require("llm_endpoint")
        # The general key must not go to the endpoint of a role.
        api_key = api_key or settings.llm_api_key
    model = model or settings.require("llm_model")
    effort = effort or settings.llm_effort
    # A learner waits for the scorer, so it must fail fast.
    max_retries, rounds, streams = (
        (2, 1, 1) if role == "scorer" else (MAX_RETRIES, BUSY_ROUNDS, STREAM_ATTEMPTS)
    )
    options: dict[str, Any] = {"max_completion_tokens": MAX_OUTPUT_TOKENS}
    if role == "scorer":
        # The same answer of a learner must get the same score.
        options["temperature"] = 0
    async with openai_client(endpoint, api_key, max_retries) as client:
        while True:
            try:
                # A stream sends data immediately. Without it, a gateway can stop a
                # long call.
                chunks = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    reasoning_effort=cast(ReasoningEffort, effort) if effort else omit,
                    response_format=response_format or omit,
                    stream=True,
                    stream_options={"include_usage": True},
                    **options,
                )
            except (BadRequestError, UnprocessableEntityError) as error:
                # Some models accept only their default temperature or a lower limit.
                refused = [name for name in options if name in str(error)]
                if not refused:
                    raise
                for name in refused:
                    del options[name]
                continue
            except RateLimitError:
                rounds -= 1
                if not rounds:
                    raise
                logger.info("The LLM service is busy. The %s waits.", role)
                continue
            try:
                async with chunks:
                    text = await _read(chunks, f"{model} ({role})")
                break
            except (APIError, InvalidAnswerError) as error:
                streams -= 1
                if not streams:
                    raise
                logger.info("The stream for the %s stopped: %s", role, error)
    if not text:
        raise InvalidAnswerError("The LLM returned no text.")
    return text


async def _read(chunks: AsyncIterable[ChatCompletionChunk], name: str) -> str:
    """Return the text of a complete stream."""
    text, finish_reason = "", None
    try:
        async for chunk in chunks:
            if usage := chunk.usage:
                logger.info(
                    "%s: %d input and %d output tokens",
                    name,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                )
            for choice in chunk.choices:
                text += choice.delta.content or ""
                finish_reason = choice.finish_reason or finish_reason
    except (ValueError, TypeError, AttributeError) as error:
        # The library does not validate the events.
        raise InvalidAnswerError("The LLM service sent an invalid event.") from error
    if finish_reason is None:
        raise InvalidAnswerError("The LLM returned only a part of its answer.")
    if finish_reason == "length":
        raise InvalidAnswerError("The answer of the LLM is too long.")
    return text


# A single backslash before b, f, n, r or t in JSON makes one of these characters.
CONTROL_CHARACTER = re.compile(r"[\x00-\x09\x0b\x0c\x0e-\x1f]|\r(?!\n)")
FORMULA = re.compile(r"(?<!\\)(\$\$?)(.+?)(?<!\\)\1(?!\d)", re.DOTALL)
# The names of the LaTeX commands that start with n, without this letter
BROKEN_COMMAND = re.compile(
    r"\n(?:abla|atural|cong|earrow|eg|eq|exists|geq|geqslant|gtr|[Ll]eftarrow"
    r"|[Ll]eftrightarrow|leq|leqslant|less|mid|olimits|onumber|ot|otin|parallel|prec"
    r"|preceq|[Rr]ightarrow|sim|subseteq|succ|succeq|supseteq|warrow)(?![A-Za-z])"
)
# \ne, \ni and \nu look like a new line with a variable.
BROKEN_SHORT_COMMAND = re.compile(r"\n[eiu](?![A-Za-z])")
BACKSLASH_PROBLEM = "In JSON, write each backslash of LaTeX two times."


def check_formula(latex: str) -> str:
    has_lines = r"\begin{" in latex or latex[:1] == latex[-1:] == "\n"
    if BROKEN_COMMAND.search(latex) or (
        not has_lines and BROKEN_SHORT_COMMAND.search(latex)
    ):
        raise ValueError(
            f"The formula {latex!r} has a line break in a command. {BACKSLASH_PROBLEM}"
        )
    return latex


Latex = Annotated[str, AfterValidator(check_formula)]
"""A formula without $ signs in an LLM answer."""


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for item in value.values() if isinstance(value, dict) else value:
            yield from _texts(item)


def check_texts(answer: object) -> None:
    """Refuse JSON texts with damaged LaTeX. Control characters usually show it."""
    for text in _texts(answer):
        if match := CONTROL_CHARACTER.search(text):
            part = text[max(0, match.start() - 10) : match.end() + 10]
            raise ValueError(
                f"The text {part!r} has a control character. {BACKSLASH_PROBLEM} "
                "Do not use tabs."
            )
        for sign, formula in FORMULA.findall(text):
            # An amount of money in one paragraph can look like the start of a formula.
            if sign == "$$" or "\n\n" not in formula:
                check_formula(formula)
                is_money = formula[0].isdecimal() and "\\" not in formula
                if sign == "$" and formula != formula.strip() and not is_money:
                    raise ValueError(
                        f"The formula {formula!r} starts or ends with a space, so it "
                        "does not show. Write no $ sign in a formula."
                    )
                braces = re.sub(r"\\.", "", formula)
                if braces.count("{") != braces.count("}"):
                    raise ValueError(f"The formula {formula!r} misses a brace.")


async def ask[T: BaseModel, R](
    messages: Iterable[ChatCompletionMessageParam],
    answer_type: type[T],
    accept: Callable[[T], R | Awaitable[R]],
    *,
    role: Role,
    has_formulas: bool = True,
) -> R:
    """Get a JSON answer and convert it with accept.

    A ValueError from accept goes back to the LLM, so that it can correct its answer.
    All fields of the answer type must be required, because some servers refuse
    optional fields.
    """
    conversation = list(messages)
    response_format: ResponseFormat = {
        "type": "json_schema",
        "json_schema": {
            "name": answer_type.__name__,
            "strict": True,
            "schema": answer_type.model_json_schema(),
        },
    }
    problem = ""
    for _ in range(MAX_ATTEMPTS):
        text = await complete(conversation, role=role, response_format=response_format)
        try:
            answer = answer_type.model_validate_json(text)
            if has_formulas:
                check_texts(json.loads(text))
            result = accept(answer)
            return await result if isawaitable(result) else result
        except ValueError as error:
            problem = str(error)
        logger.info("The LLM must correct its answer: %s", problem)
        conversation += [
            {"role": "assistant", "content": text},
            {
                "role": "user",
                "content": f"Your answer has these problems:\n{problem}\n\n"
                "Send the full corrected answer.",
            },
        ]
    raise InvalidAnswerError(f"The answer of the LLM is not valid: {problem}")
