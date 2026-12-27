"""The audit chain check command (P2.25; SE-02, DO-05; ADR-0056).

Acceptance criterion: changing an audit row breaks the chain check. Property tests change,
remove, insert or swap entries of a computed chain; the database tests run the command with
its own read-only role against a trail edited by an owner who disabled the triggers.
"""

from __future__ import annotations

import io
import json
import secrets
import uuid
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from tlo_api.db.audit import AuditRecord, expected_hash
from tlo_api.db.audit_check import Anchor, check_chains, main, read_anchors

FIELDS = ("actor", "action", "table_name", "row_id", "at", "old_data", "new_data")


def chain(tenant: str, size: int, first_id: int = 1) -> list[AuditRecord]:
    """A correct chain of ``size`` entries, as the trigger would have written it."""
    records, prev = [], "0" * 64
    for n in range(size):
        draft = AuditRecord(
            first_id + n,
            tenant,
            f"user:{n}",
            "INSERT",
            "plans",
            str(uuid.UUID(int=n)),
            f"2026-12-27T10:00:{n:02d}.000000Z",
            None,
            f'{{"n": {n}}}',
            prev,
            "",
        )
        record = replace(draft, hash=expected_hash(draft, prev))
        records.append(record)
        prev = record.hash
    return records


def statuses(
    records: list[AuditRecord], anchors: dict[str, Anchor] | None = None
) -> list[tuple[str, str, int | None]]:
    return [(c.tenant, c.status, c.first_broken_id) for c in check_chains(records, anchors)]


A, B = "a" * 8 + "-0000-4000-8000-" + "0" * 12, "b" * 8 + "-0000-4000-8000-" + "0" * 12


@pytest.mark.req("SE-02", "DO-05")
@given(size=st.integers(1, 12), data=st.data())
def test_changing_any_field_of_any_entry_breaks_the_chain(size: int, data: st.DataObject) -> None:
    records = chain(A, size) + chain(B, 3, first_id=100)
    assert statuses(records) == [(A, "ok", None), (B, "ok", None)]
    index = data.draw(st.integers(0, size - 1))
    field = data.draw(st.sampled_from(FIELDS))
    value = getattr(records[index], field)
    # A missing row image and an empty text hash alike; the database never stores ''.
    changed = data.draw(st.text(max_size=20).filter(lambda v: v != (value or "")))
    records[index] = replace(records[index], **{field: changed})
    assert statuses(records) == [(A, "broken", records[index].id), (B, "ok", None)]


@pytest.mark.req("SE-02", "DO-05")
@given(size=st.integers(2, 12), data=st.data())
def test_removing_inserting_or_swapping_entries_breaks_the_chain(
    size: int, data: st.DataObject
) -> None:
    records = chain(A, size)
    i = data.draw(st.integers(0, size - 2))
    removed = records[:i] + records[i + 1 :]
    assert statuses(removed) == [(A, "broken", records[i + 1].id)]
    swapped = [*records[:i], records[i + 1], records[i], *records[i + 2 :]]
    assert statuses(swapped) == [(A, "broken", records[i + 1].id)]
    forged = replace(records[i], id=10_000, actor="forged")
    assert statuses([*records[: i + 1], forged, *records[i + 1 :]]) == [(A, "broken", 10_000)]


@pytest.mark.req("SE-02", "DO-05")
@given(size=st.integers(2, 12), cut=st.integers(1, 11))
def test_only_an_anchor_shows_entries_removed_from_the_end(size: int, cut: int) -> None:
    records = chain(A, size)
    head = Anchor(records[-1].id, records[-1].hash)
    shorter = records[: max(1, size - cut)]
    assert statuses(shorter) == [(A, "ok", None)]  # a shorter chain is still a chain
    assert statuses(shorter, {A: head}) == [(A, "anchor_mismatch", None)]
    assert statuses(records, {A: head}) == [(A, "ok", None)]
    assert statuses([], {A: head}) == [(A, "anchor_mismatch", None)]  # the whole trail is gone


@pytest.mark.req("SE-02", "DO-05")
def test_a_rewritten_chain_does_not_match_its_anchor() -> None:
    records = chain(A, 5)
    head = Anchor(records[-1].id, records[-1].hash)
    # Someone who can disable the triggers recomputes every hash after a change.
    rewritten, prev = [], "0" * 64
    for record in records:
        draft = replace(record, actor="forged" if record.id == 2 else record.actor, prev_hash=prev)
        rewritten.append(replace(draft, hash=expected_hash(draft, prev)))
        prev = rewritten[-1].hash
    assert statuses(rewritten) == [(A, "ok", None)]
    assert statuses(rewritten, {A: head}) == [(A, "anchor_mismatch", None)]


HEAD = "ab" * 32


