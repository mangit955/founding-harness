from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

from procrastinate import App, Blueprint, JobContext, PsycopgConnector, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job, Status
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.settings import get_settings
from founding.core.telemetry import get_logger

log = get_logger(__name__)

STALLED_AFTER_SECONDS = 60
RECOVERY_NAMESPACE = "jobs"
RECOVERY_TASK = f"{RECOVERY_NAMESPACE}:recover_stalled"

GiveUpHook = Callable[[Job], Awaitable[None]]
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


def build_job_app(
    blueprints: Mapping[str, Blueprint], on_give_up: Mapping[str, GiveUpHook] | None = None
) -> App:
    url = get_settings().database_url.get_secret_value()
    app = App(connector=PsycopgConnector(conninfo=libpq_conninfo(url)))
    for namespace, blueprint in blueprints.items():
        app.add_tasks_from(blueprint, namespace=namespace)
    app.add_tasks_from(recovery_blueprint(on_give_up or {}), namespace=RECOVERY_NAMESPACE)
    return app


def recovery_blueprint(on_give_up: Mapping[str, GiveUpHook]) -> Blueprint:
    blueprint = Blueprint()

    @blueprint.periodic(cron="* * * * *")
    @blueprint.task(name="recover_stalled", pass_context=True)
    async def recover_stalled(context: JobContext, timestamp: int) -> None:
        for job in await retry_stalled_jobs(context.app):
            hook = on_give_up.get(job.task_name)
            if hook is not None:
                await hook(job)

    return blueprint


async def retry_stalled_jobs(app: App, stalled_after_s: float = STALLED_AFTER_SECONDS) -> list[Job]:
    stalled = list(await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=stalled_after_s))
    given_up: list[Job] = []
    for job in stalled:
        if out_of_attempts(app, job):
            await app.job_manager.finish_job(job, status=Status.FAILED, delete_job=False)
            given_up.append(job)
        else:
            await app.job_manager.retry_job(job)
    if stalled:
        log.warning(
            "stalled_jobs_found", retried=len(stalled) - len(given_up), failed=len(given_up)
        )
    return given_up


def out_of_attempts(app: App, job: Job) -> bool:
    task = app.tasks.get(job.task_name)
    strategy = task.retry_strategy if task is not None else None
    if not isinstance(strategy, RetryStrategy):
        return True
    return strategy.max_attempts is not None and job.attempts >= strategy.max_attempts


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
