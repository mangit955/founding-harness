import argparse
import asyncio
from pathlib import Path
from uuid import UUID

import yaml
from alembic import command
from alembic.config import Config

from founding.apps import build_catalog, build_jobs
from founding.core.db import get_sessionmaker
from founding.core.identity import OrgIdMismatch, find_org, get_or_create_org
from founding.core.jobs import a_worker_is_alive
from founding.core.knowledge.embedding import get_embedder
from founding.core.knowledge.service import get_or_create_source, ingest_files
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.core.telemetry import configure_logging
from founding.harness.agents import upsert_live_agent
from founding.harness.config import load_agent_config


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


async def seed() -> None:
    content = get_settings().content_dir
    config = load_agent_config(content / "agents" / "fluxgate-sdr.yaml")
    errors = build_catalog().validate_config(config)
    if errors:
        raise SystemExit("invalid agent config: " + "; ".join(errors))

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
    await ingest("fluxgate", "fluxgate-docs", content / "fluxgate")

    fluxgate_id = next(org_id for org_id, slug, _name in orgs if slug == "fluxgate")
    async with get_sessionmaker()() as session:
        version = await upsert_live_agent(session, fluxgate_id, "sdr", config)
        await session.commit()
    print(f"fluxgate/sdr: live version {version.number}")


async def work() -> None:
    configure_logging(get_settings().log_level)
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
    sub.add_parser("seed", help="load the demo Orgs, Fluxgate docs and agent")
    sub.add_parser("worker", help="run background jobs such as lead summaries")
    sub.add_parser("worker-alive", help="exit non-zero unless a worker sent a heartbeat recently")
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
    elif args.command == "ingest":
        asyncio.run(ingest(args.org, args.source, args.directory))


if __name__ == "__main__":
    main()
