"""Tests for the fleet, article and catalogue API (plan step P1.28; FL-01, FL-08, MA-01).

Acceptance criteria: archived vehicles and articles are hidden from planning but kept for
history; all validation errors of the domain are returned with field paths.
"""

from __future__ import annotations

import copy
import secrets
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from db_support import app_engine, owner_url
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from tlo_api.auth.admin import create_tenant
from tlo_api.db.migrate import downgrade, upgrade
from tlo_api.db.session import make_engine
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings

URL = owner_url()
PASSWORD = secrets.token_urlsafe(18)

CONTAINER: dict[str, Any] = {
    "name": "Box 20", "kind": "container", "body_type": "container",
    "interior": {"length_cm": 589, "width_cm": 235, "height_cm": 236},
    "openings": [{"wall": "rear", "width_cm": 224, "height_cm": 226}],
    "weights": {"gross_vehicle_weight_kg": 23930, "tare_kg": 2230, "payload_kg": 21700},
}  # fmt: skip
SIZE = {"length_cm": 120, "width_cm": 80, "height_cm": 100}
DRUM: dict[str, Any] = {
    "reference": "UN1263", "designation": "Paint", "gross_mass_kg": 220,
    "shape": {"kind": "box", "size": SIZE},
    "packaging": {"type": "drum"},
    "dangerous_goods": {"un_number": "1263", "adr_class": "3", "packing_group": "II",
                        "net_quantity_kg": 200},
}  # fmt: skip


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Engine, Engine]]:
    downgrade(URL)
    upgrade(URL)
    owner = make_engine(URL)
    api = app_engine(owner, URL)
    yield owner, api
    api.dispose()
    owner.dispose()


class World:
    """A tenant with two sites and accounts of several roles, signed in."""

    def __init__(self, owner: Engine, api: Engine) -> None:
        self.tenant = create_tenant(owner, "Acme", "admin", PASSWORD)
        app = create_app(Settings(env=Environment.TEST, login_rate_per_min=1000,
                                  max_concurrent_logins=64), engine=api)  # fmt: skip
        self.client = TestClient(app, raise_server_exceptions=False)
        self.site_a, self.site_b = uuid.uuid4(), uuid.uuid4()
        with Session(owner) as session, session.begin():
            session.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                            {"t": str(self.tenant)})  # fmt: skip
            for site, name in ((self.site_a, "A"), (self.site_b, "B")):
                session.execute(text("INSERT INTO sites (id, tenant_id, name) "
                                     "VALUES (:s, :t, :n)"),
                                {"s": site, "t": self.tenant, "n": name})  # fmt: skip
        self.admin = self.sign_in("admin")
        for login, role, site in (("data-a", "data_manager", self.site_a),
                                  ("planner-a", "planner", self.site_a),
                                  ("driver-1", "driver", None)):  # fmt: skip
            grant = {"role": role, "site_id": str(site) if site else None}
            created = self.client.post("/v1/users", headers=self.admin, json={
                "login": login, "password": PASSWORD, "roles": [grant]})  # fmt: skip
            assert created.status_code == 201, created.text

    def sign_in(self, login: str) -> dict[str, str]:
        token = self.client.post(
            "/v1/auth/login",
            json={"tenant": str(self.tenant), "login": login, "password": PASSWORD},
        ).json()["token"]
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def world(engines: tuple[Engine, Engine]) -> World:
    return World(*engines)


# --- vehicles ----------------------------------------------------------------------------------


@pytest.mark.req("FL-01")
def test_a_vehicle_is_created_read_replaced_and_archived(world: World) -> None:
    api, admin = world.client, world.admin
    created = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER})
    assert created.status_code == 201
    vehicle_id = created.json()["id"]
    read = api.get(f"/v1/vehicles/{vehicle_id}", headers=admin).json()
    assert (read["vehicle"]["name"], read["site_id"]) == ("Box 20", None)
    renamed = {**CONTAINER, "name": "Box 20 (dented)"}
    assert api.put(f"/v1/vehicles/{vehicle_id}", headers=admin,
                   json={"vehicle": renamed}).status_code == 204  # fmt: skip
    assert api.get(f"/v1/vehicles/{vehicle_id}",
                   headers=admin).json()["vehicle"]["name"] == "Box 20 (dented)"  # fmt: skip
    assert api.post(f"/v1/vehicles/{vehicle_id}/archive", headers=admin).status_code == 204


