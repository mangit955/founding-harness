"""Operator CLI. `founding migrate` upgrades the database; later slices add more commands."""

import argparse

from alembic import command
from alembic.config import Config


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", "founding:migrations")
    command.upgrade(config, "head")


def main() -> None:
    parser = argparse.ArgumentParser(prog="founding")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    args = parser.parse_args()

    if args.command == "migrate":
        migrate()


if __name__ == "__main__":
    main()
