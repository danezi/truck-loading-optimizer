"""Rights per site and per customer (P2.25; SE-02; ADR-0056).

Acceptance criterion: a user sees only the sites and customers of their scope. Three layers:

- the rule itself (:meth:`Principal.has`, :func:`visibility`) against a restatement of the
  ADR, for random grants and records (property tests, no database);
- the SQL filters of the repository against :meth:`Principal.has`, for random grants over one
  tenant's stored records (a differential property test with PostgreSQL);
- every load list, plan and customer route walked as a person limited to one customer.
"""

from __future__ import annotations

import copy
import json
import secrets
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from tlo_api.auth.principal import (
    ANY_CUSTOMER,
    Grant,
    Principal,
    PrincipalKind,
    Role,
    Visibility,
    visibility,
)
from tlo_api.auth.sso_accounts import grants_from_json, grants_to_json

ROOT = Path(__file__).resolve().parents[3]
SITES = (uuid.UUID(int=1), uuid.UUID(int=2))
CUSTOMERS = (uuid.UUID(int=11), uuid.UUID(int=12))
ROLES = (Role.PLANNER, Role.LOADER, Role.ADMIN)
READ = frozenset({Role.PLANNER, Role.ADMIN})

grant_st = st.builds(
    Grant,
    st.sampled_from(ROLES),
    st.sampled_from((None, *SITES)),
    st.sampled_from((None, *CUSTOMERS)),
)
grants_st = st.frozensets(grant_st, max_size=5)
record_st = st.tuples(st.sampled_from((None, *SITES)), st.sampled_from((None, *CUSTOMERS)))


def person(grants: frozenset[Grant]) -> Principal:
    return Principal(uuid.uuid4(), uuid.uuid4(), grants, PrincipalKind.USER)


def adr_0056(
    grants: frozenset[Grant],
    roles: frozenset[Role],
    site: uuid.UUID | None,
    customer: uuid.UUID | None,
) -> bool:
    """The rule as the ADR states it, written apart from the implementation."""
    for g in grants:
        site_ok = g.site_id is None or site is None or g.site_id == site
        customer_ok = g.customer_id is None or g.customer_id == customer
        if g.role in roles and site_ok and customer_ok:
            return True
    return False


def listed(visible: Visibility, site: uuid.UUID | None, customer: uuid.UUID | None) -> bool:
    """Whether a list filtered by ``visible`` shows a record (the pairs of the ADR)."""
    if visible is None:
        return True
    return any(
        (s is None or site is None or s == site) and (c is None or c == customer)
        for s, c in visible
    )


# --- the rule ----------------------------------------------------------------------------------


@pytest.mark.req("SE-02")
@given(grants=grants_st, record=record_st)
def test_one_grant_must_cover_both_the_site_and_the_customer(
    grants: frozenset[Grant], record: tuple[uuid.UUID | None, uuid.UUID | None]
) -> None:
    site, customer = record
    assert person(grants).has(READ, site, customer) is adr_0056(grants, READ, site, customer)


@pytest.mark.req("SE-02")
@given(grants=grants_st, record=record_st)
def test_a_person_limited_to_customers_sees_nothing_else(
    grants: frozenset[Grant], record: tuple[uuid.UUID | None, uuid.UUID | None]
) -> None:
    site, customer = record
    limited = frozenset(g for g in grants if g.customer_id is not None)
    mine = {g.customer_id for g in limited}
    p = person(limited)
    if customer is None or customer not in mine:
        assert not p.has(frozenset(Role), site, customer)
        assert not listed(visibility(p, frozenset(Role)), site, customer)
    assert not p.has(frozenset(Role), tenant_wide=True)
    assert not p.has(frozenset(Role), site)  # the default asks for every customer


@pytest.mark.req("SE-02")
@given(grants=grants_st, record=record_st)
def test_a_list_shows_exactly_the_records_one_may_read(
    grants: frozenset[Grant], record: tuple[uuid.UUID | None, uuid.UUID | None]
) -> None:
    site, customer = record
    p = person(grants)
    visible = visibility(p, READ)
    assert listed(visible, site, customer) is p.has(READ, site, customer)
    unrestricted = any(g.role in READ and g.unrestricted for g in grants)
    assert (visible is None) is unrestricted
    assert p.has(READ, tenant_wide=True) is unrestricted


