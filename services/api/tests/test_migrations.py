"""Tests for the API database migrations (plan step P1.26; DO-05; ADR-0027).

Acceptance criterion: migrations upgrade and downgrade cleanly. The models and the hand-written
migration must also describe the same schema (no drift).
"""

from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from db_support import owner_url
from sqlalchemy import inspect, text
from tlo_api.db.migrate import downgrade, main, upgrade
from tlo_api.db.models import Base
from tlo_api.db.session import make_engine

URL = owner_url()
_FUNCTIONS = text(r"SELECT count(*) FROM pg_proc WHERE proname LIKE 'tlo\_%'")


def leftovers() -> tuple[set[str], int, int]:
    """Tables, tlo_* functions and row-level security policies left in the schema."""
    db = make_engine(URL)
    try:
        with db.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            functions = connection.execute(_FUNCTIONS).scalar_one()
            policies = connection.execute(text("SELECT count(*) FROM pg_policies")).scalar_one()
        return tables, functions, policies
    finally:
        db.dispose()


@pytest.mark.req("DO-05")
def test_migrations_upgrade_and_downgrade_cleanly() -> None:
    downgrade(URL)
    tables, functions, policies = leftovers()
    assert tables <= {"alembic_version"}
    assert (functions, policies) == (0, 0)
    upgrade(URL)
    tables, functions, policies = leftovers()
    assert {"tenants", "vehicles", "plans", "placements", "audit_entries"} <= tables
    assert functions == 3
    assert policies == 10  # 8 tenant-scoped tables, plus 2 on tenants
    downgrade(URL)
    upgrade(URL)


def test_the_models_and_the_migration_describe_the_same_schema() -> None:
    upgrade(URL)
    db = make_engine(URL)
    try:
        with db.connect() as connection:
            diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    finally:
        db.dispose()
    assert diff == []


def test_the_migration_command_needs_the_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TLO_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        main(["upgrade"])
    monkeypatch.setenv("TLO_DATABASE_URL", URL)
    assert main(["upgrade"]) == 0
    assert main(["upgrade", "head"]) == 0


def test_a_downgrade_is_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TLO_ENV", "production")
    with pytest.raises(PermissionError, match="production"):
        downgrade(URL)
    monkeypatch.setenv("TLO_DATABASE_URL", URL)
    with pytest.raises(PermissionError):
        main(["downgrade"])
