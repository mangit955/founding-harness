"""FastAPI application factory. Routers stay thin: validate input, call lower layers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from founding.api.routers import health, public_chat
from founding.api.web import mount_web
from founding.apps import build_catalog
from founding.core.db import get_sessionmaker
from founding.core.inference import build_model
from founding.core.knowledge.embedding import get_embedder
from founding.core.settings import get_settings
from founding.core.telemetry import configure_logging, get_logger
from founding.harness.conversations import mark_stale_turns_interrupted
from founding.harness.runtime import TurnRuntime

log = get_logger(__name__)


def create_app(runtime: TurnRuntime | None = None) -> FastAPI:
    """Build the app. Tests pass their own `runtime` (with a fake model) instead of the real one."""
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if getattr(app.state, "runtime", None) is None:
            app.state.runtime = TurnRuntime(
                catalog=build_catalog(),
                sessions=get_sessionmaker(),
                embedder=get_embedder(),
                model_factory=build_model,
            )
        async with get_sessionmaker()() as session:
            interrupted = await mark_stale_turns_interrupted(session)
            await session.commit()
        if interrupted:
            log.warning("stale_turns_interrupted", count=interrupted)
        yield

    app = FastAPI(title="Founding Harness", version="0.1.0", lifespan=lifespan)
    if runtime is not None:
        app.state.runtime = runtime
    app.include_router(health.router)
    app.include_router(public_chat.router)
    if not mount_web(app, settings.web_dir):
        log.info("web_app_not_built", web_dir=str(settings.web_dir))
    return app


app = create_app()
