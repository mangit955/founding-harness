from procrastinate import App

from founding.apps.sdr.summary import sdr_blueprint
from founding.apps.sdr.tools import register_sdr
from founding.core.db import get_sessionmaker
from founding.core.inference import build_model
from founding.core.jobs import build_job_app
from founding.core.knowledge.embedding import get_embedder
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.core.tracing import get_tracer
from founding.harness.builtin import register_builtins
from founding.harness.catalog import Catalog
from founding.harness.evals.jobs import RUN_TASK, eval_blueprint, fail_lost_run
from founding.harness.evals.runner import EvalEnvironment


def build_catalog() -> Catalog:
    catalog = Catalog()
    register_builtins(catalog)
    register_sdr(catalog)
    return catalog


def eval_environment() -> EvalEnvironment:
    settings = get_settings()
    return EvalEnvironment(
        catalog=build_catalog(),
        sessions=get_sessionmaker(),
        embedder=get_embedder(),
        model_factory=build_model,
        blobs=LocalBlobStore(settings.blob_dir),
        content_dir=settings.content_dir,
        tracer=get_tracer(),
    )


def build_jobs() -> App:
    return build_job_app(
        {"sdr": sdr_blueprint(), "evals": eval_blueprint(eval_environment)},
        on_give_up={RUN_TASK: fail_lost_run(eval_environment)},
    )
