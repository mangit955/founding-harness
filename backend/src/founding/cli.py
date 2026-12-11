import argparse
import asyncio
from pathlib import Path
from uuid import UUID

import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from founding.apps import build_catalog, build_jobs, eval_environment
from founding.core.db import get_sessionmaker
from founding.core.identity import Org, OrgIdMismatch, find_org, get_or_create_org
from founding.core.jobs import a_worker_is_alive
from founding.core.knowledge.embedding import get_embedder
from founding.core.knowledge.service import get_or_create_source, ingest_files
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.core.telemetry import configure_logging
from founding.core.tracing import get_tracer
from founding.harness.agents import Agent, AgentVersion, seed_agent
from founding.harness.config import load_agent_config
from founding.harness.evals.models import EvalRun, list_results
from founding.harness.evals.runner import create_run, run_evaluation
from founding.harness.releases import ReleaseRefused, approve, get_version, publish, submit_draft

CLI_ACTOR = "cli"


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", "founding:migrations")
    command.upgrade(config, "head")


def read_markdown_files(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.glob("*.md"))}


async def ingest(org_slug: str, source_slug: str, directory: Path) -> None:
    settings = get_settings()
    async with get_sessionmaker()() as session:
        org = await find_org(session, org_slug)
        if org is None:
            raise SystemExit(f"no org called {org_slug}")
        source = await get_or_create_source(session, org.id, source_slug, name=source_slug)
        files = read_markdown_files(directory)
        stats = await ingest_files(
            session, get_embedder(), LocalBlobStore(settings.blob_dir), source, files
        )
        await session.commit()
    print(f"{org_slug}/{source_slug}: {stats}")


def read_seed_orgs(content: Path) -> list[tuple[UUID, str, str]]:
    raw = yaml.safe_load((content / "orgs.yaml").read_text())
    return [(UUID(org["id"]), org["slug"], org["name"]) for org in raw]


SEED_SOURCES = [("fluxgate", "fluxgate-docs", "fluxgate"), ("fluxgate", "handbook", "handbook")]
SEED_AGENTS = [
    ("fluxgate", "sdr", "fluxgate-sdr.yaml"),
    ("fluxgate", "employee", "fluxgate-employee.yaml"),
]


async def seed() -> None:
    content = get_settings().content_dir
    catalog = build_catalog()
    configs = []
    for org_slug, agent_slug, filename in SEED_AGENTS:
        config = load_agent_config(content / "agents" / filename)
        errors = catalog.validate_config(config)
        if errors:
            raise SystemExit(f"invalid agent config {filename}: " + "; ".join(errors))
        configs.append((org_slug, agent_slug, config))

    orgs = read_seed_orgs(content)
    async with get_sessionmaker()() as session:
        for org_id, slug, name in orgs:
            try:
                await get_or_create_org(session, slug, name, org_id)
            except OrgIdMismatch as error:
                raise SystemExit(
                    f"{error}; reset the database with `docker compose down -v`"
                ) from error
        await session.commit()
    for org_slug, source_slug, directory in SEED_SOURCES:
        await ingest(org_slug, source_slug, content / directory)

    org_ids = {slug: org_id for org_id, slug, _name in orgs}
    for org_slug, agent_slug, config in configs:
        async with get_sessionmaker()() as session:
            _agent, version = await seed_agent(session, org_ids[org_slug], agent_slug, config)
            await session.commit()
        name = f"{org_slug}/{agent_slug}"
        if version is None:
            print(f"{name}: Draft updated from content; `founding release {org_slug} {agent_slug}`")
        else:
            print(f"{name}: live version {version.number}")


async def _find_agent(org_slug: str, agent_slug: str) -> Agent:
    async with get_sessionmaker()() as session:
        agent = await session.scalar(
            select(Agent)
            .join(Org, Org.id == Agent.org_id)
            .where(Org.slug == org_slug, Agent.slug == agent_slug)
        )
    if agent is None:
        raise SystemExit(f"no agent {org_slug}/{agent_slug}")
    return agent


