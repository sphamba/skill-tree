import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx2
import pytest

from api.config import get_settings
from api.services.calls import Priority, call_limit, for_each, priority
from api.services.embeddings import EMBEDDING_DIMENSIONS, embed
from api.services.llm import complete
from api.services.reranker import rerank

pytestmark = pytest.mark.anyio

CHUNK = {"choices": [{"index": 0, "finish_reason": "stop", "delta": {"content": "A"}}]}
VECTOR = {"data": [{"index": 0, "embedding": [1.0] * EMBEDDING_DIMENSIONS}]}


class FakeServices:
    """All model services. A response waits for the gate before its last part."""

    def __init__(self) -> None:
        self.gate = asyncio.Event()
        self.active = self.most_active = 0
        self.received: list[str] = []
        self.busy = 0

    async def handle(self, _: object, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(await request.aread())
        name = body.get("query") or body.get("input") or body["messages"][0]["content"]
        self.received.append(name if isinstance(name, str) else name[0])
        if self.busy:
            self.busy -= 1
            return httpx2.Response(429, headers={"retry-after": "0.2"})
        self.active += 1
        self.most_active = max(self.active, self.most_active)
        if request.url.path.endswith("completions"):
            data = f"data: {json.dumps(CHUNK)}\n\ndata: [DONE]\n\n".encode()
        else:
            data = json.dumps({"results": []} if "query" in body else VECTOR).encode()
        return httpx2.Response(200, stream=Stream(self, data))


class Stream(httpx2.AsyncByteStream):
    def __init__(self, services: FakeServices, data: bytes) -> None:
        self.services = services
        self.data = data

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.data[:9]
        await self.services.gate.wait()
        yield self.data[9:]

    async def aclose(self) -> None:
        self.services.active -= 1


@pytest.fixture
async def services(monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    for name in ("LLM", "EMBEDDING", "RERANKER"):
        monkeypatch.setenv(f"{name}_ENDPOINT", "http://model.test/v1")
        monkeypatch.setenv(f"{name}_MODEL", "test-model")
    monkeypatch.setenv("PARALLEL_CALLS", "2")
    get_settings.cache_clear()
    fake = FakeServices()
    monkeypatch.setattr(
        httpx2.AsyncHTTPTransport,
        "handle_async_request",
        lambda transport, request: fake.handle(transport, request),
    )
    return fake


async def ask(name: str, order: Priority = Priority.BACKGROUND) -> None:
    with priority.set(order):
        await complete([{"role": "user", "content": name}], role="writer")


async def test_all_services_share_one_limit(services: FakeServices) -> None:
    calls: list[Callable[[], Awaitable[object]]] = [
        lambda: ask("a"),
        lambda: embed(["b"]),
        lambda: rerank("c", ["text"], 1),
        lambda: ask("d"),
    ]
    tasks = [asyncio.ensure_future(call()) for call in calls]
    await asyncio.sleep(0.1)
    # The streams are open, and still have their places.
    assert len(services.received) == 2
    services.gate.set()
    await asyncio.gather(*tasks)
    assert sorted(services.received) == ["a", "b", "c", "d"]
    assert services.most_active == 2
    assert call_limit().free == 2


async def test_calls_for_a_learner_go_first(services: FakeServices) -> None:
    tasks = [asyncio.create_task(ask(name)) for name in ("a", "b", "c", "d")]
    await asyncio.sleep(0.1)
    tasks.append(asyncio.create_task(ask("lesson", Priority.REQUEST)))
    tasks.append(asyncio.create_task(ask("answer", Priority.LEARNER)))
    await asyncio.sleep(0.1)
    # A cancelled call that has a place or waits for one must not keep it.
    tasks.pop(0).cancel()
    tasks.pop(1).cancel()
    await asyncio.sleep(0.1)
    services.gate.set()
    await asyncio.gather(*tasks)
    assert services.received == ["a", "b", "answer", "lesson", "d"]
    assert call_limit().free == 2


async def test_busy_call_gives_its_place_back(services: FakeServices) -> None:
    services.gate.set()
    services.busy = 2
    async with asyncio.timeout(5):
        await asyncio.gather(*(ask(name) for name in ("a", "b", "c")))
    # The third call runs during the wait of the first two.
    assert sorted(services.received[:3]) == ["a", "b", "c"]
    assert sorted(services.received[3:]) == sorted(services.received[:2])
    assert call_limit().free == 2


@pytest.mark.usefixtures("services")
async def test_for_each_starts_only_a_few_items() -> None:
    started = []
    gate = asyncio.Event()

    async def work(item: int) -> None:
        started.append(item)
        await gate.wait()
        await asyncio.sleep(0)
        if item == 5:
            raise ValueError("Five")

    task = asyncio.create_task(for_each(work, range(1000)))
    await asyncio.sleep(0.01)
    assert started == [0, 1]
    gate.set()
    with pytest.raises(ValueError, match="Five"):
        await task
    assert len(started) < 10
