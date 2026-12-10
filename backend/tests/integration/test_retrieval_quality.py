"""Does the real embedding model (bge-small-en-v1.5) find the right Fluxgate document?

This one test uses the real model, downloaded on first run (about 70 MB). PLAN.md assumed
bge-small is good enough for ~12 short docs; this test is the check.
"""

from pathlib import Path

from founding.cli import read_markdown_files
from founding.core.db import get_sessionmaker
from founding.core.identity import get_or_create_org
from founding.core.knowledge.embedding import get_embedder
from founding.core.knowledge.service import get_or_create_source, ingest_files, search
from founding.core.storage import LocalBlobStore
from tests.conftest import CONTENT_DIR

QUESTIONS = [
    ("How much is the Growth plan per month?", "pricing.md"),
    ("What does Enterprise cost?", "pricing.md"),
    ("Do you integrate with Snowflake?", "integrations.md"),
    ("Are you SOC 2 compliant?", "security.md"),
    ("How long do you keep sync logs?", "data-retention.md"),
    ("How long does implementation take?", "implementation.md"),
    ("My sync fails with a 401 error", "troubleshooting.md"),
    ("I want to dispute an invoice", "billing.md"),
    ("Can I see a demo?", "demo.md"),
]


async def test_the_expected_document_is_in_the_top_three(migrated_db: None, tmp_path: Path) -> None:
    embedder = get_embedder()
    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, "retrieval-org", "Retrieval")
        source = await get_or_create_source(session, org.id, "fluxgate-docs", "Fluxgate")
        files = read_markdown_files(CONTENT_DIR / "fluxgate")
        await ingest_files(session, embedder, LocalBlobStore(tmp_path), source, files)
        await session.commit()

        misses = []
        for question, expected in QUESTIONS:
            results = await search(session, embedder, org.id, ["fluxgate-docs"], question, limit=3)
            top_docs = [r.ref.split("/")[1].split("#")[0] for r in results]
            if expected not in top_docs:
                misses.append((question, expected, top_docs))
        assert misses == []