@pytest.mark.req("SE-02")
@given(grants=grants_st, site=st.sampled_from((None, *SITES)))
def test_any_customer_asks_only_for_the_site(
    grants: frozenset[Grant], site: uuid.UUID | None
) -> None:
    expected = any(g.role in READ and (site is None or g.site_id in (None, site)) for g in grants)
    assert person(grants).has(READ, site, ANY_CUSTOMER) is expected


@pytest.mark.req("SE-02")
@given(grants=grants_st)
def test_stored_sso_grants_keep_their_customer(grants: frozenset[Grant]) -> None:
    assert grants_from_json(grants_to_json(grants)) == grants
    old = [[g.role.value, None if g.site_id is None else str(g.site_id)] for g in grants]
    assert grants_from_json(old) == {Grant(g.role, g.site_id) for g in grants}


# --- the database --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Engine, Engine]]:
    from db_support import app_engine, owner_url
    from tlo_api.db.migrate import downgrade, upgrade
    from tlo_api.db.session import make_engine

    url = owner_url()
    downgrade(url)
    upgrade(url)
    owner = make_engine(url)
    api = app_engine(owner, url)
    yield owner, api
    api.dispose()
    owner.dispose()


def add_sites(owner: Engine, tenant: uuid.UUID, *names: str) -> list[uuid.UUID]:
    """Sites have no route yet: the owner provisions them, as an operator would."""
    from tlo_api.db.models import SiteRow

    ids = [uuid.uuid4() for _ in names]
    with Session(owner) as session, session.begin():
        session.execute(
            text(
                "SELECT set_config('app.tenant_id', :t, true), "
                "set_config('app.actor', 'test', true)"
            ),
            {"t": str(tenant)},
        )
        for site_id, name in zip(ids, names, strict=True):
            session.add(SiteRow(id=site_id, tenant_id=tenant, name=name))
    return ids


class Stored:
    """One tenant's records over two sites and two customers, written by the repository."""

    def __init__(self, engines: tuple[Engine, Engine]) -> None:
        from tlo_api.db.repository import Repository
        from tlo_api.db.session import tenant_session
        from tlo_domain.load_list import LoadList
        from tlo_domain.plan import LoadPlan
        from tlo_domain.vehicle import Vehicle

        owner, api = engines
        self.api = api
        self.tenant = uuid.uuid4()
        from tlo_api.db.models import Tenant

        with Session(owner) as session, session.begin():
            session.add(Tenant(id=self.tenant, name="Scoped"))
        self.sites = add_sites(owner, self.tenant, "North", "South")
        scenario = json.loads(
            (ROOT / "tests" / "scenarios" / "truck-7t5-mixed.json").read_text("utf-8")
        )
        vehicle = Vehicle.model_validate(scenario["vehicle"])
        load_list = LoadList.model_validate(
            {
                "name": "l",
                "lines": [
                    {
                        "id": "L0",
                        "article": {
                            "reference": "B",
                            "designation": "Box",
                            "gross_mass_kg": 20,
                            "shape": {
                                "kind": "box",
                                "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40},
                            },
                        },
                    }
                ],
            }
        )
        plan = LoadPlan.model_validate(
            {
                "name": "p",
                "vehicle": scenario["vehicle"],
                "load_list": load_list.model_dump(),
                "placements": [
                    {
                        "unit_id": "L0/1",
                        "loading_rank": 1,
                        "rotation": "+L+W+H",
                        "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
                    }
                ],
                "provenance": {"engine_version": "0.1.0", "seed": 1},
            }
        )
        with tenant_session(api, self.tenant, "test") as session:
            repo = Repository(session, self.tenant)
            self.customers = [repo.add_customer("Alpha", "A"), repo.add_customer("Beta", None)]
            vehicles = {s: repo.add_vehicle(vehicle, site_id=s) for s in (None, *self.sites)}
            # (site, customer) of every stored record
            self.lists = {
                repo.add_load_list(load_list, customer_id=c): (None, c)
                for c in (None, *self.customers)
            }
            self.plans = {
                repo.add_plan(plan, vehicle_id=v, customer_id=c): (s, c)
                for s, v in vehicles.items()
                for c in (None, *self.customers)
            }
        self.plans[self._plan_without_vehicle(plan)] = (None, None)

    def _plan_without_vehicle(self, plan: Any) -> uuid.UUID:
        from tlo_api.db.repository import Repository
        from tlo_api.db.session import tenant_session

        with tenant_session(self.api, self.tenant, "test") as session:
            return Repository(session, self.tenant).add_plan(plan, customer_id=None)

    def grants(self) -> st.SearchStrategy[frozenset[Grant]]:
        return st.frozensets(
            st.builds(
                Grant,
                st.sampled_from(ROLES),
                st.sampled_from((None, *self.sites)),
                st.sampled_from((None, *self.customers)),
            ),
            max_size=4,
        )


