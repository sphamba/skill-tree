"""The limit for the calls to all model services, and the sequence of these calls."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextvars import ContextVar
from enum import IntEnum
from functools import lru_cache
from heapq import heappop, heappush
from itertools import count
from typing import cast

import httpx2

from api.config import get_settings


class InvalidAnswerError(ValueError):
    pass


class Priority(IntEnum):
    LEARNER = 0
    """A learner waits for the response of the API."""
    REQUEST = 1
    """A learner requested the content and follows its state."""
    BACKGROUND = 2


# A new task gets the priority of the task that starts it.
priority: ContextVar[Priority] = ContextVar("priority", default=Priority.BACKGROUND)


class CallLimit:
    """A semaphore that gives a free place to the call with the highest priority."""

    def __init__(self, places: int) -> None:
        self.free = places
        self.waiting: list[tuple[Priority, int, asyncio.Future[None]]] = []
        self.numbers = count()

    async def acquire(self) -> None:
        if self.free:
            self.free -= 1
            return
        place = asyncio.get_running_loop().create_future()
        heappush(self.waiting, (priority.get(), next(self.numbers), place))
        try:
            await place
        except asyncio.CancelledError:
            if not place.cancelled():
                self.release()
            raise

    def release(self) -> None:
        while self.waiting:
            *_, place = heappop(self.waiting)
            if not place.done():
                place.set_result(None)
                return
        self.free += 1


@lru_cache
def call_limit() -> CallLimit:
    return CallLimit(get_settings().parallel_calls)


class LimitedStream(httpx2.AsyncByteStream):
    def __init__(self, stream: httpx2.AsyncByteStream, limit: CallLimit) -> None:
        self.stream = stream
        self.limit = limit
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self.stream:
            yield chunk

    async def aclose(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            await self.stream.aclose()
        finally:
            self.limit.release()


class LimitedTransport(httpx2.AsyncHTTPTransport):
    """Each request keeps its place until the end of its response.

    A client library that waits before a new attempt sends no request, so it has no
    place during this time. The timeouts of the client start after the wait.
    """

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        limit = call_limit()
        await limit.acquire()
        try:
            response = await super().handle_async_request(request)
        except BaseException:
            limit.release()
            raise
        return httpx2.Response(
            response.status_code,
            headers=response.headers,
            stream=LimitedStream(cast(httpx2.AsyncByteStream, response.stream), limit),
            extensions=response.extensions,
        )


async def for_each[T](work: Callable[[T], Awaitable[None]], items: Iterable[T]) -> None:
    """Do the work for all items in sequence, for some of them at the same time.

    An item that waits needs no task and no memory for its call.
    """
    waiting = iter(items)

    async def work_on_items() -> None:
        for item in waiting:
            await work(item)

    workers = [
        asyncio.create_task(work_on_items())
        for _ in range(get_settings().parallel_calls)
    ]
    try:
        await asyncio.gather(*workers)
    finally:
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
