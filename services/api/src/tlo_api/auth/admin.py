"""Provision a tenant and its first administrator from the command line (ADR-0028).

Usage (as the schema owner, never as the API login)::

    export ADMIN_DATABASE_URL=postgresql+psycopg://owner@host/db
    uv run python -m tlo_api.auth.admin create-tenant "Acme Logistics" --admin-login admin

The password is asked for twice without echo; ``ADMIN_PASSWORD`` is for automation only (an
environment variable can leak through process listings). It is never printed.
The command prints the new tenant identifier (needed to sign in).
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import uuid

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from tlo_api.auth.principal import Role
from tlo_api.auth.service import create_user
from tlo_api.db.models import Tenant
from tlo_api.db.session import make_engine

__all__ = ["create_tenant", "main"]


def create_tenant(owner: Engine, name: str, admin_login: str, password: str) -> uuid.UUID:
    """Create a tenant and an administrator account with the given password (audited).

    Args:
        owner: An engine logged in as the schema owner.
        name: Name of the tenant (a company, not a person).
        admin_login: Login identifier of the first administrator.
        password: Its password (12 to 1024 characters).

    Returns:
        The tenant identifier.

    Raises:
        ValueError: If the password is not acceptable.
    """
    tenant_id = uuid.uuid4()
    with Session(owner) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true), "
                             "set_config('app.actor', 'bootstrap', true)"),
                        {"t": str(tenant_id)})  # fmt: skip
        session.add(Tenant(id=tenant_id, name=name))
        session.flush()
        create_user(session, tenant_id, admin_login, password, [(Role.ADMIN, None)])
    return tenant_id


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point (see the module docstring)."""
    parser = argparse.ArgumentParser(description="Provision a tenant and its administrator")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-tenant", help="create a tenant and its first administrator")
    create.add_argument("name")
    create.add_argument("--admin-login", required=True)
    args = parser.parse_args(argv)
    url = os.environ.get("ADMIN_DATABASE_URL")
    if not url:
        parser.error("set ADMIN_DATABASE_URL (the schema owner's database URL)")
    if not re.fullmatch(r"[A-Za-z0-9._@-]{3,120}", args.admin_login):
        parser.error("--admin-login: 3 to 120 letters, digits or . _ @ -")
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        password = getpass.getpass("Administrator password: ")
        if getpass.getpass("Repeat the password: ") != password:
            parser.error("the passwords differ")
    owner = make_engine(url)
    try:
        tenant_id = create_tenant(owner, args.name, args.admin_login, password)
    finally:
        owner.dispose()
    print(tenant_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