@pytest.fixture(scope="module")
def stored(engines: tuple[Engine, Engine]) -> Stored:
    return Stored(engines)


@pytest.mark.req("SE-02")
def test_the_sql_filters_agree_with_the_rule(stored: Stored) -> None:
    from tlo_api.db.repository import Repository
    from tlo_api.db.session import tenant_session

    @settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(grants=stored.grants())
    def check(grants: frozenset[Grant]) -> None:
        p = Principal(uuid.uuid4(), stored.tenant, grants, PrincipalKind.USER)
        visible = visibility(p, READ)
        with tenant_session(stored.api, stored.tenant, "test") as session:
            repo = Repository(session, stored.tenant)
            plans = {s.id for s in repo.plan_summaries(visible=visible, limit=500)}
            lists = {s.id for s in repo.load_list_summaries(visible=visible, limit=500)}
            customers = {c.id for c in repo.customers(visible=visible, limit=500)}
        assert plans == {i for i, (s, c) in stored.plans.items() if p.has(READ, s, c)}
        assert lists == {i for i, (_, c) in stored.lists.items() if p.has(READ, None, c)}
        assert customers == {c for c in stored.customers if p.has(READ, None, c)}

    check()


# --- the routes ----------------------------------------------------------------------------------


class Company:
    """A tenant with two customers, their lists and plans, and a person limited to Alpha."""

    def __init__(self, engines: tuple[Engine, Engine]) -> None:
        from tlo_api.auth.admin import create_tenant
        from tlo_api.main import create_app
        from tlo_api.settings import Environment, Settings

        owner, api = engines
        self.owner = owner
        self.password = secrets.token_urlsafe(18)
        self.id = create_tenant(owner, "Scoped", "admin", self.password)
        config = Settings(env=Environment.TEST, login_rate_per_min=1000)
        self.client = TestClient(create_app(config, engine=api), raise_server_exceptions=False)
        self.admin = self.sign_in("admin")
        self.alpha = self.customer("Alpha", "A-1")
        self.beta = self.customer("Beta", None)
        scenario = json.loads(
            (ROOT / "tests" / "scenarios" / "truck-7t5-mixed.json").read_text("utf-8")
        )
        self.vehicle_body = copy.deepcopy(scenario["vehicle"])
        response = self.client.post(
            "/v1/vehicles", headers=self.admin, json={"vehicle": self.vehicle_body}
        )
        assert response.status_code == 201, response.text
        self.vehicle = response.json()["id"]
        self.lists = {c: self.load_list(self.admin, c) for c in (None, self.alpha, self.beta)}
        self.plans = {c: self.compute(self.admin, self.lists[c]) for c in self.lists}

    def sign_in(self, login: str) -> dict[str, str]:
        token = self.client.post(
            "/v1/auth/login",
            json={"tenant": str(self.id), "login": login, "password": self.password},
        ).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    def user(self, login: str, *grants: dict[str, Any]) -> dict[str, str]:
        response = self.client.post(
            "/v1/users",
            headers=self.admin,
            json={"login": login, "password": self.password, "roles": list(grants)},
        )
        assert response.status_code == 201, response.text
        return self.sign_in(login)

    def customer(self, name: str, reference: str | None) -> str:
        response = self.client.post(
            "/v1/customers", headers=self.admin, json={"name": name, "reference": reference}
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def load_list(self, headers: dict[str, str], customer: str | None) -> str:
        params = {} if customer is None else {"customer_id": customer}
        response = self.client.post(
            "/v1/load-lists",
            headers=headers,
            params=params,
            json={
                "name": f"For {customer}",
                "lines": [
                    {
                        "id": "L1",
                        "quantity": 2,
                        "article": {
                            "reference": "B",
                            "designation": "Box",
                            "gross_mass_kg": 20,
                            "shape": {
                                "kind": "box",
                                "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40},
                            },
                        },
                    }
                ],
            },
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def compute(self, headers: dict[str, str], list_id: str) -> str:
        response = self.client.post(
            "/v1/plans",
            headers=headers,
            json={"name": "Monday", "vehicle_id": self.vehicle, "load_list_id": list_id},
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])


@pytest.fixture(scope="module")
def company(engines: tuple[Engine, Engine]) -> Company:
    return Company(engines)


BOX = {
    "reference": "B",
    "designation": "Box",
    "gross_mass_kg": 2,
    "shape": {"kind": "box", "size": {"length_cm": 10, "width_cm": 10, "height_cm": 10}},
}
LINE = {"id": "X", "quantity": 1, "article": BOX}
LIST = {"name": "x", "lines": [{"id": "L1", "article": BOX}]}
#: Routes about no stored list or plan: they store nothing and read only the caller's own data.
NO_RECORD = {
    ("GET", "/v1/plans"),
    ("POST", "/v1/plans"),
    ("GET", "/v1/load-lists"),
    ("POST", "/v1/load-lists"),
    ("POST", "/v1/load-lists/complete"),
    ("POST", "/v1/load-lists/import"),
    ("POST", "/v1/load-lists/check"),
    ("GET", "/v1/plan-jobs/{job_id}"),
    ("POST", "/v1/rental"),
    ("POST", "/v1/splits"),
    ("POST", "/v1/variants"),
}


def record_routes(company: Company) -> dict[tuple[str, str], tuple[str, dict[str, Any] | None]]:
    """Every route on one stored list or plan: path template -> (kind, body)."""
    item = {"item": {"line": LINE}}
    return {
        ("GET", "/v1/load-lists/{list_id}"): ("list", None),
        ("PUT", "/v1/load-lists/{list_id}"): ("list", LIST),
        ("PUT", "/v1/load-lists/{list_id}/customer"): ("list", {"customer_id": company.alpha}),
        ("GET", "/v1/load-lists/{list_id}/export.csv"): ("list", None),
        ("GET", "/v1/plans/{plan_id}"): ("plan", None),
        ("GET", "/v1/plans/{plan_id}/free-spaces"): ("plan", None),
        ("GET", "/v1/plans/{plan_id}/document.pdf"): ("plan", None),
        ("POST", "/v1/plans/{plan_id}/recompute"): ("plan", {"mode": "incremental"}),
        ("POST", "/v1/plans/{plan_id}/items"): ("plan", item | {"rank": 1}),
        ("POST", "/v1/plans/{plan_id}/suggestions"): ("plan", item),
        ("POST", "/v1/plans/{plan_id}/what-fits"): ("plan", {"items": [{"line": LINE}]}),
        ("POST", "/v1/plans/{plan_id}/minimal-changes"): ("plan", item | {"vehicle_ids": []}),
    }


def call(
    company: Company, headers: dict[str, str], method: str, path: str, body: dict[str, Any] | None
) -> int:
    return company.client.request(method, path, headers=headers, json=body).status_code


@pytest.mark.req("SE-02")
def test_the_walk_covers_every_list_and_plan_route(company: Company) -> None:
    paths = company.client.app.openapi()["paths"]  # type: ignore[attr-defined]
    app_routes = {
        (method.upper(), path)
        for path, operations in paths.items()
        if path.startswith(
            (
                "/v1/plans",
                "/v1/plan-jobs",
                "/v1/load-lists",
                "/v1/rental",
                "/v1/splits",
                "/v1/variants",
            )
        )
        for method in operations
    }
    assert app_routes == set(record_routes(company)) | NO_RECORD


@pytest.mark.req("SE-02")
def test_a_planner_of_one_customer_sees_and_changes_only_that_customer(company: Company) -> None:
    c, alpha, beta = company.client, company.alpha, company.beta
    planner = company.user("alpha-planner", {"role": "planner", "customer_id": alpha})
    me = c.get("/v1/auth/me", headers=planner).json()
    assert me["roles"] == [{"role": "planner", "site_id": None, "customer_id": alpha}]

    assert [x["id"] for x in c.get("/v1/load-lists", headers=planner).json()] == [
        company.lists[alpha]
    ]
    shown = c.get("/v1/plans", headers=planner).json()
    assert [(x["id"], x["customer_id"]) for x in shown] == [(company.plans[alpha], alpha)]
    assert [x["id"] for x in c.get("/v1/customers", headers=planner).json()] == [alpha]
    assert c.get(f"/v1/customers/{beta}", headers=planner).status_code == 404
    assert c.get(f"/v1/customers/{alpha}", headers=planner).json()["reference"] == "A-1"

    for hidden in (None, beta):  # another customer's records and those without a customer
        ids = {"list": company.lists[hidden], "plan": company.plans[hidden]}
        for (method, template), (_, body) in record_routes(company).items():
            path = template.replace("{list_id}", ids["list"]).replace("{plan_id}", ids["plan"])
            assert call(company, planner, method, path, body) == 404, (hidden, method, template)
        computed = c.post(
            "/v1/plans",
            headers=planner,
            json={"name": "x", "vehicle_id": company.vehicle, "load_list_id": ids["list"]},
        )
        assert computed.status_code == 404
        rental = c.post(
            "/v1/rental",
            headers=planner,
            json={"vehicle_ids": [company.vehicle], "load_list_id": ids["list"]},
        )
        assert rental.status_code == 404, rental.text
        split = c.post(
            "/v1/splits",
            headers=planner,
            json={
                "name": "x",
                "vehicles": [{"vehicle_id": company.vehicle}],
                "load_list_id": ids["list"],
            },
        )
        assert split.status_code == 404, split.text
        variants = c.post(
            "/v1/variants",
            headers=planner,
            json={"name": "x", "vehicle_id": company.vehicle, "load_list_id": ids["list"]},
        )
        assert variants.status_code == 404, variants.text

    # Creating: only for Alpha, never for another customer or none.
    mine = company.load_list(planner, alpha)
    for other in (None, beta):
        params = {} if other is None else {"customer_id": other}
        response = c.post("/v1/load-lists", headers=planner, params=params, json=LIST)
        assert response.status_code == 403
        moved = c.put(
            f"/v1/load-lists/{mine}/customer", headers=planner, json={"customer_id": other}
        )
        assert moved.status_code == 403
    assert c.get(f"/v1/load-lists/{mine}", headers=planner).json()["customer_id"] == alpha
    plan_id = company.compute(planner, mine)
    stored = {x["id"]: x["customer_id"] for x in c.get("/v1/plans", headers=planner).json()}
    assert stored[plan_id] == alpha
    assert c.post("/v1/customers", headers=planner, json={"name": "Mine"}).status_code == 403


@pytest.mark.req("SE-02")
def test_reading_is_not_changing_and_roles_do_not_mix_across_grants(company: Company) -> None:
    c, alpha, beta = company.client, company.alpha, company.beta
    # QHSE for Alpha reads Alpha's plans but changes nothing; planner rights for Beta do not
    # extend to Alpha, nor do a loader's rights for Beta let a planner of Alpha plan for Beta.
    person = company.user(
        "mixed", {"role": "qhse", "customer_id": alpha}, {"role": "planner", "customer_id": beta}
    )
    loader = company.user(
        "mixed-loader",
        {"role": "planner", "customer_id": alpha},
        {"role": "loader", "customer_id": beta},
    )
    ids = {"list": company.lists[alpha], "plan": company.plans[alpha]}
    assert c.get(f"/v1/plans/{ids['plan']}", headers=person).status_code == 200
    assert c.get(f"/v1/load-lists/{ids['list']}", headers=person).status_code == 200
    for (method, template), (_, body) in record_routes(company).items():
        if method == "GET":
            continue
        path = template.replace("{list_id}", ids["list"]).replace("{plan_id}", ids["plan"])
        payload = {"customer_id": beta} if template.endswith("/customer") else body
        assert call(company, person, method, path, payload) == 403, (method, template)
    beta_list = company.lists[beta]
    for path, body in (
        ("/v1/plans", {"name": "x", "vehicle_id": company.vehicle, "load_list_id": beta_list}),
        ("/v1/rental", {"vehicle_ids": [company.vehicle], "load_list_id": beta_list}),
        (
            "/v1/splits",
            {"name": "x", "vehicles": [{"vehicle_id": company.vehicle}], "load_list_id": beta_list},
        ),
        ("/v1/variants", {"name": "x", "vehicle_id": company.vehicle, "load_list_id": beta_list}),
    ):
        assert c.post(path, headers=loader, json=body).status_code == 404, path


@pytest.mark.req("SE-02")
def test_a_list_given_to_another_customer_leaves_its_plans_where_they_were(
    company: Company,
) -> None:
    c, alpha, beta = company.client, company.alpha, company.beta
    list_id = company.load_list(company.admin, alpha)
    plan_id = company.compute(company.admin, list_id)
    assert (
        c.put(
            f"/v1/load-lists/{list_id}/customer", headers=company.admin, json={"customer_id": beta}
        ).status_code
        == 204
    )
    beta_reader = company.user("beta-qhse", {"role": "qhse", "customer_id": beta})
    assert c.get(f"/v1/load-lists/{list_id}", headers=beta_reader).status_code == 200
    assert c.get(f"/v1/plans/{plan_id}", headers=beta_reader).status_code == 404
    listed_plans = {
        x["id"]: x["customer_id"] for x in c.get("/v1/plans", headers=company.admin).json()
    }
    assert listed_plans[plan_id] == alpha


@pytest.mark.req("SE-02")
def test_grants_combine_site_and_customer_in_one_grant(
    company: Company, engines: tuple[Engine, Engine]
) -> None:
    c, alpha, beta = company.client, company.alpha, company.beta
    north, south = add_sites(company.owner, company.id, "North", "South")
    vehicles = {}
    for site in (north, south):
        response = c.post(
            "/v1/vehicles",
            headers=company.admin,
            json={"vehicle": company.vehicle_body, "site_id": str(site)},
        )
        assert response.status_code == 201, response.text
        vehicles[site] = response.json()["id"]
    plans = {}
    for site in (north, south):
        for customer in (alpha, beta):
            response = c.post(
                "/v1/plans",
                headers=company.admin,
                json={
                    "name": "x",
                    "vehicle_id": vehicles[site],
                    "load_list_id": company.lists[customer],
                },
            )
            assert response.status_code == 201, response.text
            plans[(site, customer)] = response.json()["id"]
    person = company.user(
        "crossed",
        {"role": "loader", "site_id": str(north), "customer_id": alpha},
        {"role": "loader", "site_id": str(south), "customer_id": beta},
    )
    seen = {x["id"] for x in c.get("/v1/plans", headers=person).json()}
    assert {plans[(north, alpha)], plans[(south, beta)]} <= seen
    assert not {plans[(north, beta)], plans[(south, alpha)]} & seen
    assert c.get(f"/v1/plans/{plans[(north, beta)]}", headers=person).status_code == 404
    assert c.get(f"/v1/plans/{plans[(south, beta)]}", headers=person).status_code == 200
    # Storing too: a planner of Alpha on North and of Beta on South cannot plan Alpha's list in
    # a South vehicle, though each half is covered by one of the grants.
    planner = company.user(
        "crossed-planner",
        {"role": "planner", "site_id": str(north), "customer_id": alpha},
        {"role": "planner", "site_id": str(south), "customer_id": beta},
    )
    crossed = c.post(
        "/v1/plans",
        headers=planner,
        json={"name": "x", "vehicle_id": vehicles[south], "load_list_id": company.lists[alpha]},
    )
    assert crossed.status_code == 403
    # A split offering one vehicle the grant does not cover is refused whole, storing nothing.
    before = len(c.get("/v1/plans", headers=planner).json())
    crossed_split = c.post(
        "/v1/splits",
        headers=planner,
        json={
            "name": "x",
            "vehicles": [{"vehicle_id": vehicles[north]}, {"vehicle_id": vehicles[south]}],
            "load_list_id": company.lists[alpha],
        },
    )
    assert crossed_split.status_code == 403
    # Likewise a comparison offering such a vehicle for the fewest-vehicles variant.
    crossed_variants = c.post(
        "/v1/variants",
        headers=planner,
        json={
            "name": "x",
            "vehicle_id": vehicles[north],
            "extra_vehicle_ids": [vehicles[south]],
            "load_list_id": company.lists[alpha],
        },
    )
    assert crossed_variants.status_code == 403
    assert len(c.get("/v1/plans", headers=planner).json()) == before
    allowed = c.post(
        "/v1/plans",
        headers=planner,
        json={"name": "x", "vehicle_id": vehicles[north], "load_list_id": company.lists[alpha]},
    )
    assert allowed.status_code == 201, allowed.text


@pytest.mark.req("SE-02")
def test_the_customer_register_is_checked(company: Company) -> None:
    c = company.client
    unknown = str(uuid.uuid4())
    refused = c.post(
        "/v1/users",
        headers=company.admin,
        json={
            "login": "nobody",
            "password": company.password,
            "roles": [{"role": "planner", "customer_id": unknown}],
        },
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["details"][0]["type"] == "unknown_customer"
    unknown_list = c.post(
        "/v1/load-lists", headers=company.admin, params={"customer_id": unknown}, json=LIST
    )
    assert unknown_list.status_code == 422
    assert unknown_list.json()["error"]["details"][0]["type"] == "unknown_customer"
    taken = c.post(
        "/v1/customers", headers=company.admin, json={"name": "Again", "reference": "A-1"}
    )
    assert taken.status_code == 409
    gone = company.customer("Gone", None)
    assert (
        c.put(
            f"/v1/customers/{gone}", headers=company.admin, json={"name": "Gone", "archived": True}
        ).status_code
        == 204
    )
    archived = c.post(
        "/v1/load-lists",
        headers=company.admin,
        params={"customer_id": gone},
        json={
            "name": "x",
            "lines": [
                {
                    "id": "L1",
                    "article": {
                        "reference": "B",
                        "designation": "Box",
                        "gross_mass_kg": 2,
                        "shape": {
                            "kind": "box",
                            "size": {"length_cm": 10, "width_cm": 10, "height_cm": 10},
                        },
                    },
                }
            ],
        },
    )
    assert archived.status_code == 409
    assert c.get(f"/v1/customers/{gone}", headers=company.admin).json()["archived"] is True
    assert (
        c.put(
            f"/v1/customers/{uuid.uuid4()}", headers=company.admin, json={"name": "x"}
        ).status_code
        == 404
    )
    site_admin_site = add_sites(company.owner, company.id, "East")[0]
    site_admin = company.user("east-admin", {"role": "admin", "site_id": str(site_admin_site)})
    assert c.post("/v1/customers", headers=site_admin, json={"name": "X"}).status_code == 403


@pytest.mark.req("SE-02")
def test_api_keys_reach_every_customer(company: Company) -> None:
    c = company.client
    made = c.post(
        "/v1/api-keys",
        headers=company.admin,
        json={"name": "erp", "scopes": ["customers:read", "customers:write", "load_lists:read"]},
    )
    assert made.status_code == 201, made.text
    key = {"Authorization": f"Bearer {made.json()['token']}"}
    assert {company.alpha, company.beta} <= {
        x["id"] for x in c.get("/v1/customers", headers=key).json()
    }
    assert len(c.get("/v1/load-lists", headers=key).json()) >= 3
    assert c.post("/v1/customers", headers=key, json={"name": "From the ERP"}).status_code == 201


@pytest.mark.req("SE-02")
def test_sso_never_widens_a_grant_of_a_customer_that_is_gone(
    company: Company, engines: tuple[Engine, Engine]
) -> None:
    from tlo_api.auth.oidc import RoleRule
    from tlo_api.auth.sso_accounts import NoRoleError, SsoAccounts, unknown_scope
    from tlo_api.db.session import tenant_session

    _, api = engines
    accounts = SsoAccounts(api, 3600)
    gone = uuid.uuid4()
    with pytest.raises(NoRoleError):
        accounts.sign_in(
            company.id, "k" * 64, frozenset({Grant(Role.PLANNER, None, gone)}), datetime.now(UTC)
        )
    alpha = uuid.UUID(company.alpha)
    result = accounts.sign_in(
        company.id,
        "k" * 64,
        frozenset({Grant(Role.PLANNER, None, alpha), Grant(Role.ADMIN, None, gone)}),
        datetime.now(UTC),
    )
    me = company.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {result.token}"})
    assert me.json()["roles"] == [
        {"role": "planner", "site_id": None, "customer_id": company.alpha}
    ]
    with tenant_session(api, company.id, "test") as session:
        assert (
            unknown_scope(session, company.id, [RoleRule("x", Role.PLANNER, None, gone)])
            == "a rule names an unknown customer"
        )
        assert (
            unknown_scope(session, company.id, [RoleRule("x", Role.PLANNER, None, alpha)]) is None
        )
        with pytest.raises(ProgrammingError, match="permission denied"):
            session.execute(text("DELETE FROM customers"))
