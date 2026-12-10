"""FastAPI application factory. Routers stay thin: validate input, call lower layers."""

from fastapi import FastAPI

from founding.api import health
from founding.core.settings import get_settings
from founding.core.telemetry import configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Founding Harness", version="0.1.0")
    app.include_router(health.router)
    return app


app = create_app()