async def _evaluate(version: AgentVersion) -> EvalRun:
    async with get_sessionmaker()() as session:
        run = await create_run(session, version, CLI_ACTOR)
        await session.commit()
    print(f"Version {version.number}: Evaluation Run {run.id} on dataset {run.dataset}")
    finished = await run_evaluation(eval_environment(), version.org_id, run.id)
    async with get_sessionmaker()() as session:
        results = await list_results(session, finished)
    for result in results:
        mark = "pass" if result.passed else "FAIL"
        tag = "mandatory" if result.mandatory else "scored"
        seconds = result.latency_ms / 1000
        tokens = result.input_tokens + result.output_tokens
        print(
            f"{result.number:>3} {mark} {tag:<9} {seconds:6.1f}s {tokens:>7} tok  {result.case_id}"
        )
        for check in result.checks:
            if not check["passed"]:
                print(f"      {check['check']}: {check['detail']}")
        if result.error:
            print(f"      error: {result.error}")
    print(f"{finished.status}: {finished.passed_count}/{finished.case_count} passed")
    if finished.mandatory_failed:
        print("Mandatory Cases failed: " + ", ".join(finished.mandatory_failed))
    return finished


async def evaluate(org_slug: str, agent_slug: str, number: int | None, repeat: int) -> None:
    agent = await _find_agent(org_slug, agent_slug)
    async with get_sessionmaker()() as session:
        if number is None:
            if agent.live_version_id is None:
                raise SystemExit("the agent has no Live Version; pass --version")
            version = await session.get_one(AgentVersion, agent.live_version_id)
        else:
            version = await get_version(session, agent, number)
    runs = [await _evaluate(version) for _ in range(repeat)]
    if any(run.status == "failed" for run in runs):
        raise SystemExit(1)


async def release(org_slug: str, agent_slug: str, reason: str | None) -> None:
    agent = await _find_agent(org_slug, agent_slug)
    async with get_sessionmaker()() as session:
        try:
            version = await submit_draft(
                session, build_catalog(), LocalBlobStore(get_settings().blob_dir), agent, CLI_ACTOR
            )
        except ReleaseRefused as refusal:
            raise SystemExit(f"not submitted: {refusal}") from refusal
        await session.commit()
    if version.id == agent.live_version_id:
        raise SystemExit(f"the Draft is Version {version.number}, which is already live")
    run = await _evaluate(version)
    async with get_sessionmaker()() as session:
        agent = await session.get_one(Agent, agent.id)
        version = await session.get_one(AgentVersion, version.id)
        try:
            await approve(session, agent, version, CLI_ACTOR)
            await publish(session, agent, version, CLI_ACTOR, reason)
        except ReleaseRefused as refusal:
            raise SystemExit(f"not published: {refusal}") from refusal
        await session.commit()
    print(f"Version {version.number} is live (run {run.id})")


async def work() -> None:
    configure_logging(get_settings().log_level, get_settings().secret_values())
    get_tracer()
    jobs = build_jobs()
    async with jobs.open_async():
        await jobs.run_worker_async()


async def worker_alive() -> None:
    async with get_sessionmaker()() as session:
        if not await a_worker_is_alive(session):
            raise SystemExit("no worker heartbeat in the last 30 seconds")


def main() -> None:
    parser = argparse.ArgumentParser(prog="founding")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("seed", help="load the demo Orgs, their documents and Agents")
    sub.add_parser("worker", help="run background jobs such as lead summaries")
    sub.add_parser("worker-alive", help="exit non-zero unless a worker sent a heartbeat recently")
    eval_parser = sub.add_parser("eval", help="run an Agent's Eval Dataset against a Version")
    eval_parser.add_argument("org")
    eval_parser.add_argument("agent")
    eval_parser.add_argument(
        "--version", type=int, help="Version number; the Live Version if unset"
    )
    eval_parser.add_argument(
        "--repeat", type=int, default=1, help="how many runs, one after another"
    )
    release_parser = sub.add_parser(
        "release", help="submit the Draft, evaluate it, then approve and publish it if it passes"
    )
    release_parser.add_argument("org")
    release_parser.add_argument("agent")
    release_parser.add_argument("--reason")
    ingest_parser = sub.add_parser("ingest", help="load markdown files into a knowledge source")
    ingest_parser.add_argument("org")
    ingest_parser.add_argument("source")
    ingest_parser.add_argument("directory", type=Path)
    args = parser.parse_args()

    if args.command == "migrate":
        migrate()
    elif args.command == "seed":
        asyncio.run(seed())
    elif args.command == "worker":
        asyncio.run(work())
    elif args.command == "worker-alive":
        asyncio.run(worker_alive())
    elif args.command == "eval":
        configure_logging("WARNING", get_settings().secret_values())
        asyncio.run(evaluate(args.org, args.agent, args.version, args.repeat))
    elif args.command == "release":
        configure_logging("WARNING", get_settings().secret_values())
        asyncio.run(release(args.org, args.agent, args.reason))
    elif args.command == "ingest":
        asyncio.run(ingest(args.org, args.source, args.directory))


if __name__ == "__main__":
    main()
