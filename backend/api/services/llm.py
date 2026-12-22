import logging
from collections.abc import Callable, Iterable
from typing import Literal, cast

from openai import RateLimitError, omit
from openai.types.chat import ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat
from openai.types.shared_params import ReasoningEffort
from pydantic import BaseModel

from api.config import get_settings
from api.services.openai_client import MAX_RETRIES, openai_client

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
# A busy service can refuse a call for minutes, while it does the calls of other users.
# Each round has all the retries of the library, which is approximately 45 seconds.
BUSY_ROUNDS = 15

type Role = Literal["reader", "orchestrator", "writer", "recipe", "scorer"]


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
    max_retries, rounds = (2, 1) if role == "scorer" else (MAX_RETRIES, BUSY_ROUNDS)
    text, finish_reason = "", None
    async with openai_client(endpoint, api_key, max_retries) as client:
        while True:
            rounds -= 1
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
                )
                break
            except RateLimitError:
                if not rounds:
                    raise
                logger.info("The LLM service is busy. The %s waits.", role)
        async for chunk in chunks:
            if usage := chunk.usage:
                logger.info(
                    "%s (%s): %d input and %d output tokens",
                    model,
                    role,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                )
            for choice in chunk.choices:
                text += choice.delta.content or ""
                finish_reason = choice.finish_reason or finish_reason
    if finish_reason == "length":
        raise InvalidAnswerError("The answer of the LLM is too long.")
    if not text or finish_reason is None:
        raise InvalidAnswerError("The LLM returned no text, or only a part of it.")
    return text


async def ask[T: BaseModel, R](
    messages: Iterable[ChatCompletionMessageParam],
    answer_type: type[T],
    accept: Callable[[T], R],
    *,
    role: Role,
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
            return accept(answer_type.model_validate_json(text))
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
