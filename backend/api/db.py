import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings

logger = logging.getLogger(__name__)

RETRY_SECONDS = 10


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        yield session


async def exists(table: type[SQLModel], key: int) -> bool:
    async with AsyncSession(get_engine()) as session:
        return await session.get(table, key) is not None


async def when_available[T](work: Callable[[], Awaitable[T]]) -> T:
    """Do the work again after a pause while the database is not available."""
    while True:
        try:
            return await work()
        except (InterfaceError, OperationalError) as error:
            logger.warning("The database is not available: %s", error)
            await asyncio.sleep(RETRY_SECONDS)


SessionDep = Annotated[AsyncSession, Depends(get_session)]