def test_anchors_are_read_from_an_earlier_output() -> None:
    lines = [
        json.dumps(
            {
                "tenant": A,
                "entries": 3,
                "head_id": 3,
                "head_hash": HEAD,
                "status": "ok",
                "first_broken_id": None,
            }
        ),
        "",
        json.dumps(
            {
                "tenant": B,
                "entries": 0,
                "head_id": None,
                "head_hash": None,
                "status": "ok",
                "first_broken_id": None,
            }
        ),
    ]
    assert read_anchors(lines) == {A: Anchor(3, HEAD)}
    for bad in (
        "not json",
        '{"tenant": "x"}',
        f'{{"tenant": "{A}", "status": "ok", "head_id": "3", "head_hash": "{HEAD}"}}',
        f'{{"tenant": "{A}", "status": "ok", "head_id": true, "head_hash": "{HEAD}"}}',
        f'{{"tenant": "{A}", "status": "ok", "head_id": 3, "head_hash": "h"}}',
        # a head that failed a check never becomes the reference (a forged chain)
        f'{{"tenant": "{A}", "status": "anchor_mismatch", "head_id": 3, "head_hash": "{HEAD}"}}',
        f'{{"tenant": "{A}", "status": "broken", "head_id": 3, "head_hash": "{HEAD}"}}',
    ):
        with pytest.raises(ValueError, match="line 1"):
            read_anchors([bad])


def test_the_command_needs_its_url_and_usable_anchors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.delenv("TLO_AUDIT_DATABASE_URL", raising=False)
    assert main([], out, err) == 2
    assert "TLO_AUDIT_DATABASE_URL" in err.getvalue()
    assert main(["--tenant", "not-a-uuid"], out, io.StringIO()) == 2
    monkeypatch.setenv("TLO_AUDIT_DATABASE_URL", "postgresql+psycopg://u:secret@127.0.0.1:1/x")
    bad = tmp_path / "anchors.jsonl"
    bad.write_text("nonsense", encoding="utf-8")
    assert main(["--anchors", str(bad)], out, err) == 2
    assert main(["--anchors", str(tmp_path / "missing")], out, err) == 2
    err = io.StringIO()
    assert main([], out, err) == 3  # nothing listens on port 1
    assert "secret" not in err.getvalue()
    assert "127.0.0.1" not in err.getvalue()
    monkeypatch.setenv("TLO_AUDIT_DATABASE_URL", "not a url")
    assert main([], out, io.StringIO()) == 2


# --- with the database -------------------------------------------------------------------------

READER = "tlo_audit_check_test"


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Engine, Engine, str]]:
    from db_support import app_engine, owner_url
    from tlo_api.db.migrate import downgrade, upgrade
    from tlo_api.db.session import make_engine

    url = owner_url()
    downgrade(url)
    upgrade(url)
    owner = make_engine(url)
    api = app_engine(owner, url)
    password = secrets.token_urlsafe(24)
    with owner.begin() as connection:
        connection.execute(
            text(f"""
            DO $$ BEGIN
              IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{READER}') THEN
                CREATE ROLE {READER} LOGIN NOSUPERUSER NOBYPASSRLS;
              END IF;
            END $$""")
        )
        connection.execute(text(f"ALTER ROLE {READER} PASSWORD '{password}'"))
        connection.execute(text(f"GRANT tlo_audit_reader TO {READER}"))
    reader = make_url(url).set(username=READER, password=password)
    yield owner, api, reader.render_as_string(hide_password=False)
    api.dispose()
    owner.dispose()


def tenant_with_changes(owner: Engine, api: Engine, changes: int = 3) -> uuid.UUID:
    from tlo_api.db.models import Tenant
    from tlo_api.db.repository import Repository
    from tlo_api.db.session import tenant_session

    tenant = uuid.uuid4()
    with Session(owner) as session, session.begin():
        session.add(Tenant(id=tenant, name="Audited"))
    for n in range(changes):
        with tenant_session(api, tenant, f"user:{n}") as session:
            Repository(session, tenant).add_customer(f"Customer {n}", None)
    return tenant


def run(
    url: str, monkeypatch: pytest.MonkeyPatch, *args: str
) -> tuple[int, list[dict[str, object]]]:
    monkeypatch.setenv("TLO_AUDIT_DATABASE_URL", url)
    out = io.StringIO()
    code = main(list(args), out, io.StringIO())
    return code, [json.loads(line) for line in out.getvalue().splitlines()]


def owner_edits(owner: Engine, statement: str, tenant: uuid.UUID) -> None:
    """The attacker of threat T27: an owner who disables the append-only trigger."""
    with Session(owner) as session, session.begin():
        session.execute(text("ALTER TABLE audit_entries DISABLE TRIGGER audit_immutable"))
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
        session.execute(text(statement), {"t": tenant})
        session.execute(text("ALTER TABLE audit_entries ENABLE TRIGGER audit_immutable"))


