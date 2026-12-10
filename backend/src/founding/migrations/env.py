"""Alembic environment: runs migrations with the app's own database URL and models."""

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

# Migrations are a composition root (like api and cli): they import every layer's tables.
# Importing these modules registers their tables on Base.metadata (the imports look unused).
import founding.core.identity
import founding.core.knowledge.models
import founding.harness.agents
import founding.harness.conversations  # noqa: F401
from founding.core.db import Base
from founding.core.settings import get_settings

target_metadata = Base.metadata


def _run(connection: object) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)  # type: ignore[arg-type]
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(get_settings().database_url.get_secret_value())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


asyncio.run(_run_online())
