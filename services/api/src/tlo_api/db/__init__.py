"""Persistence of the API: models, migrations, tenant sessions and repositories (ADR-0027).

- :mod:`tlo_api.db.models`: SQLAlchemy 2 models; every business row carries its ``tenant_id``.
- :mod:`tlo_api.db.session`: engines with timeouts, and sessions bound to one tenant (PostgreSQL
  row-level security under a non-superuser role).
- :mod:`tlo_api.db.repository`: the only way the API reads and writes business data; every
  query also filters by tenant (defence in depth).
- :mod:`tlo_api.db.audit`: the append-only, hash-chained audit trail and its verification.
- :mod:`tlo_api.db.migrate`: Alembic migrations, run with ``make db-migrate``.

Requirements: DO-05, SE-02, SE-05.
"""
