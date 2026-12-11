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

from founding.core.tracing import Tracer
from founding.harness.catalog import Catalog
from founding.harness.config import AgentConfig, load_agent_config
from tests.fakes import FakeEmbedder, RecordingQueue, ScriptedModel
from tests.staff_tokens import local_verifier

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

    transport = ASGITransport(app=create_app(staff_verifier=local_verifier()))
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


CONTENT_DIR = Path(__file__).resolve().parents[2] / "content"


@dataclass(frozen=True)
class SeededOrg:
    org_id: UUID
    org_slug: str
    agent_id: UUID
    agent_slug: str
    source_id: UUID


async def seed_org(
    config: AgentConfig,
    blob_dir: Path,
    agent_slug: str = "sdr",
    source_slug: str = "fluxgate-docs",
    content_folder: str = "fluxgate",
) -> SeededOrg:
    from founding.cli import read_markdown_files
    from founding.core.db import get_sessionmaker
    from founding.core.identity import get_or_create_org
    from founding.core.knowledge.service import get_or_create_source, ingest_files
    from founding.core.storage import LocalBlobStore
    from founding.harness.agents import seed_agent

    slug = f"org-{uuid4().hex[:8]}"
    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, slug, "Test Org")
        source = await get_or_create_source(session, org.id, source_slug, source_slug)
        files = read_markdown_files(CONTENT_DIR / content_folder)
        await ingest_files(session, FakeEmbedder(), LocalBlobStore(blob_dir), source, files)
        agent, _version = await seed_agent(session, org.id, agent_slug, config)
        await session.commit()
        return SeededOrg(org.id, slug, agent.id, agent_slug, source.id)


def sdr_config(**changes: object) -> AgentConfig:
    raw = yaml.safe_load((CONTENT_DIR / "agents" / "fluxgate-sdr.yaml").read_text())
    raw.update(changes)
    return AgentConfig.model_validate(raw)


def employee_config() -> AgentConfig:
    return load_agent_config(CONTENT_DIR / "agents" / "fluxgate-employee.yaml")


@pytest.fixture
async def employee(migrated_db: None, tmp_path: Path) -> SeededOrg:
    return await seed_org(
        employee_config(),
        tmp_path,
        agent_slug="employee",
        source_slug="handbook",
        content_folder="handbook",
    )


@pytest.fixture
async def fluxgate(migrated_db: None, tmp_path: Path) -> SeededOrg:
    return await seed_org(sdr_config(), tmp_path)


ChatClientFactory = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def chat_client(migrated_db: None) -> ChatClientFactory:
    from founding.api.main import create_app
    from founding.apps import build_catalog
    from founding.core.db import get_sessionmaker
    from founding.harness.runtime import TurnRuntime

    @asynccontextmanager
    async def make(
        model: ScriptedModel,
        catalog: Catalog | None = None,
        jobs: RecordingQueue | None = None,
        tracer: Tracer | None = None,
    ) -> AsyncIterator[AsyncClient]:
        runtime = TurnRuntime(
            catalog=catalog or build_catalog(),
            sessions=get_sessionmaker(),
            embedder=FakeEmbedder(),
            model_factory=model.factory(),
            jobs=jobs or RecordingQueue(),
            tracer=tracer,
        )
        transport = ASGITransport(app=create_app(runtime=runtime, staff_verifier=local_verifier()))
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            yield http

    return make


async def start_chat(http: AsyncClient, org: SeededOrg) -> tuple[dict[str, str], str]:
    response = await http.post(f"/public/orgs/{org.org_slug}/agents/{org.agent_slug}/visitor-token")
    assert response.status_code == 200, response.text
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    response = await http.post("/public/conversations", headers=headers)
    assert response.status_code == 201, response.text
    return headers, response.json()["id"]
