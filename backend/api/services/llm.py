from collections.abc import Iterable
from typing import cast

from openai import omit
from openai.types.chat import ChatCompletionMessageParam
from openai.types.shared_params import ReasoningEffort

from api.config import get_settings
from api.services.openai_client import openai_client


async def complete(messages: Iterable[ChatCompletionMessageParam]) -> str:
    settings = get_settings()
    endpoint = settings.require("llm_endpoint")
    model = settings.require("llm_model")
    effort = cast(ReasoningEffort, settings.llm_effort) if settings.llm_effort else omit
    async with openai_client(endpoint, settings.llm_api_key) as client:
        completion = await client.chat.completions.create(
            model=model, messages=messages, reasoning_effort=effort
        )
    content = completion.choices[0].message.content
    if content is None:
        raise ValueError("The LLM returned no text.")
    return content
