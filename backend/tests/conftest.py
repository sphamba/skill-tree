import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import Settings, get_settings
from api.db import get_engine
from api.main import app
from api.services.answer_check import check_limit
from api.services.calls import call_limit
from api.services.originals import drawing_limit
from api.services.sandbox import script_limit

TEST_DATABASE = f"{Settings().postgres_db}_test"

# These variables override .env. Thus, no test can use the main database or a real
# model service.
os.environ["POSTGRES_DB"] = TEST_DATABASE
for name in Settings.model_fields:
    if name.endswith(("_provider", "_endpoint", "_api_key", "_model", "_effort")):
        os.environ[name.upper()] = ""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_caches() -> Iterator[None]:
    yield
    get_settings.cache_clear()
    get_engine.cache_clear()
    call_limit.cache_clear()
    check_limit.cache_clear()
    script_limit.cache_clear()
    drawing_limit.cache_clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


@pytest.fixture(scope="session")
def database() -> Iterator[None]:
    engine = create_engine(
        Settings().database_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    name = engine.dialect.identifier_preparer.quote(TEST_DATABASE)
    drop = text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    with engine.connect() as connection:
        connection.execute(drop)
        connection.execute(text(f"CREATE DATABASE {name}"))
        try:
            command.upgrade(Config("alembic.ini"), "head")
            yield
        finally:
            connection.execute(drop)
    engine.dispose()


@pytest.fixture
async def session(database: None) -> AsyncIterator[AsyncSession]:
    """A session in a transaction that ends with a rollback, also after a commit."""
    engine = get_engine()
    async with engine.connect() as connection:
        transaction = await connection.begin()
        async with AsyncSession(
            connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as test_session:
            yield test_session
        await transaction.rollback()
    await engine.dispose()
