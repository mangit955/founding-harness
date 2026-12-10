"""Knowledge ingestion and search against a real Postgres + pgvector database."""

from pathlib import Path

from sqlalchemy import func, select

from founding.core.db import get_sessionmaker
from founding.core.identity import get_or_create_org
from founding.core.knowledge.models import Chunk
from founding.core.knowledge.service import get_or_create_source, ingest_files, search
from founding.core.storage import LocalBlobStore
from tests.fakes import FakeEmbedder

PRICING_V1 = b"# Pricing\n\n## Growth\n\nGrowth costs $499 per month.\n"
PRICING_V2 = b"# Pricing\n\n## Growth\n\nGrowth costs $549 per month.\n"
SECURITY = b"# Security\n\n## SOC 2\n\nWe hold a SOC 2 Type II report.\n"


async def test_ingest_is_idempotent_and_tracks_changes(migrated_db: None, tmp_path: Path) -> None:
    embedder, blobs = FakeEmbedder(), LocalBlobStore(tmp_path)
    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, "ingest-org", "Ingest Org")
        source = await get_or_create_source(session, org.id, "docs", "Docs")

        first = await ingest_files(
            session, embedder, blobs, source, {"pricing.md": PRICING_V1, "security.md": SECURITY}
        )
        again = await ingest_files(
            session, embedder, blobs, source, {"pricing.md": PRICING_V1, "security.md": SECURITY}
        )
        changed = await ingest_files(session, embedder, blobs, source, {"pricing.md": PRICING_V2})
        await session.commit()

        assert (first.added, again.unchanged) == (2, 2)
        assert (changed.updated, changed.removed) == (1, 1)
        texts = list(await session.scalars(select(Chunk.text).where(Chunk.org_id == org.id)))
        assert texts == ["Growth costs $549 per month."]
        # The original file is kept in the blob store.
        assert blobs.get(f"knowledge/{org.id}/docs/pricing.md") == PRICING_V2


async def test_search_never_crosses_orgs_or_unlisted_sources(
    migrated_db: None, tmp_path: Path
) -> None:
    embedder, blobs = FakeEmbedder(), LocalBlobStore(tmp_path)
    async with get_sessionmaker()() as session:
        org_a = await get_or_create_org(session, "search-org-a", "A")
        org_b = await get_or_create_org(session, "search-org-b", "B")
        a_docs = await get_or_create_source(session, org_a.id, "docs", "Docs")
        a_private = await get_or_create_source(session, org_a.id, "private", "Private")
        b_docs = await get_or_create_source(session, org_b.id, "docs", "Docs")
        await ingest_files(session, embedder, blobs, a_docs, {"pricing.md": PRICING_V1})
        await ingest_files(session, embedder, blobs, a_private, {"security.md": SECURITY})
        await ingest_files(session, embedder, blobs, b_docs, {"security.md": SECURITY})
        await session.commit()

        results = await search(session, embedder, org_a.id, ["docs"], "SOC 2 Type II report")
        assert [r.ref for r in results] == ["docs/pricing.md#1"]
        assert await search(session, embedder, org_a.id, [], "anything") == []

        count = await session.scalar(select(func.count()).where(Chunk.org_id == org_b.id))
        assert count == 1  # org B's chunk exists; it just never shows up for org A
