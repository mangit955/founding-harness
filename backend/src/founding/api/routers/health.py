"""Liveness and readiness probes.

- /healthz: the process is up. Never touches dependencies, so a slow DB can't get the API restarted.
- /readyz: the API can serve traffic: the DB answers and its schema is at the latest migration.
"""

from typing import Annotated, Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.db import session_scope

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    detail: str | None = None


def expected_migration_head() -> str | None:
    config = Config()
    config.set_main_option("script_location", "founding:migrations")
    return ScriptDirectory.from_config(config).get_current_head()


@router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


@router.get("/readyz", responses={503: {"model": Health}})
async def readyz(
    response: Response, session: Annotated[AsyncSession, Depends(session_scope)]
) -> Health:
    try:
        current = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="unavailable", detail="database unreachable or not migrated")

    expected = expected_migration_head()
    if current != expected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="unavailable", detail=f"schema at {current}, expected {expected}")
    return Health(status="ok")
