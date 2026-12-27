"""Check every tenant's audit chain: ``python -m tlo_api.db.audit_check`` (SE-02, DO-05).

The operator's command of ADR-0056 (``make audit-check``). It connects with
``TLO_AUDIT_DATABASE_URL``: a login of the group role ``tlo_audit_reader``, which may read the
audit entries of every tenant and nothing else. Everything is read in one ``REPEATABLE READ``,
read-only transaction, so the check sees one consistent state while the API keeps writing.

For each tenant it prints one JSON line (identifiers and hashes only, no row data, no actor)::

    {"tenant": "...", "entries": 42, "head_id": 1234, "head_hash": "...",
     "status": "ok", "first_broken_id": null}

``status`` is ``ok``, ``broken`` (an entry was edited, removed or inserted: ``first_broken_id``
names the first one) or ``anchor_mismatch``. ``--write-anchors FILE`` keeps the heads of a run
for the next one (``--anchors``): each anchored head must still be in the chain with the same
hash. That finds a chain rewritten as a whole by someone able to disable the triggers, and
entries removed from its end, as long as the anchors are kept outside the database (threat
T27). Anchors are written only by a full run that found everything intact, to a new file, and
only result lines with status ``ok`` are accepted as anchors: a forged head never becomes the
reference.

The check fails closed: the login must be a member of ``tlo_audit_reader`` and nothing more
(not a superuser, the owner or the API role), the reader's policy must exist, and a run that
reads no entry at all fails unless ``--allow-empty`` is given (row-level security hides rows
silently).

Exit codes: 0 every chain intact; 1 tampering found (or nothing readable); 2 usage or
configuration error; 3 database error (unreachable, missing rights).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from tlo_api.db.audit import AuditRecord, expected_hash, iter_records

__all__ = ["Anchor", "LoginError", "TenantChain", "check_chains", "main", "read_anchors"]

_GENESIS: Final = "0" * 64
_CONNECT_TIMEOUT_S: Final = 10
_HASH: Final = re.compile(r"[0-9a-f]{64}")
#: Who the login is: it must read through the reader role only (ADR-0056).
_LOGIN: Final = text("""
    SELECT pg_has_role(current_user, 'tlo_audit_reader', 'MEMBER'),
           r.rolsuper OR r.rolbypassrls OR pg_has_role(current_user, 'tlo_app', 'MEMBER')
           OR EXISTS (SELECT 1 FROM pg_tables t WHERE t.schemaname = 'public'
                      AND t.tablename = 'audit_entries' AND t.tableowner = current_user),
           EXISTS (SELECT 1 FROM pg_policies p WHERE p.tablename = 'audit_entries'
                   AND p.policyname = 'audit_reader')
    FROM pg_roles r WHERE r.rolname = current_user
""")


class LoginError(Exception):
    """Raised when the login is not a plain member of the audit reader role."""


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


def check_chains(records: Iterable[AuditRecord], anchors: dict[str, Anchor] | None = None,
                 tenants: Iterable[str] = ()) -> Iterator[TenantChain]:  # fmt: skip
    """Check the chains of ``records`` (tenant by tenant, oldest first) against ``anchors``.

    A tenant with an anchor but no entry any more is an ``anchor_mismatch`` too (its whole
    trail is gone). Results come in the order of the records, then the anchored or requested
    (``tenants``) tenants that had no entry, sorted: a requested tenant is always reported.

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
    for tenant in sorted((set(anchors) | set(tenants)) - seen):
        yield _Chain(tenant, anchors.get(tenant)).result()


def read_anchors(lines: Iterable[str]) -> dict[str, Anchor]:
    """The heads of an earlier run's output; tenants without entries then have no anchor.

    Raises:
        ValueError: If a line is not a result line of this command, or its status is not
            ``ok`` (a head that failed a check is never a reference).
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
        if entry.get("status") != "ok":
            raise ValueError(f"anchor line {number} is not an intact chain")
        if head_id is None:
            continue
        if (not isinstance(head_id, int) or isinstance(head_id, bool)
                or not isinstance(head_hash, str)
                or not _HASH.fullmatch(head_hash)):  # fmt: skip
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
    parser.add_argument("--write-anchors", type=Path,
                        help="new file for this run's heads (only if all is intact)")  # fmt: skip
    parser.add_argument("--allow-empty", action="store_true",
                        help="succeed when no audit entry is readable (new database)")  # fmt: skip
    return parser.parse_args(argv)


def _check_login(connection: Connection) -> None:
    member, privileged, policy = connection.execute(_LOGIN).one()
    if not member or privileged:
        raise LoginError("log in as a member of tlo_audit_reader only (not the owner, a "
                         "superuser or the API role)")  # fmt: skip
    if not policy:
        raise LoginError("the audit_reader policy is missing: the reader would see nothing")


def _write_anchors(path: Path, lines: list[str]) -> None:
    """Write the heads to a new file (never over an earlier anchor file)."""
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write("".join(f"{line}\n" for line in lines))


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
        if args.write_anchors is not None:
            print("anchors are written by a run over every tenant only", file=err)
            return USAGE
        wanted = {str(t) for t in args.tenant}
        anchors = {t: a for t, a in anchors.items() if t in wanted}
    if args.write_anchors is not None and args.write_anchors.exists():
        print("the anchor file exists: keep earlier anchors, write a new file", file=err)
        return USAGE
    tampered, lines = False, []
    try:
        engine = create_engine(url, connect_args={"connect_timeout": _CONNECT_TIMEOUT_S})
    except (SQLAlchemyError, ValueError):
        print("the database URL is not usable", file=err)  # never echo it: it holds a password
        return USAGE
    try:
        snapshot = {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
        with engine.connect().execution_options(**snapshot) as connection:
            _check_login(connection)
            requested = [str(t) for t in args.tenant or ()]
            for chain in check_chains(iter_records(connection, args.tenant), anchors, requested):
                tampered |= chain.status != "ok"
                lines.append(chain.line())
                print(lines[-1], file=out)
    except LoginError as error:
        print(str(error), file=err)
        return USAGE
    except SQLAlchemyError as error:
        # The class only: a driver message may name the host and user of the URL.
        print(f"database error: {type(error).__name__}", file=err)
        if tampered:  # what was found already must not be hidden by the error
            print("tampering was found before the error", file=err)
            return TAMPERED
        return DATABASE
    finally:
        engine.dispose()
    if not lines and not args.allow_empty:
        print("no audit entry was readable: check the login and the policy, or pass "
              "--allow-empty for a new database", file=err)  # fmt: skip
        return TAMPERED
    if tampered:
        return TAMPERED
    if args.write_anchors is not None:
        try:
            _write_anchors(args.write_anchors, lines)
        except OSError as error:
            print(f"cannot write the anchors: {error}", file=err)
            return USAGE
    return OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
