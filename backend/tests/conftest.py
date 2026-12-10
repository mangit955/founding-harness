"""Test setup: integration tests run against a real, freshly migrated Postgres database.

The test database name gets a `_test` suffix so tests never touch development data.
"""

import os
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
import yaml
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url

from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig
from tests.fakes import FakeEmbedder, ScriptedModel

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


# --- Chat fixtures ---------------------------------------------------------------------------

CONTENT_DIR = Path(__file__).resolve().parents[2] / "content"


@dataclass(frozen=True)
class SeededOrg:
    org_id: UUID
    org_slug: str
    agent_id: UUID
    agent_slug: str


async def seed_org(config: AgentConfig, blob_dir: Path) -> SeededOrg:
    """A fresh Org (random slug) with the Fluxgate docs and one Agent. Uses FakeEmbedder."""
    from founding.cli import read_markdown_files
    from founding.core.db import get_sessionmaker
    from founding.core.identity import get_or_create_org
    from founding.core.knowledge.service import get_or_create_source, ingest_files
    from founding.core.storage import LocalBlobStore
    from founding.harness.agents import Agent, upsert_live_agent

    slug = f"org-{uuid4().hex[:8]}"
    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, slug, "Test Org")
        source = await get_or_create_source(session, org.id, "fluxgate-docs", "Fluxgate docs")
        files = read_markdown_files(CONTENT_DIR / "fluxgate")
        await ingest_files(session, FakeEmbedder(), LocalBlobStore(blob_dir), source, files)
        version = await upsert_live_agent(session, org.id, "sdr", config)
        agent = await session.get_one(Agent, version.agent_id)
        await session.commit()
        return SeededOrg(org.id, slug, agent.id, "sdr")


def sdr_config(**changes: object) -> AgentConfig:
    raw = yaml.safe_load((CONTENT_DIR / "agents" / "fluxgate-sdr.yaml").read_text())
    raw.update(changes)
    return AgentConfig.model_validate(raw)


@pytest.fixture
async def fluxgate(migrated_db: None, tmp_path: Path) -> SeededOrg:
    return await seed_org(sdr_config(), tmp_path)


ChatClientFactory = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def chat_client(migrated_db: None) -> ChatClientFactory:
    """`async with chat_client(model) as http:` gives an API client whose Agent uses `model`."""
    from founding.api.main import create_app
    from founding.apps import build_catalog
    from founding.core.db import get_sessionmaker
    from founding.harness.runtime import TurnRuntime

    @asynccontextmanager
    async def make(
        model: ScriptedModel, catalog: Catalog | None = None
    ) -> AsyncIterator[AsyncClient]:
        runtime = TurnRuntime(
            catalog=catalog or build_catalog(),
            sessions=get_sessionmaker(),
            embedder=FakeEmbedder(),
            model_factory=model.factory(),
        )
        transport = ASGITransport(app=create_app(runtime=runtime))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            yield http

    return make


async def start_chat(http: AsyncClient, org: SeededOrg) -> tuple[dict[str, str], str]:
    """Get a Visitor token and start a Conversation. Returns (auth headers, conversation id)."""
    response = await http.post(f"/public/orgs/{org.org_slug}/agents/{org.agent_slug}/visitor-token")
    assert response.status_code == 200, response.text
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    response = await http.post("/public/conversations", headers=headers)
    assert response.status_code == 201, response.text
    return headers, response.json()["id"]
