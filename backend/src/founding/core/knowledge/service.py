"""Ingest markdown files into a Knowledge Source, and search it.

Every function takes `org_id` and filters by it, so one Org can never read another Org's chunks.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.knowledge.chunking import document_title, split_markdown
from founding.core.knowledge.embedding import Embedder
from founding.core.knowledge.models import Chunk, Document, KnowledgeSource
from founding.core.storage import BlobStore


@dataclass(frozen=True)
class IngestStats:
    added: int
    updated: int
    unchanged: int
    removed: int


@dataclass(frozen=True)
class RetrievedChunk:
    ref: str  # what the model cites
    document_title: str
    heading: str
    text: str
    score: float  # cosine similarity, higher is closer


async def get_or_create_source(
    session: AsyncSession, org_id: UUID, slug: str, name: str
) -> KnowledgeSource:
    source = await session.scalar(
        select(KnowledgeSource).where(
            KnowledgeSource.org_id == org_id, KnowledgeSource.slug == slug
        )
    )
    if source is None:
        source = KnowledgeSource(org_id=org_id, slug=slug, name=name)
        session.add(source)
        await session.flush()
    return source


async def ingest_files(
    session: AsyncSession,
    embedder: Embedder,
    blobs: BlobStore,
    source: KnowledgeSource,
    files: dict[str, bytes],
) -> IngestStats:
    """Make the source hold exactly `files` (name -> markdown bytes). Unchanged files are skipped.

    The caller commits. Running it twice in a row changes nothing the second time.
    """
    existing = {
        doc.path: doc
        for doc in await session.scalars(select(Document).where(Document.source_id == source.id))
    }
    added = updated = unchanged = 0

    for name, raw in sorted(files.items()):
        content_hash = hashlib.sha256(raw).hexdigest()
        doc = existing.pop(name, None)
        if doc is not None and doc.content_hash == content_hash:
            unchanged += 1
            continue

        markdown = raw.decode("utf-8")
        blob_key = f"knowledge/{source.org_id}/{source.slug}/{name}"
        blobs.put(blob_key, raw)
        title = document_title(markdown, fallback=name.removesuffix(".md"))

        if doc is None:
            doc = Document(org_id=source.org_id, source_id=source.id, path=name)
            session.add(doc)
            added += 1
        else:
            await session.execute(delete(Chunk).where(Chunk.document_id == doc.id))
            updated += 1
        doc.title = title
        doc.content_hash = content_hash
        doc.blob_key = blob_key
        await session.flush()
        await _add_chunks(session, embedder, source, doc, markdown)

    # Files that are no longer present are removed (their chunks cascade).
    for doc in existing.values():
        await session.delete(doc)

    return IngestStats(added=added, updated=updated, unchanged=unchanged, removed=len(existing))


async def _add_chunks(
    session: AsyncSession,
    embedder: Embedder,
    source: KnowledgeSource,
    doc: Document,
    markdown: str,
) -> None:
    pieces = split_markdown(markdown, doc.title)
    # The title and heading go into the embedded text so a chunk is findable by its topic.
    vectors = await embedder.embed_documents(
        [f"{doc.title} - {piece.heading}\n{piece.text}" for piece in pieces]
    )
    for position, (piece, vector) in enumerate(zip(pieces, vectors, strict=True), start=1):
        session.add(
            Chunk(
                org_id=source.org_id,
                source_id=source.id,
                document_id=doc.id,
                position=position,
                ref=f"{source.slug}/{doc.path}#{position}",
                heading=piece.heading,
                text=piece.text,
                embedding=vector,
            )
        )


async def search(
    session: AsyncSession,
    embedder: Embedder,
    org_id: UUID,
    source_slugs: list[str],
    query: str,
    limit: int = 5,
) -> list[RetrievedChunk]:
    """Return the chunks closest to `query`, only from the given sources of this Org."""
    if not source_slugs:
        return []
    query_vector = await embedder.embed_query(query)
    # The vector index finds near chunks first and filters by Org and source after. Iterative
    # scan keeps searching until `limit` chunks pass the filter (pgvector 0.8+), so a busy
    # neighbouring Org can't push this Org's chunks out of the results.
    await session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    distance = Chunk.embedding.cosine_distance(query_vector)
    rows = await session.execute(
        select(Chunk, Document.title, distance.label("distance"))
        .join(Document, Document.id == Chunk.document_id)
        .join(KnowledgeSource, KnowledgeSource.id == Chunk.source_id)
        .where(Chunk.org_id == org_id, KnowledgeSource.slug.in_(source_slugs))
        .order_by(distance)
        .limit(limit)
    )
    return [
        RetrievedChunk(
            ref=chunk.ref,
            document_title=title,
            heading=chunk.heading,
            text=chunk.text,
            score=round(1 - float(dist), 4),
        )
        for chunk, title, dist in rows
    ]


@dataclass(frozen=True)
class CitedSource:
    ref: str
    document_title: str
    heading: str


async def describe_refs(session: AsyncSession, org_id: UUID, refs: list[str]) -> list[CitedSource]:
    """Titles and headings for cited chunk refs, in the order given. Unknown refs are skipped."""
    if not refs:
        return []
    rows = await session.execute(
        select(Chunk.ref, Document.title, Chunk.heading)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.org_id == org_id, Chunk.ref.in_(refs))
    )
    found = {ref: CitedSource(ref, title, heading) for ref, title, heading in rows}
    return [found[ref] for ref in refs if ref in found]
