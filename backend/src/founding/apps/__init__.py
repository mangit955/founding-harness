from procrastinate import App

from founding.apps.sdr.summary import blueprint as sdr_jobs
from founding.apps.sdr.tools import register_sdr
from founding.core.jobs import build_job_app
from founding.harness.builtin import register_builtins
from founding.harness.catalog import Catalog


def build_catalog() -> Catalog:
    catalog = Catalog()
    register_builtins(catalog)
    register_sdr(catalog)
    return catalog


def build_jobs() -> App:
    return build_job_app({"sdr": sdr_jobs})
