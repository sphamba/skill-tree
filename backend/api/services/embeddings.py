import asyncio
from collections.abc import Sequence
from itertools import batched

from api.config import get_settings
from api.models.types import EMBEDDING_DIMENSIONS
from api.services.openai_client import openai_client

BATCH_SIZE = 32


def concept_text(title: str, description: str) -> str:
    """The text of a concept for its embedding."""
    return f"{title}: {description}"


async def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    endpoint = settings.require("embedding_endpoint")
    model = settings.require("embedding_model")
    async with openai_client(endpoint, settings.embedding_api_key) as client:

        async def embed_batch(batch: Sequence[str]) -> list[list[float]]:
            response = await client.embeddings.create(
                model=model, input=list(batch), encoding_format="float"
            )
            ordered = sorted(response.data, key=lambda item: item.index)
            return [item.embedding for item in ordered]

        batches = await asyncio.gather(
            *(embed_batch(batch) for batch in batched(texts, BATCH_SIZE, strict=False))
        )
    vectors = [vector for batch in batches for vector in batch]
    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"The embedding model {model} returned {len(vector)} dimensions. "
                f"The application needs {EMBEDDING_DIMENSIONS}."
            )
    return vectors