@pytest.mark.req("FL-01")
def test_archived_records_are_hidden_from_planning_but_kept(world: World) -> None:
    api, admin = world.client, world.admin
    kept = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER}).json()["id"]
    old = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER}).json()["id"]
    api.post(f"/v1/vehicles/{old}/archive", headers=admin)
    listed = [v["id"] for v in api.get("/v1/vehicles", headers=admin).json()]
    assert kept in listed
    assert old not in listed
    every = [v["id"] for v in api.get("/v1/vehicles?include_archived=true", headers=admin).json()]
    assert {kept, old} <= set(every)
    history = api.get(f"/v1/vehicles/{old}", headers=admin).json()
    assert history["vehicle"]["archived"] is True
    drum = api.post("/v1/articles", headers=admin, json=DRUM).json()["id"]
    assert api.post(f"/v1/articles/{drum}/archive", headers=admin).status_code == 204
    assert drum not in [a["id"] for a in api.get("/v1/articles", headers=admin).json()]
    assert api.get(f"/v1/articles/{drum}", headers=admin).json()["archived"] is True


@pytest.mark.req("FL-01", "MA-01")
def test_domain_validation_errors_come_back_with_field_paths(world: World) -> None:
    api, admin = world.client, world.admin
    broken = copy.deepcopy(CONTAINER)
    broken["interior"]["length_cm"] = -5
    broken["openings"][0]["height_cm"] = 400  # higher than the body: a model-level rule
    error = api.post("/v1/vehicles", headers=admin, json={"vehicle": broken}).json()["error"]
    assert error["code"] == "validation_error"
    assert "vehicle.interior.length_cm" in {d["path"] for d in error["details"]}
    door = {**CONTAINER, "openings": [{"wall": "rear", "width_cm": 224, "height_cm": 400}]}
    error = api.post("/v1/vehicles", headers=admin, json={"vehicle": door}).json()["error"]
    assert any("higher than the body" in d["message"] for d in error["details"])
    assert all(d["path"].startswith("vehicle") for d in error["details"])
    bad_drum = {**DRUM, "dangerous_goods": {**DRUM["dangerous_goods"], "un_number": "12"}}
    error = api.post("/v1/articles", headers=admin, json=bad_drum).json()["error"]
    assert "dangerous_goods.un_number" in {d["path"] for d in error["details"]}
    unknown_site = {"vehicle": CONTAINER, "site_id": str(uuid.uuid4())}
    error = api.post("/v1/vehicles", headers=admin, json=unknown_site).json()["error"]
    assert error["details"][0]["path"] == "site_id"


# --- catalogue (FL-08) -------------------------------------------------------------------------


@pytest.mark.req("FL-08", "LO-09")
def test_a_catalogue_model_is_copied_with_the_users_values(world: World) -> None:
    api, admin = world.client, world.admin
    entries = api.get("/v1/catalogue", headers=admin).json()
    assert "container-20-gp" in {e["id"] for e in entries}
    unconfirmed = api.post("/v1/vehicles/from-catalogue", headers=admin,
                           json={"entry_id": "container-20-gp", "name": "My box"})  # fmt: skip
    error = unconfirmed.json()["error"]
    assert unconfirmed.status_code == 422
    assert {"changes.interior_length_cm": "unverified"}.items() <= {
        d["path"]: d["type"] for d in error["details"]}.items()  # fmt: skip
    copied = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "container-20-gp", "name": "My box", "accept_unverified": True})  # fmt: skip
    assert copied.status_code == 201
    stored = api.get(f"/v1/vehicles/{copied.json()['id']}", headers=admin).json()
    assert (stored["catalogue_entry"], stored["vehicle"]["name"]) == ("container-20-gp", "My box")
    assert (stored["vehicle"]["make"], stored["vehicle"]["registration"]) == (None, None)
    named = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "container-20-gp", "name": "My box", "accept_unverified": True,
        "make": "CIMC", "registration": "MSKU 123"}).json()["id"]  # fmt: skip
    vehicle = api.get(f"/v1/vehicles/{named}", headers=admin).json()["vehicle"]
    assert (vehicle["make"], vehicle["registration"]) == ("CIMC", "MSKU 123")
    incomplete = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "semi-trailer-standard", "name": "T", "accept_unverified": True})  # fmt: skip
    # A multi-temperature model without a published layout is copied without one; nothing is
    # estimated in its place (LO-09, ADR-0069).
    entry = {e["id"]: e for e in entries}["semi-trailer-reefer-multitemp"]
    assert entry["multi_temperature"]["status"] == "missing"
    missing = {d["path"] for d in incomplete.json()["error"]["details"]}
    assert "changes.interior_height_cm" in missing
    assert (
        api.post(
            "/v1/vehicles/from-catalogue", headers=admin, json={"entry_id": "nope", "name": "x"}
        ).json()["error"]["details"][0]["path"]
        == "entry_id"
    )


