from collections.abc import Callable
from uuid import UUID

from procrastinate import Blueprint, JobContext, RetryStrategy

from founding.core.jobs import JobQueue, retry_stalled_jobs
from founding.harness.evals.runner import EvalEnvironment, fail_run, run_evaluation

RUN_TASK = "evals:run"
EVAL_ATTEMPTS = 3


class WorkerLost(Exception):
    pass


def run_lock(run_id: UUID) -> str:
    return f"eval-run:{run_id}"


async def defer_run(queue: JobQueue, org_id: UUID, run_id: UUID) -> None:
    await queue.defer(
        RUN_TASK, queueing_lock=run_lock(run_id), org_id=str(org_id), run_id=str(run_id)
    )


def eval_blueprint(environment: Callable[[], EvalEnvironment]) -> Blueprint:
    blueprint = Blueprint()

    @blueprint.task(
        name="run", retry=RetryStrategy(max_attempts=EVAL_ATTEMPTS, exponential_wait=10)
    )
    async def run_job(org_id: str, run_id: str) -> None:
        await run_evaluation(environment(), UUID(org_id), UUID(run_id))

    @blueprint.periodic(cron="* * * * *")
    @blueprint.task(name="recover_stalled_jobs", pass_context=True)
    async def recover_stalled_jobs(context: JobContext, timestamp: int) -> None:
        for job in await retry_stalled_jobs(context.app):
            if job.task_name == RUN_TASK:
                lost = WorkerLost(f"its worker stopped on each of {job.attempts + 1} attempts")
                await fail_run(environment(), UUID(str(job.task_kwargs["run_id"])), lost)

    return blueprint
