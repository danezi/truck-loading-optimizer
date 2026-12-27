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
    # audit, audit immutable, touch, API key guard, idempotency purge, due and purged webhooks,
    # webhook guard, one single sign-on kind per tenant
    assert functions == 9
    # 23 tenant-scoped tables (OIDC since 0007, SAML since 0008, customers since 0009),
    # 2 on tenants, idempotency purge, webhook owner read and purge, the audit reader (0009)
    assert policies == 29
    downgrade(URL)
    upgrade(URL)


@pytest.mark.req("SE-02")
def test_a_downgrade_never_widens_a_grant_limited_to_a_customer() -> None:
    """Without its column a grant for one customer would cover every customer (ADR-0056)."""
    import secrets
    import uuid

    from db_support import app_engine
    from tlo_api.auth.admin import create_tenant
    from tlo_api.auth.principal import Grant, Role
    from tlo_api.auth.service import create_user
    from tlo_api.db.repository import Repository
    from tlo_api.db.session import tenant_session

    upgrade(URL)
    owner = make_engine(URL)
    api = app_engine(owner, URL)
    try:
        tenant = create_tenant(owner, "Scoped", "admin", secrets.token_urlsafe(18))
        with tenant_session(api, tenant, "test") as session:
            customer = Repository(session, tenant).add_customer("Alpha", None)
            limited = create_user(
                session,
                tenant,
                "limited",
                secrets.token_urlsafe(18),
                [Grant(Role.PLANNER, None, customer), Grant(Role.LOADER)],
            )
        downgrade(URL, "0008")
        with owner.begin() as connection:
            connection.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)}
            )
            roles = connection.execute(
                text("SELECT role FROM role_assignments WHERE user_id = :u"), {"u": limited}
            ).all()
        assert [r for (r,) in roles] == ["loader"]  # the limited grant is gone, not widened
        assert isinstance(limited, uuid.UUID)
    finally:
        api.dispose()
        owner.dispose()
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


def test_downgrading_the_accounts_keeps_the_audit_of_the_first_revision() -> None:
    import uuid as _uuid

    from sqlalchemy.orm import Session

    upgrade(URL)
    downgrade(URL, "0001")
    db = make_engine(URL)
    tenant = _uuid.uuid4()
    try:
        with Session(db) as session, session.begin():
            session.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                            {"t": str(tenant)})  # fmt: skip
            session.execute(text("INSERT INTO tenants (id, name) VALUES (:t, 'x')"), {"t": tenant})
            session.execute(text("INSERT INTO sites (id, tenant_id, name) VALUES (:i, :t, 'D')"),
                            {"i": _uuid.uuid4(), "t": tenant})  # fmt: skip
            image = session.execute(text("SELECT new_data FROM audit_entries WHERE tenant_id = :t"),
                                    {"t": tenant}).scalar_one()  # fmt: skip
        assert {"id", "tenant_id", "name", "created_at", "updated_at"} <= set(image)
    finally:
        db.dispose()
        downgrade(URL)
        upgrade(URL)
