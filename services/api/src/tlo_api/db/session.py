"""Engines with timeouts and sessions bound to one tenant (SE-05; ADR-0027).

The API connects with its own login role, a member of the group role ``tlo_app``: not the
schema owner, not a superuser, without ``BYPASSRLS``. A tenant session refuses any other
connection, and at the start of every transaction (also after a commit inside the block) sets
``app.tenant_id`` and ``app.actor`` for that transaction only; a commit inside the block is
refused by SQLAlchemy, so no statement runs without them. PostgreSQL row-level security
then shows and accepts only the tenant's rows, whatever query runs, and the audit trigger
records the actor. Transactions run in READ COMMITTED, which the audit chain needs.

Residual risk (threat T11): code running inside a session could call ``set_config`` itself;
every repository query also filters by its own tenant, so such a switch reaches no data.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction

__all__ = ["APP_ROLE", "PrivilegedConnectionError", "make_engine", "tenant_session"]

#: The group role the API's login role belongs to (created by the first migration).
APP_ROLE: Final = "tlo_app"

#: Connection and statement timeouts (CLAUDE.md section 2.5: timeouts on every external call).
_CONNECT_TIMEOUT_S: Final = 5
_STATEMENT_TIMEOUT_MS: Final = 30_000

#: An actor is an account identifier, never a name or free text (it is hashed in the audit).
_ACTOR: Final = re.compile(r"[A-Za-z0-9._:@-]{1,120}")

#: Also refused: membership of the audit reader role (ADR-0056), which reads every tenant's
#: audit entries; ``CASE`` because the role exists only from migration 0009 on.
_PRIVILEGES: Final = text("""
    SELECT r.rolsuper OR r.rolbypassrls
           OR EXISTS (SELECT 1 FROM pg_tables t WHERE t.schemaname = 'public'
                      AND t.tablename = 'tenants' AND t.tableowner = current_user)
           OR CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tlo_audit_reader')
                   THEN pg_has_role(current_user, 'tlo_audit_reader', 'MEMBER')
                   ELSE false END
    FROM pg_roles r WHERE r.rolname = current_user
""")


class PrivilegedConnectionError(RuntimeError):
    """Raised when a tenant session would run with more rights than the API role.

    That is as the owner, a superuser, with ``BYPASSRLS`` or as a member of the audit reader.
    """


def make_engine(url: str) -> Engine:
    """An engine for the API database, with connection and statement timeouts.

    Args:
        url: SQLAlchemy URL, e.g. ``postgresql+psycopg://user:password@host/db``.
    """
    return create_engine(url, pool_pre_ping=True, isolation_level="READ COMMITTED",
                         connect_args={
                             "connect_timeout": _CONNECT_TIMEOUT_S,
                             "options": f"-c statement_timeout={_STATEMENT_TIMEOUT_MS}",
                         })  # fmt: skip


@contextmanager
def tenant_session(engine: Engine, tenant_id: uuid.UUID, actor: str) -> Iterator[Session]:
    """A session that sees and writes only ``tenant_id``'s rows; commits on success.

    Args:
        engine: An engine logged in as the API role (see :func:`make_engine`).
        tenant_id: The tenant every statement is limited to.
        actor: Who acts, recorded in the audit trail: an account identifier (letters, digits,
            ``. _ : @ -``, at most 120 characters).

    Yields:
        The session, inside its transaction.

    Raises:
        ValueError: If ``actor`` is not an account identifier.
        PrivilegedConnectionError: If the connection could bypass row-level security.
    """
    if not _ACTOR.fullmatch(actor):
        raise ValueError("actor must be an account identifier of 1 to 120 safe characters")
    with Session(engine) as session:

        @event.listens_for(session, "after_begin")
        def scope(_: Session, __: SessionTransaction, connection: Connection) -> None:
            if connection.execute(_PRIVILEGES).scalar_one():
                raise PrivilegedConnectionError(
                    "tenant sessions must not run as owner, superuser, with BYPASSRLS or as an "
                    "audit reader"
                )
            connection.execute(text("SELECT set_config('app.tenant_id', :tenant, true), "
                                    "set_config('app.actor', :actor, true)"),
                               {"tenant": str(tenant_id), "actor": actor})  # fmt: skip

        with session.begin():
            session.connection()  # start now: a privileged login is refused on entry
            yield session