# --- roles, sites and tenants ------------------------------------------------------------------


@pytest.mark.req("SE-02", "SE-05")
def test_roles_and_sites_decide_who_reads_and_writes(
    world: World, engines: tuple[Engine, Engine]
) -> None:
    api, admin = world.client, world.admin
    data_a, planner_a, driver = (world.sign_in("data-a"), world.sign_in("planner-a"),
                                 world.sign_in("driver-1"))  # fmt: skip
    on_a = {"vehicle": CONTAINER, "site_id": str(world.site_a)}
    on_b = {"vehicle": CONTAINER, "site_id": str(world.site_b)}
    a_id = api.post("/v1/vehicles", headers=data_a, json=on_a).json()["id"]
    assert api.post("/v1/vehicles", headers=data_a, json=on_b).status_code == 403
    # A vehicle for every site needs the role on every site.
    assert api.post("/v1/vehicles", headers=data_a, json={"vehicle": CONTAINER}).status_code == 403
    b_id = api.post("/v1/vehicles", headers=admin, json=on_b).json()["id"]
    assert [v["id"] for v in api.get("/v1/vehicles", headers=planner_a).json()] == [a_id]
    assert api.get(f"/v1/vehicles/{b_id}", headers=planner_a).status_code == 404
    assert api.put(f"/v1/vehicles/{a_id}", headers=data_a, json=on_b).status_code == 403
    assert api.post("/v1/vehicles", headers=planner_a, json=on_a).status_code == 403
    assert api.post("/v1/articles", headers=data_a, json=DRUM).status_code == 403
    assert api.get("/v1/vehicles", headers=driver).status_code == 403
    # Another tenant's identifiers do not exist here.
    other = World(*engines)
    assert other.client.get(f"/v1/vehicles/{a_id}", headers=other.admin).status_code == 404
    assert other.client.put(f"/v1/vehicles/{a_id}", headers=other.admin,
                            json={"vehicle": CONTAINER}).status_code == 404  # fmt: skip


@pytest.mark.req("DO-05")
def test_master_data_changes_are_audited(world: World, engines: tuple[Engine, Engine]) -> None:
    api, admin = world.client, world.admin
    vehicle_id = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER}).json()["id"]
    api.post(f"/v1/vehicles/{vehicle_id}/archive", headers=admin)
    with Session(engines[0]) as session:
        actions = session.execute(text(
            "SELECT action, actor FROM audit_entries WHERE table_name = 'vehicles' "
            "AND row_id = :v ORDER BY id"), {"v": vehicle_id}).all()  # fmt: skip
    assert [a for a, _ in actions] == ["INSERT", "UPDATE"]
    assert all(actor.startswith("user:") for _, actor in actions)


def test_the_unknown_ids_and_missing_records_answer_404(world: World) -> None:
    api, admin = world.client, world.admin
    missing = str(uuid.uuid4())
    for method, path in (("GET", f"/v1/vehicles/{missing}"), ("GET", f"/v1/articles/{missing}"),
                         ("POST", f"/v1/vehicles/{missing}/archive"),
                         ("POST", f"/v1/articles/{missing}/archive")):  # fmt: skip
        assert api.request(method, path, headers=admin).status_code == 404
    assert api.put(f"/v1/articles/{missing}", headers=admin, json=DRUM).status_code == 404
    drum = api.post("/v1/articles", headers=admin, json=DRUM).json()["id"]
    assert api.put(f"/v1/articles/{drum}", headers=admin,
                   json={**DRUM, "designation": "Paint, red"}).status_code == 204  # fmt: skip
    assert api.get(f"/v1/articles/{drum}", headers=admin).json()["article"]["designation"] == (
        "Paint, red")  # fmt: skip


def test_without_a_database_the_fleet_answers_503() -> None:
    from tlo_api.auth.deps import current_principal
    from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role

    app = create_app(Settings(env=Environment.TEST))
    admin = Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.ADMIN)}), PrincipalKind.USER
    )
    app.dependency_overrides[current_principal] = lambda: admin
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/v1/vehicles").status_code == 503


