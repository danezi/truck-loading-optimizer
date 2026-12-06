"""Reading and verifying the audit trail (DO-05, SE-02; ADR-0027).

The trigger ``tlo_audit`` (first migration) writes one entry per inserted, updated or deleted
row of a business table. Each entry's hash is the SHA-256 of its fields, each written as
``<length>:<text>`` one after the other (so that no content can move between fields)::

    prev_hash, tenant, table, action, row, actor, time (UTC, microseconds), old row, new row

with the rows in PostgreSQL's ``jsonb`` text form. Recomputing the chain finds an entry that
was edited, removed or inserted out of order; the table itself refuses update, delete and
truncate. Someone able to disable the triggers could rewrite a whole chain: :func:`chain_head`
gives the value to anchor outside the database (planned with the operations steps).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

__all__ = ["AuditRecord", "audit_records", "chain_head", "expected_hash", "verify_chain"]

_GENESIS: Final = "0" * 64

#: The entries with the time in the same text form as the trigger hashes it.
_RECORDS: Final = text(
    "SELECT id, tenant_id::text, actor, action, table_name, row_id::text, "
    "to_char(at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'), "
    "old_data::text, new_data::text, prev_hash, hash FROM audit_entries ORDER BY id"
)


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


def expected_hash(record: AuditRecord, prev: str) -> str:
    """The hash an entry must have after ``prev`` (same formula as the trigger)."""
    parts = (prev, record.tenant_id, record.table_name, record.action, record.row_id,
             record.actor, record.at, record.old_data or "", record.new_data or "")  # fmt: skip
    payload = "".join(f"{len(part)}:{part}" for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_chain(records: list[AuditRecord]) -> int | None:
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
