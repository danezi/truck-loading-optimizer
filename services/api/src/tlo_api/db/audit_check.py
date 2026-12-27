"""Check every tenant's audit chain: ``python -m tlo_api.db.audit_check`` (SE-02, DO-05).

The operator's command of ADR-0056 (``make audit-check``). It connects with
``TLO_AUDIT_DATABASE_URL``: a login of the group role ``tlo_audit_reader``, which may read the
audit entries of every tenant and nothing else. Everything is read in one ``REPEATABLE READ``,
read-only transaction, so the check sees one consistent state while the API keeps writing.

For each tenant it prints one JSON line (identifiers and hashes only, no row data, no actor)::

    {"tenant": "...", "entries": 42, "head_id": 1234, "head_hash": "...",
     "status": "ok", "first_broken_id": null}

``status`` is ``ok``, ``broken`` (an entry was edited, removed or inserted: ``first_broken_id``
names the first one) or ``anchor_mismatch``. The output of a run is the next run's anchor file
(``--anchors``): each anchored head must still be in the chain with the same hash. That finds a
chain rewritten as a whole by someone able to disable the triggers, and entries removed from
its end, as long as the anchors are kept outside the database (threat T27).

Exit codes: 0 every chain intact; 1 tampering found; 2 usage or configuration error;
3 database error (unreachable, missing rights).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from tlo_api.db.audit import AuditRecord, expected_hash, iter_records

__all__ = ["Anchor", "TenantChain", "check_chains", "main", "read_anchors"]

_GENESIS: Final = "0" * 64
_CONNECT_TIMEOUT_S: Final = 10
OK, TAMPERED, USAGE, DATABASE = 0, 1, 2, 3


@dataclass(frozen=True)
class Anchor:
    """A chain head saved by an earlier run."""

    head_id: int
    head_hash: str


@dataclass(frozen=True)
class TenantChain:
    """The result for one tenant: one line of the output."""

    tenant: str
    entries: int
    head_id: int | None
    head_hash: str | None
    status: str
    first_broken_id: int | None

    def line(self) -> str:
        """The JSON line printed for this tenant (keys in a fixed order)."""
        return json.dumps({"tenant": self.tenant, "entries": self.entries,
                           "head_id": self.head_id, "head_hash": self.head_hash,
                           "status": self.status,
                           "first_broken_id": self.first_broken_id})  # fmt: skip


class _Chain:
    """One tenant's chain, checked entry by entry as it streams in."""

    def __init__(self, tenant: str, anchor: Anchor | None) -> None:
        self.tenant, self.anchor = tenant, anchor
        self.prev, self.entries = _GENESIS, 0
        self.broken: int | None = None
        self.anchor_found = False
        self.head: AuditRecord | None = None

    def add(self, record: AuditRecord) -> None:
        self.entries += 1
        self.head = record
        if self.anchor is not None and record.id == self.anchor.head_id:
            self.anchor_found = record.hash == self.anchor.head_hash
        intact = (record.prev_hash == self.prev
                  and record.hash == expected_hash(record, self.prev))  # fmt: skip
        if self.broken is None and not intact:
            self.broken = record.id
        self.prev = record.hash

    def result(self) -> TenantChain:
        if self.broken is not None:
            status = "broken"
        elif self.anchor is not None and not self.anchor_found:
            status = "anchor_mismatch"
        else:
            status = "ok"
        head = self.head
        return TenantChain(self.tenant, self.entries, head.id if head else None,
                           head.hash if head else None, status, self.broken)  # fmt: skip


def check_chains(records: Iterable[AuditRecord],
                 anchors: dict[str, Anchor] | None = None) -> Iterator[TenantChain]:  # fmt: skip
    """Check the chains of ``records`` (tenant by tenant, oldest first) against ``anchors``.

    A tenant with an anchor but no entry any more is an ``anchor_mismatch`` too (its whole
    trail is gone). Results come in the order of the records, then the anchored tenants that
    had no entry, sorted.

    Example:
        >>> [c.status for c in check_chains([])]
        []
    """
    anchors = anchors or {}
    seen: set[str] = set()
    chain: _Chain | None = None
    for record in records:
        if chain is None or record.tenant_id != chain.tenant:
            if chain is not None:
                yield chain.result()
            seen.add(record.tenant_id)
            chain = _Chain(record.tenant_id, anchors.get(record.tenant_id))
        chain.add(record)
    if chain is not None:
        yield chain.result()
    for tenant in sorted(set(anchors) - seen):
        yield _Chain(tenant, anchors[tenant]).result()


def read_anchors(lines: Iterable[str]) -> dict[str, Anchor]:
    """The heads of an earlier run's output; tenants without entries then have no anchor.

    Raises:
        ValueError: If a line is not a result line of this command.
    """
    anchors: dict[str, Anchor] = {}
    for number, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
            tenant = str(uuid.UUID(entry["tenant"]))
            head_id, head_hash = entry["head_id"], entry["head_hash"]
        except (ValueError, KeyError, TypeError):
            raise ValueError(f"anchor line {number} is not a result line") from None
        if head_id is None:
            continue
        if not isinstance(head_id, int) or not isinstance(head_hash, str):
            raise ValueError(f"anchor line {number} is not a result line")
        anchors[tenant] = Anchor(head_id, head_hash)
    return anchors


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m tlo_api.db.audit_check",
        description="Check the audit chain of every tenant (connects with "
                    "TLO_AUDIT_DATABASE_URL, a login of the tlo_audit_reader role).")  # fmt: skip
    parser.add_argument("--anchors", type=Path, help="output of an earlier run to compare with")
    parser.add_argument("--tenant", type=uuid.UUID, action="append",
                        help="check only this tenant (repeatable)")  # fmt: skip
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, out: TextIO | None = None,
         err: TextIO | None = None) -> int:  # fmt: skip
    """Run the check; the exit code says whether every chain is intact (see the module)."""
    out, err = out or sys.stdout, err or sys.stderr
    try:
        args = _arguments(argv)
    except SystemExit as stop:  # --help (0) or a usage error (2)
        return int(stop.code or 0)
    url = os.environ.get("TLO_AUDIT_DATABASE_URL")
    if not url:
        print("set TLO_AUDIT_DATABASE_URL", file=err)
        return USAGE
    anchors: dict[str, Anchor] = {}
    if args.anchors is not None:
        try:
            anchors = read_anchors(args.anchors.read_text(encoding="utf-8").splitlines())
        except (OSError, ValueError) as error:
            print(f"cannot use the anchors: {error}", file=err)
            return USAGE
    if args.tenant:
        wanted = {str(t) for t in args.tenant}
        anchors = {t: a for t, a in anchors.items() if t in wanted}
    tampered = False
    try:
        engine = create_engine(url, connect_args={"connect_timeout": _CONNECT_TIMEOUT_S})
    except (SQLAlchemyError, ValueError):
        print("the database URL is not usable", file=err)  # never echo it: it holds a password
        return USAGE
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, "
                                       "READ ONLY")  # fmt: skip
            for chain in check_chains(iter_records(connection, args.tenant), anchors):
                tampered |= chain.status != "ok"
                print(chain.line(), file=out)
    except SQLAlchemyError as error:
        # The class only: a driver message may name the host and user of the URL.
        print(f"database error: {type(error).__name__}", file=err)
        return DATABASE
    finally:
        engine.dispose()
    return TAMPERED if tampered else OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
