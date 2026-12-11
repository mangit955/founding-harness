from collections.abc import Mapping
from typing import Any, Protocol

from procrastinate import App, Blueprint, PsycopgConnector, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job, Status
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.settings import get_settings
from founding.core.telemetry import get_logger

log = get_logger(__name__)

STALLED_AFTER_SECONDS = 60
WORKER_ALIVE_WITHIN_SECONDS = 30


class JobQueue(Protocol):
    async def defer(self, task: str, *, queueing_lock: str | None = None, **args: Any) -> None: ...


class ProcrastinateQueue:
    def __init__(self, app: App) -> None:
        self.app = app

    async def defer(self, task: str, *, queueing_lock: str | None = None, **args: Any) -> None:
        try:
            await self.app.configure_task(task, queueing_lock=queueing_lock).defer_async(**args)
        except AlreadyEnqueued:
            log.info("job_already_queued", task=task, queueing_lock=queueing_lock)


def libpq_conninfo(sqlalchemy_url: str) -> str:
    return make_url(sqlalchemy_url).set(drivername="postgresql").render_as_string(False)


def build_job_app(blueprints: Mapping[str, Blueprint]) -> App:
    url = get_settings().database_url.get_secret_value()
    app = App(connector=PsycopgConnector(conninfo=libpq_conninfo(url)))
    for namespace, blueprint in blueprints.items():
        app.add_tasks_from(blueprint, namespace=namespace)
    return app


async def retry_stalled_jobs(app: App, stalled_after_s: float = STALLED_AFTER_SECONDS) -> int:
    stalled = list(await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=stalled_after_s))
    for job in stalled:
        if out_of_attempts(app, job):
            await app.job_manager.finish_job(job, status=Status.FAILED, delete_job=False)
            log.error("stalled_job_failed", task=job.task_name, attempts=job.attempts + 1)
        else:
            await app.job_manager.retry_job(job)
    if stalled:
        log.warning("stalled_jobs_retried", count=len(stalled))
    return len(stalled)


def out_of_attempts(app: App, job: Job) -> bool:
    task = app.tasks.get(job.task_name)
    strategy = task.retry_strategy if task is not None else None
    if strategy is None:
        return True
    if not isinstance(strategy, RetryStrategy):
        return False
    return strategy.max_attempts is not None and job.attempts + 1 >= strategy.max_attempts


async def a_worker_is_alive(
    session: AsyncSession, within_s: float = WORKER_ALIVE_WITHIN_SECONDS
) -> bool:
    alive = await session.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM procrastinate_workers "
            "WHERE last_heartbeat > now() - make_interval(secs => :within))"
        ),
        {"within": within_s},
    )
    return bool(alive)