@pytest.mark.req("FL-01")
def test_only_the_archive_route_changes_the_archive_flag(world: World) -> None:
    api, admin = world.client, world.admin
    born_archived = api.post("/v1/vehicles", headers=admin,
                             json={"vehicle": {**CONTAINER, "archived": True}})  # fmt: skip
    assert born_archived.json()["error"]["details"][0]["path"] == "vehicle.archived"
    vehicle_id = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER}).json()["id"]
    api.post(f"/v1/vehicles/{vehicle_id}/archive", headers=admin)
    replaced = api.put(f"/v1/vehicles/{vehicle_id}", headers=admin,
                       json={"vehicle": {**CONTAINER, "name": "Renamed"}})  # fmt: skip
    assert replaced.status_code == 204
    assert vehicle_id not in [v["id"] for v in api.get("/v1/vehicles", headers=admin).json()]
    stored = api.get(f"/v1/vehicles/{vehicle_id}", headers=admin).json()
    assert (stored["archived"], stored["vehicle"]["name"]) == (True, "Renamed")


@pytest.mark.req("FL-08")
def test_an_invalid_catalogue_copy_names_its_fields(world: World) -> None:
    api, admin = world.client, world.admin
    wide_door = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "container-20-gp", "name": "Box", "accept_unverified": True,
        "changes": {"rear_door_width_cm": 300}})  # fmt: skip
    error = wide_door.json()["error"]
    assert wide_door.status_code == 422
    assert all(d["path"].startswith("vehicle") for d in error["details"])
    blank = api.post("/v1/vehicles/from-catalogue", headers=admin,
                     json={"entry_id": "container-20-gp", "name": "   "})  # fmt: skip
    assert (blank.status_code, blank.json()["error"]["details"][0]["path"]) == (422, "name")
    trailer = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "semi-trailer-standard", "name": "T", "accept_unverified": True,
        "changes": {"interior_height_cm": 270, "rear_door_width_cm": 248,
                    "rear_door_height_cm": 265, "gross_vehicle_weight_kg": 36000,
                    "tare_kg": 7000, "payload_kg": 29000}})  # fmt: skip
    assert trailer.status_code == 422  # a semi-trailer needs its kingpin (supports)
    assert any("kingpin" in d["message"] for d in trailer.json()["error"]["details"])


@pytest.mark.req("SE-02", "SE-05")
def test_site_writers_and_other_tenants_stay_within_their_reach(
    world: World,
    engines: tuple[Engine, Engine],
) -> None:
    api, admin, data_a = world.client, world.admin, world.sign_in("data-a")
    shared = api.post("/v1/vehicles", headers=admin, json={"vehicle": CONTAINER}).json()["id"]
    on_b = api.post(
        "/v1/vehicles", headers=admin, json={"vehicle": CONTAINER, "site_id": str(world.site_b)}
    ).json()["id"]
    # Readable (a vehicle for every site), but not theirs to change: 403.
    assert api.put(f"/v1/vehicles/{shared}", headers=data_a,
                   json={"vehicle": CONTAINER}).status_code == 403  # fmt: skip
    assert api.post(f"/v1/vehicles/{shared}/archive", headers=data_a).status_code == 403
    # Not readable at all: 404, whatever is asked.
    assert (
        api.put(
            f"/v1/vehicles/{on_b}",
            headers=data_a,
            json={"vehicle": CONTAINER, "site_id": str(world.site_a)},
        ).status_code
        == 404
    )
    drum = api.post("/v1/articles", headers=admin, json=DRUM).json()["id"]
    assert api.put(f"/v1/articles/{drum}", headers=data_a, json=DRUM).status_code == 403
    assert api.post(f"/v1/articles/{drum}/archive", headers=data_a).status_code == 403
    other = World(*engines)
    for method, path in (("GET", f"/v1/articles/{drum}"), ("POST", f"/v1/articles/{drum}/archive")):
        assert other.client.request(method, path, headers=other.admin).status_code == 404
    assert other.client.put(f"/v1/articles/{drum}", headers=other.admin,
                            json=DRUM).status_code == 404  # fmt: skip
    foreign_site = other.client.post("/v1/vehicles/from-catalogue", headers=other.admin, json={
        "entry_id": "container-20-gp", "name": "Box", "accept_unverified": True,
        "site_id": str(world.site_a)})  # fmt: skip
    assert foreign_site.json()["error"]["details"][0]["path"] == "site_id"


