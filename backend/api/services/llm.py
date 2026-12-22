import logging
from collections.abc import Callable, Iterable
from typing import cast

from openai import omit
from openai.types.chat import ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat
from openai.types.shared_params import ReasoningEffort
from pydantic import BaseModel

from api.config import get_settings
from api.services.openai_client import openai_client

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


class InvalidAnswerError(ValueError):
    pass


async def complete(
    messages: Iterable[ChatCompletionMessageParam],
    *,
    response_format: ResponseFormat | None = None,
    orchestrator: bool = False,
) -> str:
    settings = get_settings()
    endpoint = settings.require("llm_endpoint")
    model, effort = settings.llm_model, settings.llm_effort
    if orchestrator:
        model = settings.orchestrator_model or model
        effort = settings.orchestrator_effort or effort
    if not model:
        model = settings.require("llm_model")
    async with openai_client(endpoint, settings.llm_api_key) as client:
        completion = await client.chat.completions.create(
            model=model,
            messages=messages,
            reasoning_effort=cast(ReasoningEffort, effort) if effort else omit,
            response_format=response_format or omit,
        )
    if usage := completion.usage:
        logger.info(
            "%s: %d input and %d output tokens",
            model,
            usage.prompt_tokens,
            usage.completion_tokens,
        )
    choice = completion.choices[0]
    if choice.finish_reason == "length":
        raise InvalidAnswerError("The answer of the LLM is too long.")
    if choice.message.content is None:
        raise InvalidAnswerError("The LLM returned no text.")
    return choice.message.content


async def ask[T: BaseModel, R](
    messages: Iterable[ChatCompletionMessageParam],
    answer_type: type[T],
    accept: Callable[[T], R],
    *,
    orchestrator: bool = False,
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
        text = await complete(
            conversation, response_format=response_format, orchestrator=orchestrator
        )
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
