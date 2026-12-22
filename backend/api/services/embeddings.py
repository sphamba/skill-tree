from itertools import batched

from api.config import get_settings
from api.models.types import EMBEDDING_DIMENSIONS
from api.services.openai_client import openai_client

BATCH_SIZE = 32


async def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    endpoint = settings.require("embedding_endpoint")
    model = settings.require("embedding_model")
    vectors: list[list[float]] = []
    async with openai_client(endpoint, settings.embedding_api_key) as client:
        for batch in batched(texts, BATCH_SIZE, strict=False):
            response = await client.embeddings.create(
                model=model, input=list(batch), encoding_format="float"
            )
            vectors.extend(
                item.embedding
                for item in sorted(response.data, key=lambda item: item.index)
            )
    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"The embedding model {model} returned {len(vector)} dimensions. "
                f"The application needs {EMBEDDING_DIMENSIONS}."
            )
    return vectors
