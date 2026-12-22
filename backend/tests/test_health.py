import pytest
from fastapi.testclient import TestClient

from api.config import get_settings


@pytest.mark.usefixtures("database")
def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_database_unavailable(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", "1")
    response = request.getfixturevalue("client").get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize(
    ("method", "host", "origin", "allowed"),
    [
        ("GET", "localhost:8000", None, True),
        ("GET", "127.0.0.1:8000", "https://other.test", True),
        ("POST", "[::1]:8000", "http://localhost:9000", True),
        ("POST", "127.0.0.1:8000", "http://192.168.1.5:9000", True),
        ("GET", "My-Computer.local:9000", None, True),
        ("GET", "other.test:8000", None, False),
        ("GET", "", None, False),
        ("GET", "[::1", None, False),
        ("POST", "localhost:8000", "https://other.test", False),
        ("DELETE", "localhost:8000", "http://localhost.other.test", False),
        ("POST", "localhost:8000", "null", False),
    ],
)
def test_only_known_hosts_have_access(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    host: str,
    origin: str | None,
    allowed: bool,
) -> None:
    monkeypatch.setenv("ALLOWED_HOSTS", "192.168.1.5, my-computer.local")
    get_settings.cache_clear()
    headers = {"Host": host} | ({"Origin": origin} if origin else {})
    response = client.request(method, "/api/health", headers=headers)
    assert (response.status_code != 403) == allowed
