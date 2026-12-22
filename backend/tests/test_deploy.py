from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deploy import add_frontend
from api.main import AccessMiddleware, api_router

PAGE = {"Accept": "text/html"}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "spa"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<title>Page</title>")
    (folder / "favicon.svg").write_text("<svg/>")
    (folder / "assets" / "index-1a2b.js").write_text("run();" * 200)
    (tmp_path / "secret.txt").write_text("secret")
    return folder


@pytest.fixture
def deployed(folder: Path) -> TestClient:
    app = FastAPI()
    app.add_middleware(AccessMiddleware)
    app.include_router(api_router)
    add_frontend(app, folder)
    return TestClient(app, base_url="http://192.168.1.5:9000")


@pytest.mark.parametrize("path", ["/", "/index.html", "/subjects/3/tree", "/apiary"])
def test_page_is_checked_each_time(deployed: TestClient, path: str) -> None:
    response = deployed.get(path, headers=PAGE)
    assert response.status_code == 200
    assert response.text == "<title>Page</title>"
    assert response.headers["Cache-Control"] == "no-cache"
    headers = PAGE | {"If-None-Match": response.headers["ETag"]}
    response = deployed.get(path, headers=headers)
    assert response.status_code == 304
    assert response.headers["Cache-Control"] == "no-cache"


def test_asset_is_cached_and_compressed(deployed: TestClient) -> None:
    response = deployed.get("/assets/index-1a2b.js")
    assert response.text == "run();" * 200
    assert "immutable" in response.headers["Cache-Control"]
    assert response.headers["Content-Encoding"] == "gzip"


@pytest.mark.parametrize(
    "path",
    [
        "/api",
        "/api/",
        "/api/unknown",
        "/api/index.html",
        "/assets/index-old.js",
        "/assets/",
    ],
)
def test_unknown_address_gives_no_page(deployed: TestClient, path: str) -> None:
    response = deployed.get(path, headers=PAGE)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
    assert "Cache-Control" not in response.headers


@pytest.mark.parametrize(
    "path",
    [
        "/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/assets/..%2f..%2fsecret.txt",
        "/%2e%2e%5csecret.txt",
    ],
)
def test_other_files_are_not_available(deployed: TestClient, path: str) -> None:
    response = deployed.get(path)
    assert response.status_code == 404
    assert "secret" not in response.text


def test_other_names_have_no_access(deployed: TestClient) -> None:
    response = deployed.get("/", headers=PAGE | {"Host": "other.test"})
    assert response.status_code == 403


def test_missing_build_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="does not exist"):
        add_frontend(FastAPI(), tmp_path / "spa")
