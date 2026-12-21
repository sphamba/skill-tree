import pytest
from sqlalchemy import create_engine, text

from api.config import get_settings


@pytest.mark.usefixtures("database")
def test_index_and_search_embedding() -> None:
    vector = str([0.5] * 4096)
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        connection.execute(
            text("CREATE TEMP TABLE item (embedding vector(4096) NOT NULL)")
        )
        connection.execute(
            text("INSERT INTO item VALUES (CAST(:vector AS vector))"),
            {"vector": vector},
        )
        connection.execute(
            text("CREATE INDEX ON item USING vchordrq (embedding vector_l2_ops)")
        )
        distance = connection.scalar(
            text("SELECT embedding <-> CAST(:vector AS vector) FROM item"),
            {"vector": vector},
        )
    engine.dispose()
    assert distance == 0
