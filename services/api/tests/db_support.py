"""Shared set-up of the database tests (plan step P1.26).

``TEST_DATABASE_URL`` names a disposable PostgreSQL database and a login that owns it (the
migrator). The tests create the API's own login, ``tlo_api_test``, a member of ``tlo_app`` and
nothing more, and run the tenant sessions with it. Without the URL the tests are skipped,
unless ``REQUIRE_DB_TESTS=1`` (CI), which makes a missing database an error.
"""

from __future__ import annotations

import os
import secrets
from typing import Final

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from tlo_api.db.session import make_engine

APP_LOGIN: Final = "tlo_api_test"
#: A fresh random password per test run: nothing to keep secret in the repository.
_APP_PASSWORD: Final = secrets.token_urlsafe(24)


def owner_url() -> str:
    """The migrator's URL, or skip (or fail in CI) when no test database is configured."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url is None:
        if os.environ.get("REQUIRE_DB_TESTS") == "1":
            raise RuntimeError("REQUIRE_DB_TESTS=1 but TEST_DATABASE_URL is not set")
        pytest.skip("no test database (set TEST_DATABASE_URL)", allow_module_level=True)
    return url


def app_engine(owner: Engine, url: str) -> Engine:
    """Create (or reset) the API's test login and return an engine logged in with it."""
    with owner.begin() as connection:
        connection.execute(
            text(f"""
            DO $$ BEGIN
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_LOGIN}') THEN
                CREATE ROLE {APP_LOGIN} LOGIN NOSUPERUSER NOBYPASSRLS;
              END IF;
            END $$
        """)
        )
        connection.execute(text(f"ALTER ROLE {APP_LOGIN} PASSWORD '{_APP_PASSWORD}'"))
        connection.execute(text(f"GRANT tlo_app TO {APP_LOGIN}"))
    login = make_url(url).set(username=APP_LOGIN, password=_APP_PASSWORD)
    return make_engine(login.render_as_string(hide_password=False))
