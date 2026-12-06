"""Alembic environment: run the migrations online against the configured database."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from tlo_api.db.models import Base

target_metadata = Base.metadata


def run() -> None:
    """Apply the migrations in one transaction per revision (online mode only)."""
    if context.is_offline_mode():
        raise RuntimeError("offline migrations are not supported: run against a database")
    url = context.config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError("no database URL: set TLO_DATABASE_URL")
    engine = create_engine(url, connect_args={"connect_timeout": 10})
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          transaction_per_migration=True)  # fmt: skip
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
