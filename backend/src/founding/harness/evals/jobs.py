from collections.abc import Callable
from uuid import UUID

from procrastinate import Blueprint, RetryStrategy
from procrastinate.jobs import Job

from founding.core.jobs import GiveUpHook, JobQueue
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

    return blueprint


def fail_lost_run(environment: Callable[[], EvalEnvironment]) -> GiveUpHook:
    async def fail(job: Job) -> None:
        lost = WorkerLost(f"its worker stopped on each of {job.attempts + 1} attempts")
        await fail_run(environment(), UUID(str(job.task_kwargs["run_id"])), lost)

    return fail
