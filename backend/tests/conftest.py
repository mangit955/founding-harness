"""Test setup: integration tests run against a real, freshly migrated Postgres database.

The test database name gets a `_test` suffix so tests never touch development data.
"""

import os
from collections.abc import AsyncIterator, Iterator

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url

BASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://founding:founding@localhost:5432/founding"
)
TEST_URL = make_url(BASE_URL).set(database=f"{make_url(BASE_URL).database}_test")
os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)
os.environ["ENVIRONMENT"] = "test"


def _recreate_test_database() -> None:
    admin = make_url(BASE_URL).set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{TEST_URL.database}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{TEST_URL.database}"')


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[None]:
    from founding.cli import migrate

    _recreate_test_database()
    migrate()
    yield


@pytest.fixture
async def client(migrated_db: None) -> AsyncIterator[AsyncClient]:
    from founding.api.main import create_app

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