@pytest.mark.req("FL-01")
def test_the_sites_listed_are_those_the_readers_roles_cover(world: World,
                                                            engines: tuple[Engine, Engine]
                                                            ) -> None:  # fmt: skip
    api = world.client

    def names(headers: dict[str, str]) -> list[str]:
        return [site["name"] for site in api.get("/v1/sites", headers=headers).json()]

    assert names(world.admin) == ["A", "B"]
    assert names(world.sign_in("planner-a")) == ["A"]
    second = api.get("/v1/sites?limit=1&offset=1", headers=world.admin).json()
    assert [site["name"] for site in second] == ["B"]
    assert api.get("/v1/sites?limit=501", headers=world.admin).status_code == 422
    assert api.get("/v1/sites", headers=world.sign_in("driver-1")).status_code == 403
    assert api.get("/v1/sites").status_code == 401
    other = World(*engines)  # another tenant never sees these sites
    ids = {s["id"] for s in other.client.get("/v1/sites", headers=other.admin).json()}
    assert ids == {str(other.site_a), str(other.site_b)}


@pytest.mark.req("FL-01")
def test_lists_are_paginated_and_filtered_by_site(world: World) -> None:
    api, admin, planner_a = world.client, world.admin, world.sign_in("planner-a")
    for site in (world.site_a, world.site_b, None):
        api.post("/v1/vehicles", headers=admin,
                 json={"vehicle": CONTAINER, "site_id": str(site) if site else None})  # fmt: skip
    every = api.get("/v1/vehicles?limit=500", headers=admin).json()
    assert len(every) == 3
    first, second = (api.get(f"/v1/vehicles?limit=2&offset={o}", headers=admin).json()
                     for o in (0, 2))  # fmt: skip
    assert [v["id"] for v in first + second] == [v["id"] for v in every]
    seen = {v["site_id"] for v in api.get("/v1/vehicles?include_archived=true",
                                          headers=planner_a).json()}  # fmt: skip
    assert seen == {str(world.site_a), None}
    assert api.get("/v1/vehicles?limit=501", headers=admin).status_code == 422


@pytest.mark.req("MA-01", "MA-03", "MA-07")
def test_an_article_keeps_its_packaging_and_dangerous_goods(world: World,
                                                            engines: tuple[Engine, Engine]
                                                            ) -> None:  # fmt: skip
    api, admin = world.client, world.admin
    drum = api.post("/v1/articles", headers=admin, json=DRUM).json()["id"]
    stored = api.get(f"/v1/articles/{drum}", headers=admin).json()["article"]
    assert stored["packaging"]["type"] == "drum"
    assert (stored["dangerous_goods"]["un_number"], stored["dangerous_goods"]["adr_class"]) == (
        "1263", "3")  # fmt: skip
    api.post(f"/v1/articles/{drum}/archive", headers=admin)
    with Session(engines[0]) as session:
        actions = session.execute(text("SELECT action FROM audit_entries WHERE table_name = "
                                       "'articles' AND row_id = :a ORDER BY id"),
                                  {"a": drum}).scalars().all()  # fmt: skip
    assert actions == ["INSERT", "UPDATE"]


@pytest.mark.req("FL-08", "LO-09", "TE-02")
def test_an_unverified_catalogue_layout_is_named_before_it_is_copied(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tlo_api import fleet
    from tlo_domain.catalog import Catalog, load_default_catalog

    shipped = load_default_catalog()
    data = shipped.entry("container-20-gp").model_dump(mode="json")
    data.update({"id": "reefer-test", "multi_temperature": {
        "status": "unverified", "source": "test data, https://example.org",
        "layout": {"bulkheads": [{"label": "B1", "min_x_cm": 200, "max_x_cm": 400,
                                  "step_cm": 50, "thickness_cm": 6}],
                   "bands": [{"label": "frozen", "temperature_min_c": -20,
                              "temperature_max_c": -18},
                             {"label": "chilled", "temperature_min_c": 2,
                              "temperature_max_c": 6}]}}})  # fmt: skip
    catalogue = Catalog.model_validate({"version": "test", "entries": [data]})
    monkeypatch.setattr(fleet, "_catalogue", lambda: catalogue)
    api, admin = world.client, world.admin
    refused = api.post("/v1/vehicles/from-catalogue", headers=admin,
                       json={"entry_id": "reefer-test", "name": "Reefer"})  # fmt: skip
    assert refused.status_code == 422
    details = {d["path"]: d["type"] for d in refused.json()["error"]["details"]}
    assert details["multi_temperature"] == "unverified"
    copied = api.post("/v1/vehicles/from-catalogue", headers=admin, json={
        "entry_id": "reefer-test", "name": "Reefer", "accept_unverified": True})  # fmt: skip
    assert copied.status_code == 201
    stored = api.get(f"/v1/vehicles/{copied.json()['id']}", headers=admin).json()
    assert stored["vehicle"]["multi_temperature"]["bulkheads"][0]["label"] == "B1"
