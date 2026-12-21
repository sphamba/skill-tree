from api.config import get_settings
from api.models.types import EMBEDDING_DIMENSIONS
from api.services.openai_client import openai_client


async def embed(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    endpoint = settings.require("embedding_endpoint")
    model = settings.require("embedding_model")
    async with openai_client(endpoint, settings.embedding_api_key) as client:
        response = await client.embeddings.create(
            model=model, input=texts, encoding_format="float"
        )
    vectors = [
        item.embedding for item in sorted(response.data, key=lambda item: item.index)
    ]
    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"The embedding model {model} returned {len(vector)} dimensions. "
                f"The application needs {EMBEDDING_DIMENSIONS}."
            )
    return vectors
