"""Tests for tenant isolation, repositories and the audit trail (P1.26; SE-02, SE-05, DO-05).

Acceptance criteria: a query can never return rows of another tenant; every change to a plan
writes an audit entry. The tenant sessions run with the API's own login (not the owner, not a
superuser, see :mod:`db_support`); the owner provisions tenants and plays the attacker who can
disable triggers.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from db_support import app_engine, owner_url
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError, InvalidRequestError
from sqlalchemy.orm import Session
from tlo_api.db.audit import audit_records, chain_head, verify_chain
from tlo_api.db.migrate import downgrade, upgrade
from tlo_api.db.models import Tenant
from tlo_api.db.repository import NotFoundError, Repository
from tlo_api.db.session import PrivilegedConnectionError, make_engine, tenant_session
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.vehicle import Vehicle

URL = owner_url()

VEHICLE: dict[str, Any] = {
    "name": "Box", "kind": "container", "body_type": "container",
    "interior": {"length_cm": 589, "width_cm": 235, "height_cm": 236},
    "openings": [{"wall": "rear", "width_cm": 224, "height_cm": 226}],
    "weights": {"gross_vehicle_weight_kg": 23930, "tare_kg": 2230, "payload_kg": 21700},
}  # fmt: skip
SIZE = {"length_cm": 60, "width_cm": 40, "height_cm": 40}
BOX = {"reference": "B", "designation": "Box", "gross_mass_kg": 20,
       "shape": {"kind": "box", "size": SIZE}}  # fmt: skip
LIST = LoadList.model_validate({"name": "l", "lines": [{"id": "L0", "article": BOX}]})


def vehicle(name: str = "Box") -> Vehicle:
    return Vehicle.model_validate({**VEHICLE, "name": name})


def plan(name: str = "Plan") -> LoadPlan:
    return LoadPlan.model_validate({
        "name": name, "vehicle": VEHICLE, "load_list": LIST,
        "placements": [{"unit_id": "L0/1", "loading_rank": 1, "rotation": "+L+W+H",
                        "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0}}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Engine, Engine]]:
    """(owner, api) engines on a freshly migrated schema."""
    downgrade(URL)
    upgrade(URL)
    owner = make_engine(URL)
    api = app_engine(owner, URL)
    yield owner, api
    api.dispose()
    owner.dispose()
    downgrade(URL)
    upgrade(URL)


@pytest.fixture
def owner(engines: tuple[Engine, Engine]) -> Engine:
    return engines[0]


@pytest.fixture
def api(engines: tuple[Engine, Engine]) -> Engine:
    return engines[1]


def new_tenant(owner: Engine, name: str = "T") -> uuid.UUID:
    """Provision a tenant as the owner (the API role cannot create tenants)."""
    tenant_id = uuid.uuid4()
    with Session(owner) as session, session.begin():
        session.add(Tenant(id=tenant_id, name=name))
    return tenant_id


def names(session: Session) -> list[str]:
    return list(session.execute(text("SELECT name FROM vehicles ORDER BY name")).scalars())


# --- tenant isolation (SE-05) ------------------------------------------------------------------


@pytest.mark.req("SE-05")
def test_a_tenant_sees_only_its_own_rows_even_with_raw_sql(owner: Engine, api: Engine) -> None:
    a, b = new_tenant(owner, "A"), new_tenant(owner, "B")
    with tenant_session(api, a, "user-a") as session:
        Repository(session, a).add_vehicle(vehicle("A box"))
    with tenant_session(api, b, "user-b") as session:
        b_id = Repository(session, b).add_vehicle(vehicle("B box"))
    with tenant_session(api, a, "user-a") as session:
        assert [v.name for _, v in Repository(session, a).vehicles()] == ["A box"]
        assert names(session) == ["A box"]  # no tenant filter in the query: RLS does it
        assert list(session.execute(text("SELECT id FROM tenants")).scalars()) == [a]
        with pytest.raises(NotFoundError):
            Repository(session, a).vehicle(b_id)


@pytest.mark.req("SE-05")
def test_a_tenant_cannot_write_into_another_tenant(owner: Engine, api: Engine) -> None:
    a, b = new_tenant(owner, "A"), new_tenant(owner, "B")
    with tenant_session(api, b, "user-b") as session:
        b_id = Repository(session, b).add_vehicle(vehicle("B box"))
    with pytest.raises(DBAPIError, match="row-level security"), \
            tenant_session(api, a, "user-a") as session:  # fmt: skip
        Repository(session, b).add_vehicle(vehicle("forged"))  # B's tenant id, A's session
    with tenant_session(api, a, "user-a") as session:
        for statement in ("UPDATE vehicles SET name = 'x' WHERE id = :id",
                          "DELETE FROM vehicles WHERE id = :id"):  # fmt: skip
            result = session.execute(text(statement), {"id": b_id})
            assert result.rowcount == 0  # type: ignore[attr-defined]


@pytest.mark.req("SE-05")
def test_a_reference_can_never_point_into_another_tenant(owner: Engine, api: Engine) -> None:
    a, b = new_tenant(owner, "A"), new_tenant(owner, "B")
    with tenant_session(api, b, "user-b") as session:
        b_vehicle = Repository(session, b).add_vehicle(vehicle("B box"))
    with pytest.raises(IntegrityError, match="fk_plans_vehicle_id_vehicles"), \
            tenant_session(api, a, "user-a") as session:  # fmt: skip
        Repository(session, a).add_plan(plan(), vehicle_id=b_vehicle)


@pytest.mark.req("SE-05")
def test_no_trick_inside_a_session_widens_its_reach(owner: Engine, api: Engine) -> None:
    a, b = new_tenant(owner, "A"), new_tenant(owner, "B")
    for tenant, label in ((a, "A"), (b, "B")):
        with tenant_session(api, tenant, "user") as session:
            Repository(session, tenant).add_vehicle(vehicle(f"{label} box"))
    with tenant_session(api, a, "user-a") as session:
        session.execute(text("RESET ROLE"))  # the login itself has no wider rights
        assert names(session) == ["A box"]
        # Residual risk T11: code in a session switching the setting reaches no data through
        # a repository, which filters by its own tenant too.
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(b)})
        assert Repository(session, a).vehicles() == []
    with tenant_session(api, a, "user-a") as session:
        session.commit()
        with pytest.raises(InvalidRequestError):  # no unscoped transaction after a commit
            names(session)


@pytest.mark.req("SE-05")
def test_without_a_tenant_nothing_is_visible(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        Repository(session, a).add_vehicle(vehicle())
    with Session(api) as session, session.begin():
        assert session.execute(text("SELECT count(*) FROM vehicles")).scalar_one() == 0
        assert session.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0


@pytest.mark.req("SE-05")
def test_a_privileged_login_is_refused(owner: Engine) -> None:
    a = new_tenant(owner)
    with pytest.raises(PrivilegedConnectionError), tenant_session(owner, a, "user"):
        pass
    with pytest.raises(ValueError, match="actor"), tenant_session(owner, a, "John Smith"):
        pass


SLOW_OK = [HealthCheck.function_scoped_fixture, HealthCheck.too_slow]


@pytest.mark.req("SE-05")
@settings(max_examples=10, deadline=None, suppress_health_check=SLOW_OK)
@given(counts=st.lists(st.integers(0, 3), min_size=2, max_size=4))
def test_every_tenant_reads_exactly_its_own_rows(owner: Engine, api: Engine,
                                                 counts: list[int]) -> None:  # fmt: skip
    tenants = [new_tenant(owner, f"P{i}") for i in range(len(counts))]
    for tenant, count in zip(tenants, counts, strict=True):
        with tenant_session(api, tenant, "user") as session:
            repo = Repository(session, tenant)
            for i in range(count):
                repo.add_vehicle(vehicle(f"{tenant}-{i}"))
            repo.add_plan(plan(f"plan-{tenant}"))
    for tenant, count in zip(tenants, counts, strict=True):
        with tenant_session(api, tenant, "user") as session:
            assert sorted(names(session)) == sorted(f"{tenant}-{i}" for i in range(count))
            plans = list(session.execute(text("SELECT name FROM plans")).scalars())
            assert plans == [f"plan-{tenant}"]
            owners = set(session.execute(text("SELECT tenant_id FROM placements")).scalars())
            assert owners == {tenant}
            audit = set(session.execute(text("SELECT tenant_id FROM audit_entries")).scalars())
            assert audit == {tenant}


# --- repository ------------------------------------------------------------------------------


@pytest.mark.req("FL-01")
def test_archived_vehicles_are_hidden_but_kept(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        repo = Repository(session, a)
        kept = repo.add_vehicle(vehicle("Kept"))
        old = repo.add_vehicle(vehicle("Old"))
        repo.archive_vehicle(old)
        assert [i for i, _ in repo.vehicles()] == [kept]
        assert {i for i, _ in repo.vehicles(include_archived=True)} == {kept, old}
        assert repo.vehicle(old).archived is True


def test_records_round_trip_as_domain_models(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        repo = Repository(session, a)
        list_id = repo.add_load_list(LIST)
        article_id = repo.add_article(LIST.lines[0].article)
        plan_id = repo.add_plan(plan(), load_list_id=list_id)
        assert repo.load_list_record(list_id).load_list == LIST
        assert repo.article(article_id) == LIST.lines[0].article
        stored, status = repo.plan(plan_id)
        assert (stored.to_json(), status) == (plan().to_json(), "draft")
        assert [p.unit_id for p in repo.placements(plan_id)] == ["L0/1"]
        with pytest.raises(ValueError, match="status"):
            repo.set_plan_status(plan_id, "approved")
        with pytest.raises(NotFoundError):
            repo.set_plan_status(uuid.uuid4(), "validated")
        with pytest.raises(NotFoundError):
            repo.delete_plan(uuid.uuid4())
    with pytest.raises(IntegrityError, match="ck_plans_status"), \
            tenant_session(api, a, "user") as session:  # fmt: skip
        session.execute(text("UPDATE plans SET status = 'approved' WHERE id = :id"),
                        {"id": plan_id})  # fmt: skip


def test_updated_at_follows_every_change(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        vehicle_id = Repository(session, a).add_vehicle(vehicle())
    with tenant_session(api, a, "user") as session:
        before = session.execute(text("SELECT updated_at FROM vehicles")).scalar_one()
    with tenant_session(api, a, "user") as session:
        session.execute(text("UPDATE vehicles SET name = 'Renamed' WHERE id = :id"),
                        {"id": vehicle_id})  # fmt: skip
    with tenant_session(api, a, "user") as session:
        after = session.execute(text("SELECT updated_at FROM vehicles")).scalar_one()
    assert after > before


# --- audit trail (DO-05, SE-02) ----------------------------------------------------------------


@pytest.mark.req("DO-05", "SE-02")
def test_every_change_to_a_plan_writes_an_audit_entry(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "planner-1") as session:
        plan_id = Repository(session, a).add_plan(plan())
    with tenant_session(api, a, "qhse-2") as session:
        Repository(session, a).set_plan_status(plan_id, "validated")
    with tenant_session(api, a, "planner-1") as session:
        Repository(session, a).delete_plan(plan_id)
    with tenant_session(api, a, "auditor") as session:
        records = audit_records(session)
        plans = [r for r in records if r.table_name == "plans"]
        assert [(r.action, r.actor) for r in plans] == [
            ("INSERT", "planner-1"), ("UPDATE", "qhse-2"), ("DELETE", "planner-1")]  # fmt: skip
        assert {r.row_id for r in plans} == {str(plan_id)}
        placements = [r.action for r in records if r.table_name == "placements"]
        assert placements == ["INSERT", "DELETE"]  # the cascade is audited too
        assert verify_chain(records) is None
        assert chain_head(records) == (records[-1].id, records[-1].hash)
        assert chain_head([]) is None


@pytest.mark.req("SE-02")
def test_the_api_cannot_write_or_change_audit_entries(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        Repository(session, a).add_plan(plan())
    forged = ("INSERT INTO audit_entries (tenant_id, actor, action, table_name, row_id, "
              "prev_hash, hash) VALUES (:t, 'x', 'INSERT', 'plans', :t, '0', '0')")  # fmt: skip
    for statement in (forged, "UPDATE audit_entries SET actor = 'x'", "DELETE FROM audit_entries"):
        with pytest.raises(DBAPIError, match="permission denied"), \
                tenant_session(api, a, "user") as session:  # fmt: skip
            session.execute(text(statement), {"t": a})


@pytest.mark.req("SE-02")
def test_audited_changes_need_read_committed(owner: Engine, api: Engine) -> None:
    a = new_tenant(owner)
    serial = api.execution_options(isolation_level="SERIALIZABLE")
    with Session(serial) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(a)})
        repo = Repository(session, a)
        with pytest.raises(DBAPIError, match="READ COMMITTED"):
            repo.add_vehicle(vehicle())


@pytest.mark.req("SE-02")
def test_the_audit_trail_resists_the_owner_and_shows_tampering(owner: Engine,
                                                               api: Engine) -> None:  # fmt: skip
    a = new_tenant(owner)
    with tenant_session(api, a, "user") as session:
        Repository(session, a).add_plan(plan())
    with owner.connect() as connection:  # the test database owner is a superuser
        assert connection.execute(text("SELECT rolsuper FROM pg_roles "
                                       "WHERE rolname = current_user")).scalar_one()  # fmt: skip
    for statement in ("UPDATE audit_entries SET actor = 'x'", "DELETE FROM audit_entries",
                      "TRUNCATE audit_entries"):  # fmt: skip
        with pytest.raises(DBAPIError, match="append-only"), Session(owner) as session, \
                session.begin():  # fmt: skip
            session.execute(text(statement))
    # Someone able to disable the trigger can still edit an entry: the chain shows it.
    with Session(owner) as session, session.begin():
        session.execute(text("ALTER TABLE audit_entries DISABLE TRIGGER audit_immutable"))
        session.execute(text("UPDATE audit_entries SET actor = 'forged' WHERE tenant_id = :t"),
                        {"t": a})  # fmt: skip
        session.execute(text("ALTER TABLE audit_entries ENABLE TRIGGER audit_immutable"))
    with tenant_session(api, a, "auditor") as session:
        records = audit_records(session)
        assert verify_chain(records) == records[0].id
