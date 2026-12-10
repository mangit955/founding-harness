from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient

from founding.api.main import create_app
from founding.core.db import session_scope


async def test_healthz_reports_process_alive(client: AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_readyz_ok_when_database_is_at_latest_migration(client: AsyncClient) -> None:
    response = await client.get("/readyz")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"


class UnreachableDatabase:
    async def execute(self, *args: object, **kwargs: object) -> object:
        raise ConnectionError("database unreachable")


async def unreachable_session() -> AsyncIterator[UnreachableDatabase]:
    yield UnreachableDatabase()


async def test_a_down_database_fails_readyz_but_never_healthz(migrated_db: None) -> None:
    app = create_app()
    app.dependency_overrides[session_scope] = unreachable_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        live = await http.get("/healthz")
        ready = await http.get("/readyz")

    assert live.status_code == 200
    assert ready.status_code == 503
    assert ready.json()["status"] == "unavailable"
