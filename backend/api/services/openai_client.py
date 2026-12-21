from openai import AsyncOpenAI
from pydantic import SecretStr


def openai_client(endpoint: str, api_key: SecretStr | None) -> AsyncOpenAI:
    # Without a key, the library reads OPENAI_API_KEY. Local servers ignore the value.
    key = api_key.get_secret_value() if api_key else "not-set"
    return AsyncOpenAI(base_url=endpoint, api_key=key)
