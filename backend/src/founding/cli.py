"""Operator CLI.

    founding migrate                         apply database migrations
    founding seed                            create the Fluxgate Org, its docs and its Agent
    founding ingest ORG SOURCE DIRECTORY     (re)load a folder of markdown into a Knowledge Source

Every command is safe to run again: unchanged data is left alone.
"""

import argparse
import asyncio
from pathlib import Path

import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from founding.apps import build_catalog
from founding.core.db import get_sessionmaker
from founding.core.identity import Org
from founding.core.knowledge.embedding import get_embedder
from founding.core.knowledge.service import get_or_create_source, ingest_files
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.harness.agents import upsert_live_agent
from founding.harness.config import AgentConfig


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", "founding:migrations")
    command.upgrade(config, "head")


async def get_or_create_org(session: AsyncSession, slug: str, name: str) -> Org:
    org = await session.scalar(select(Org).where(Org.slug == slug))
    if org is None:
        org = Org(slug=slug, name=name)
        session.add(org)
        await session.flush()
    return org


def read_markdown_files(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.glob("*.md"))}


async def ingest(org_slug: str, source_slug: str, directory: Path) -> None:
    settings = get_settings()
    async with get_sessionmaker()() as session:
        org = await session.scalar(select(Org).where(Org.slug == org_slug))
        if org is None:
            raise SystemExit(f"no org called {org_slug}")
        source = await get_or_create_source(session, org.id, source_slug, name=source_slug)
        files = read_markdown_files(directory)
        stats = await ingest_files(
            session, get_embedder(), LocalBlobStore(settings.blob_dir), source, files
        )
        await session.commit()
    print(f"{org_slug}/{source_slug}: {stats}")


async def seed() -> None:
    """The demo data: Org "fluxgate", Knowledge Source "fluxgate-docs" and Agent "sdr"."""
    content = get_settings().content_dir
    config = AgentConfig.model_validate(
        yaml.safe_load((content / "agents" / "fluxgate-sdr.yaml").read_text())
    )
    errors = build_catalog().validate_config(config)
    if errors:
        raise SystemExit("invalid agent config: " + "; ".join(errors))

    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, "fluxgate", "Fluxgate")
        await session.commit()
    await ingest("fluxgate", "fluxgate-docs", content / "fluxgate")

    async with get_sessionmaker()() as session:
        org = await get_or_create_org(session, "fluxgate", "Fluxgate")
        version = await upsert_live_agent(session, org.id, "sdr", config)
        await session.commit()
    print(f"fluxgate/sdr: live version {version.number}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="founding")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("seed", help="load the Fluxgate demo org, docs and agent")
    ingest_parser = sub.add_parser("ingest", help="load markdown files into a knowledge source")
    ingest_parser.add_argument("org")
    ingest_parser.add_argument("source")
    ingest_parser.add_argument("directory", type=Path)
    args = parser.parse_args()

    if args.command == "migrate":
        migrate()
    elif args.command == "seed":
        asyncio.run(seed())
    elif args.command == "ingest":
        asyncio.run(ingest(args.org, args.source, args.directory))


if __name__ == "__main__":
    main()
