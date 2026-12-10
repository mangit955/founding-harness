"""Knowledge tables: a Knowledge Source holds Documents, each split into searchable Chunks."""

from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, IdMixin, TimestampMixin

# bge-small-en-v1.5 produces 384-dimensional vectors. Changing the model means a new migration.
EMBEDDING_DIMENSIONS = 384


class KnowledgeSource(IdMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_sources"
    __table_args__ = (UniqueConstraint("org_id", "slug"),)

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))


class Document(IdMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("source_id", "path"),)

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_sources.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(300))  # e.g. "pricing.md"
    title: Mapped[str] = mapped_column(String(300))
    content_hash: Mapped[str] = mapped_column(String(64))  # sha256, to skip unchanged files
    blob_key: Mapped[str] = mapped_column(String(500))  # the original file in the BlobStore


class Chunk(IdMixin, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("org_id", "ref"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    org_id: Mapped[UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_sources.id", ondelete="CASCADE"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)  # order within the document, from 1
    # Human-readable id the model cites, e.g. "fluxgate-docs/pricing.md#2".
    ref: Mapped[str] = mapped_column(String(400))
    heading: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
