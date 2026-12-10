import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from founding.apps.sdr import leads
from founding.core import identity
from founding.core.db import Base
from founding.core.knowledge import models as knowledge_models
from founding.core.settings import get_settings
from founding.harness import agents, conversations

MODULES_THAT_REGISTER_TABLES = (identity, knowledge_models, agents, conversations, leads)
JOB_QUEUE_TABLE_PREFIX = "procrastinate_"
target_metadata = Base.metadata


def owned_by_us(name: str | None, type_: str, _parent: object) -> bool:
    return not (type_ == "table" and (name or "").startswith(JOB_QUEUE_TABLE_PREFIX))


def _run(connection: object) -> None:
    context.configure(
        connection=connection,  # type: ignore[arg-type]
        target_metadata=target_metadata,
        include_name=owned_by_us,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(get_settings().database_url.get_secret_value())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


asyncio.run(_run_online())
