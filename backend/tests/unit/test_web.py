"""The API serves the built web app on page routes and leaves API routes alone."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from founding.api.web import mount_web

INDEX = "<!doctype html><div id=root></div>"


@pytest.fixture
def built(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX)
    (tmp_path / "assets" / "app-1234.js").write_text("console.log(1)")
    return tmp_path


async def _client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
async def client(built: Path) -> AsyncIterator[AsyncClient]:
    app = FastAPI()

    @app.get("/public/ping")
    async def ping() -> dict[str, str]:
        return {"pong": "yes"}

    assert mount_web(app, built)
    async for http in _client(app):
        yield http


@pytest.mark.parametrize("path", ["/", "/chat/fluxgate/sdr", "/chat/a/b/c"])
async def test_page_routes_return_the_app(client: AsyncClient, path: str) -> None:
    response = await client.get(path)
    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["cache-control"] == "no-cache"


async def test_assets_are_served(client: AsyncClient) -> None:
    response = await client.get("/assets/app-1234.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


async def test_api_routes_are_not_shadowed(client: AsyncClient) -> None:
    assert (await client.get("/public/ping")).json() == {"pong": "yes"}
    missing = await client.get("/public/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Not Found"}


async def test_unknown_top_level_path_is_a_plain_404(client: AsyncClient) -> None:
    assert (await client.get("/admin.php")).status_code == 404


def test_nothing_is_mounted_without_a_build(tmp_path: Path) -> None:
    app = FastAPI()
    assert not mount_web(app, tmp_path)
    assert len(app.routes) == len(FastAPI().routes)
