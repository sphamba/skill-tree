from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from pydantic import SecretStr

from api.services.calls import LimitedTransport

# The library waits longer before each new attempt, for example after status 429 or 503.
MAX_RETRIES = 8


def openai_client(
    endpoint: str, api_key: SecretStr | None, max_retries: int = MAX_RETRIES
) -> AsyncOpenAI:
    # Without a key, the library reads OPENAI_API_KEY. Local servers ignore the value.
    key = api_key.get_secret_value() if api_key else "not-set"
    return AsyncOpenAI(
        base_url=endpoint,
        api_key=key,
        max_retries=max_retries,
        http_client=DefaultAsyncHttpxClient(transport=LimitedTransport()),
    )
