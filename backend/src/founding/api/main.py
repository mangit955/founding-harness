from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from founding.api.routers import agents, health, org, public_chat, sdr, studio
from founding.api.web import mount_web
from founding.apps import build_catalog, build_jobs
from founding.core.db import NotFound, get_sessionmaker
from founding.core.identity import AccessDenied, StaffTokenVerifier, jwks_verifier
from founding.core.inference import build_model
from founding.core.jobs import ProcrastinateQueue
from founding.core.knowledge.embedding import get_embedder
from founding.core.settings import get_settings
from founding.core.telemetry import configure_logging, get_logger
from founding.core.tracing import get_tracer
from founding.harness.conversations import mark_stale_turns_interrupted
from founding.harness.runtime import TurnRuntime

log = get_logger(__name__)


async def _not_found(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": f"{error} not found"}, status.HTTP_404_NOT_FOUND)


async def _access_denied(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status.HTTP_403_FORBIDDEN)


def create_app(
    runtime: TurnRuntime | None = None, staff_verifier: StaffTokenVerifier | None = None
) -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.secret_values())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if getattr(app.state, "runtime", None) is None:
                jobs = await stack.enter_async_context(build_jobs().open_async())
                app.state.runtime = TurnRuntime(
                    catalog=build_catalog(),
                    sessions=get_sessionmaker(),
                    embedder=get_embedder(),
                    model_factory=build_model,
                    jobs=ProcrastinateQueue(jobs),
                    tracer=get_tracer(),
                )
            async with get_sessionmaker()() as session:
                interrupted = await mark_stale_turns_interrupted(session)
                await session.commit()
            if interrupted:
                log.warning("stale_turns_interrupted", count=interrupted)
            yield
            app.state.runtime.tracer.flush()

    app = FastAPI(title="Founding Harness", version="0.1.0", lifespan=lifespan)
    if runtime is not None:
        app.state.runtime = runtime
    app.state.staff_verifier = staff_verifier or jwks_verifier(
        settings.oidc_issuer, settings.oidc_audience, settings.signing_keys_url
    )
    app.add_exception_handler(NotFound, _not_found)
    app.add_exception_handler(AccessDenied, _access_denied)
    app.include_router(health.router)
    app.include_router(public_chat.router)
    app.include_router(org.router)
    app.include_router(agents.router)
    app.include_router(sdr.router)
    app.include_router(studio.router)
    if not mount_web(app, settings.web_dir):
        log.info("web_app_not_built", web_dir=str(settings.web_dir))
    return app


app = create_app()
