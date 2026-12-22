import httpx2
from pydantic import BaseModel

from api.config import get_settings
from api.services.calls import LimitedTransport


class RerankResult(BaseModel):
    index: int
    relevance_score: float


class RerankResponse(BaseModel):
    results: list[RerankResult]


async def rerank(query: str, documents: list[str], top_n: int) -> list[RerankResult]:
    settings = get_settings()
    endpoint = settings.require("reranker_endpoint")
    model = settings.require("reranker_model")
    headers = {}
    if key := settings.reranker_api_key:
        headers["Authorization"] = f"Bearer {key.get_secret_value()}"
    async with httpx2.AsyncClient(transport=LimitedTransport(), timeout=30) as client:
        response = await client.post(
            endpoint,
            headers=headers,
            json={
                "model": model,
                "query": query,
                "documents": documents,
                "top_n": top_n,
            },
        )
    response.raise_for_status()
    return RerankResponse.model_validate_json(response.content).results
