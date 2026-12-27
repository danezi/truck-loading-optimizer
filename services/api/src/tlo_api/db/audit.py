"""Reading and verifying the audit trail (DO-05, SE-02; ADR-0027).

The trigger ``tlo_audit`` (first migration) writes one entry per inserted, updated or deleted
row of a business table. Each entry's hash is the SHA-256 of its fields, each written as
``<length>:<text>`` one after the other (so that no content can move between fields)::

    prev_hash, tenant, table, action, row, actor, time (UTC, microseconds), old row, new row

with the rows in PostgreSQL's ``jsonb`` text form. Recomputing the chain finds an entry that
was edited, removed or inserted out of order; the table itself refuses update, delete and
truncate. Someone able to disable the triggers could rewrite a whole chain: :func:`chain_head`
gives the value to anchor outside the database, and :mod:`tlo_api.db.audit_check` checks every
tenant's chain and the anchors of an earlier run (ADR-0056).
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from sqlalchemy import Connection, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session
from sqlalchemy.types import Uuid

__all__ = [
    "AuditRecord",
    "audit_records",
    "chain_head",
    "expected_hash",
    "iter_records",
    "verify_chain",
]

_GENESIS: Final = "0" * 64

#: The entries with the time in the same text form as the trigger hashes it.
_COLUMNS: Final = (
    "SELECT id, tenant_id::text, actor, action, table_name, row_id::text, "
    "to_char(at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'), "
    "old_data::text, new_data::text, prev_hash, hash FROM audit_entries"
)
_RECORDS: Final = text(f"{_COLUMNS} ORDER BY id")
#: Every tenant's entries (the reader role of ADR-0056 sees them all), tenant by tenant.
_ALL: Final = text(f"{_COLUMNS} ORDER BY tenant_id, id")
_SOME: Final = text(f"{_COLUMNS} WHERE tenant_id = ANY(:tenants) ORDER BY tenant_id, id"
                    ).bindparams(bindparam("tenants", type_=ARRAY(Uuid)))  # fmt: skip


@dataclass(frozen=True)
class AuditRecord:
    """One audit entry as stored (row images in ``jsonb`` text form)."""

    id: int
    tenant_id: str
    actor: str
    action: str
    table_name: str
    row_id: str
    at: str
    old_data: str | None
    new_data: str | None
    prev_hash: str
    hash: str


def audit_records(session: Session) -> list[AuditRecord]:
    """The audit entries visible to the session (its tenant), oldest first."""
    rows = session.execute(_RECORDS)
    return [AuditRecord(*row) for row in rows]


def iter_records(connection: Connection, tenants: Iterable[uuid.UUID] | None = None,
                 batch: int = 1000) -> Iterator[AuditRecord]:  # fmt: skip
    """The entries the connection may read, tenant by tenant, oldest first, streamed.

    Args:
        connection: A connection, typically of the audit reader role.
        tenants: Only these tenants; ``None`` for all.
        batch: Rows fetched at a time (the trail is never loaded whole).
    """
    query = _ALL if tenants is None else _SOME.bindparams(tenants=sorted(tenants))
    result = connection.execution_options(stream_results=True, yield_per=batch).execute(query)
    for row in result:
        yield AuditRecord(*row)


def expected_hash(record: AuditRecord, prev: str) -> str:
    """The hash an entry must have after ``prev`` (same formula as the trigger)."""
    parts = (prev, record.tenant_id, record.table_name, record.action, record.row_id,
             record.actor, record.at, record.old_data or "", record.new_data or "")  # fmt: skip
    payload = "".join(f"{len(part)}:{part}" for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_chain(records: Iterable[AuditRecord]) -> int | None:
    """The id of the first entry that breaks the chain, or ``None`` when it is intact.

    Args:
        records: One tenant's entries, oldest first.
    """
    prev = _GENESIS
    for record in records:
        if record.prev_hash != prev or record.hash != expected_hash(record, prev):
            return record.id
        prev = record.hash
    return None


def chain_head(records: list[AuditRecord]) -> tuple[int, str] | None:
    """The last entry's id and hash: the value to anchor outside the database."""
    return (records[-1].id, records[-1].hash) if records else None
