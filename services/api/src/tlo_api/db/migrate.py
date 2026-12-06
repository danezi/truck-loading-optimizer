"""Run the Alembic migrations from code or the command line (ADR-0027).

Usage::

    uv run python -m tlo_api.db.migrate upgrade      # to the latest revision (make db-migrate)
    uv run python -m tlo_api.db.migrate downgrade    # back to an empty schema

The database URL comes from ``TLO_DATABASE_URL`` (never from a file in the repository).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config

__all__ = ["alembic_config", "downgrade", "main", "upgrade"]

_SCRIPTS: Final = Path(__file__).resolve().parent / "migrations"


def alembic_config(url: str) -> Config:
    """An Alembic configuration for this package's migrations and a database URL."""
    config = Config()
    config.set_main_option("script_location", str(_SCRIPTS))
    # ConfigParser interpolates "%": a password with "%" must be escaped.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def upgrade(url: str, revision: str = "head") -> None:
    """Migrate the database up to ``revision``."""
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str, revision: str = "base") -> None:
    """Migrate the database down to ``revision``.

    Raises:
        PermissionError: If ``TLO_ENV`` is ``production``: a downgrade deletes the audit trail.
    """
    if os.environ.get("TLO_ENV") == "production":
        raise PermissionError("downgrades are refused in production (they delete the audit trail)")
    command.downgrade(alembic_config(url), revision)


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point; the URL comes from ``TLO_DATABASE_URL``."""
    parser = argparse.ArgumentParser(description="Run the API database migrations")
    parser.add_argument("action", choices=["upgrade", "downgrade"])
    parser.add_argument("revision", nargs="?")
    args = parser.parse_args(argv)
    url = os.environ.get("TLO_DATABASE_URL")
    if not url:
        parser.error("set TLO_DATABASE_URL")
    if args.action == "upgrade":
        upgrade(url, args.revision or "head")
    else:
        downgrade(url, args.revision or "base")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