@pytest.mark.req("SE-02", "DO-05")
def test_changing_an_audit_row_breaks_the_chain_check(
    engines: tuple[Engine, Engine, str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    owner, api, url = engines
    tenant, other = tenant_with_changes(owner, api), tenant_with_changes(owner, api)
    code, lines = run(url, monkeypatch)
    assert code == 0
    found = {line["tenant"]: line for line in lines}
    assert found[str(tenant)]["entries"] == 3
    assert found[str(tenant)]["status"] == "ok"
    assert set(found[str(tenant)]) == {
        "tenant",
        "entries",
        "head_id",
        "head_hash",
        "status",
        "first_broken_id",
    }  # no row data, no actor
    anchors = tmp_path / "anchors.jsonl"
    assert run(url, monkeypatch, "--write-anchors", str(anchors))[0] == 0
    assert [json.loads(x) for x in anchors.read_text("utf-8").splitlines()] == lines
    # Earlier anchors are never overwritten, and a partial run writes none.
    assert run(url, monkeypatch, "--write-anchors", str(anchors))[0] == 2
    partial = tmp_path / "partial.jsonl"
    assert run(url, monkeypatch, "--tenant", str(tenant), "--write-anchors", str(partial))[0] == 2
    assert run(url, monkeypatch, "--anchors", str(anchors))[0] == 0
    # A tenant asked for without any entry is reported, never left out silently.
    nobody = str(uuid.uuid4())
    code, lines = run(url, monkeypatch, "--tenant", nobody)
    assert (code, lines) == (
        0,
        [
            {
                "tenant": nobody,
                "entries": 0,
                "head_id": None,
                "head_hash": None,
                "status": "ok",
                "first_broken_id": None,
            }
        ],
    )

    owner_edits(
        owner,
        "UPDATE audit_entries SET actor = 'forged' WHERE tenant_id = :t "
        "AND id = (SELECT min(id) FROM audit_entries WHERE tenant_id = :t)",
        tenant,
    )
    after = tmp_path / "after.jsonl"
    code, lines = run(url, monkeypatch, "--write-anchors", str(after))
    assert code == 1
    assert not after.exists()  # a run that found tampering never writes anchors
    code, lines = run(url, monkeypatch, "--tenant", str(tenant), "--tenant", str(other))
    assert code == 1
    found = {line["tenant"]: line for line in lines}
    assert found[str(tenant)]["status"] == "broken"
    assert found[str(tenant)]["first_broken_id"] is not None
    assert found[str(other)]["status"] == "ok"

    # Removing the last entry leaves a valid, shorter chain: only the anchor shows it.
    owner_edits(
        owner,
        "DELETE FROM audit_entries WHERE tenant_id = :t "
        "AND id = (SELECT max(id) FROM audit_entries WHERE tenant_id = :t)",
        other,
    )
    code, lines = run(url, monkeypatch, "--tenant", str(other))
    assert (code, lines[0]["status"]) == (0, "ok")
    code, lines = run(url, monkeypatch, "--tenant", str(other), "--anchors", str(anchors))
    assert (code, lines[0]["status"]) == (1, "anchor_mismatch")


@pytest.mark.req("SE-02")
def test_the_reader_role_reads_only_the_audit_trail(engines: tuple[Engine, Engine, str]) -> None:
    from tlo_api.db.session import make_engine

    owner, api, url = engines
    tenant_with_changes(owner, api, 1)
    reader = make_engine(url)
    try:
        with reader.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM audit_entries")).scalar_one() >= 1
        for statement in (
            "SELECT count(*) FROM customers",
            "SELECT count(*) FROM plans",
            "UPDATE audit_entries SET actor = 'x'",
            "INSERT INTO customers (id, tenant_id, name) "
            "VALUES (gen_random_uuid(), gen_random_uuid(), 'x')",
        ):
            with pytest.raises(ProgrammingError, match="permission denied"), reader.connect() as c:
                c.execute(text(statement))
    finally:
        reader.dispose()
    # The API role never reads other tenants' entries: the reader's policy is not for it.
    with api.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM audit_entries")).scalar_one() == 0


@pytest.mark.req("SE-02")
def test_the_check_fails_closed(
    engines: tuple[Engine, Engine, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from db_support import owner_url
    from tlo_api.db.session import PrivilegedConnectionError, make_engine, tenant_session

    owner, api, url = engines
    tenant = tenant_with_changes(owner, api, 1)
    # The owner (a superuser here) is refused: the check runs with the reader's rights only.
    monkeypatch.setenv("TLO_AUDIT_DATABASE_URL", owner_url())
    err = io.StringIO()
    assert main([], io.StringIO(), err) == 2
    assert "tlo_audit_reader" in err.getvalue()
    # Without its policy the reader would see nothing and report every chain intact.
    with owner.begin() as connection:
        connection.execute(text("DROP POLICY audit_reader ON audit_entries"))
    try:
        assert run(url, monkeypatch)[0] == 2
    finally:
        with owner.begin() as connection:
            connection.execute(
                text(
                    "CREATE POLICY audit_reader ON audit_entries FOR SELECT "
                    "TO tlo_audit_reader USING (true)"
                )
            )
    # The reader's login is never accepted for the API's tenant sessions.
    reader = make_engine(url)
    try:
        with pytest.raises(PrivilegedConnectionError), tenant_session(reader, tenant, "user"):
            pass
    finally:
        reader.dispose()
