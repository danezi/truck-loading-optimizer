"""Tests for the plan computation and validation API (plan step P1.30).

Acceptance criteria: a plan that fails validation is never returned as valid (an injected
faulty engine); every rental-mode and fill-suggestion plan is re-checked by the validator
before it is shown. The recalculation time (OP-03) is measured by ``tools/bench``.
"""

from __future__ import annotations

import copy
import json
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from tlo_api.auth.admin import create_tenant
from tlo_api.errors import ApiError
from tlo_api.main import create_app
from tlo_api.planning import Jobs, JobState, Planner
from tlo_api.settings import Environment, Settings
from tlo_domain.geometry import Point3
from tlo_domain.load_list import LoadLine, LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters
from tlo_engine.fill import Suggestion
from tlo_engine.rental import RentalAnswer

ROOT = Path(__file__).resolve().parents[3]
SCENARIO = json.loads((ROOT / "tests" / "scenarios" / "truck-7t5-mixed.json").read_text("utf-8"))
VEHICLE: dict[str, Any] = SCENARIO["vehicle"]


def small_list(name: str = "Tour", quantities: tuple[int, ...] = (2, 3, 4)) -> dict[str, Any]:
    """The reference truck's list with fewer units, so that a plan takes a second."""
    data = copy.deepcopy(SCENARIO["load_list"])
    data["name"] = name
    for line, quantity in zip(data["lines"], quantities, strict=True):
        line["quantity"] = quantity
    return data


def overlapping(plan: LoadPlan) -> LoadPlan:
    """A plan whose second unit is moved onto the first: a geometry error for the validator."""
    first, second, *rest = plan.loading_sequence()
    moved = second.model_copy(update={"position": first.position})
    return plan.model_copy(update={"placements": (first, moved, *rest)})


class FaultyPlanner(Planner):
    """An engine that returns broken plans everywhere (the validator must catch every one)."""

    def build(self, load_list: LoadList, vehicle: Vehicle, rules: RuleSet, *, seed: int,
              tractor: Tractor | None, parameters: EngineParameters, name: str,
              bulkhead_positions_cm: tuple[float, ...] | None = None) -> LoadPlan:  # fmt: skip
        return overlapping(super().build(load_list, vehicle, rules, seed=seed, tractor=tractor,
                                         parameters=parameters, name=name,
                                         bulkhead_positions_cm=bulkhead_positions_cm))  # fmt: skip

    def recompute(self, previous: LoadPlan, load_list: LoadList, rules: RuleSet) -> LoadPlan:
        return overlapping(super().recompute(previous, load_list, rules))

    def add(self, plan: LoadPlan, item: LoadLine | str, suggestion: Suggestion,
            rules: RuleSet) -> LoadPlan:  # fmt: skip
        added = super().add(plan, item, suggestion, rules)
        last = added.loading_sequence()[-1]
        broken = last.model_copy(update={"position": Point3(x_cm=0, y_cm=0, z_cm=0)})
        kept = [p for p in added.placements if p.unit_id != last.unit_id]
        return added.model_copy(update={"placements": (*kept, broken)})

    def rental(self, load_list: LoadList, candidates: Any, rules: RuleSet, *,
               licences: Any, seed: int) -> RentalAnswer:  # fmt: skip
        answer = super().rental(load_list, candidates, rules, licences=licences, seed=seed)

        def broken(option: Any) -> Any:
            if option is None:
                return None
            plans = tuple(overlapping(p) for p in option.plans)
            return option.__class__(**{**option.__dict__, "plans": plans})

        return RentalAnswer(broken(answer.recommended), broken(answer.drivable),
                            broken(answer.two_trips), answer.door_checks)  # fmt: skip


class UnmovedPlanner(Planner):
    """An engine whose ``add`` forgets the item: a valid plan, but not the suggested one."""

    def add(self, plan: LoadPlan, item: LoadLine | str, suggestion: Suggestion,
            rules: RuleSet) -> LoadPlan:  # fmt: skip
        return plan


class FailingPlanner(Planner):
    """An engine that crashes."""

    def build(self, *args: Any, **kwargs: Any) -> LoadPlan:
        raise RuntimeError("engine bug")


class RefusingPlanner(Planner):
    """An engine that refuses the data, as for a vehicle without axle data."""

    def build(self, *args: Any, **kwargs: Any) -> LoadPlan:
        raise ValueError("the vehicle has no axle data")


# --- database fixtures -------------------------------------------------------------------------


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


class Tenant:
    """A tenant with an administrator, a client and a way to add users."""

    def __init__(self, engines: tuple[Engine, Engine], planner: Planner | None = None,
                 ports: dict[str, Any] | None = None, **settings: Any) -> None:  # fmt: skip
        owner, api = engines
        self.password = secrets.token_urlsafe(18)
        self.id = create_tenant(owner, "Acme", "admin", self.password)
        config = Settings(env=Environment.TEST, login_rate_per_min=1000, **settings)
        self.client = TestClient(create_app(config, engine=api, planner=planner, **(ports or {})),
                                 raise_server_exceptions=False)  # fmt: skip
        self.admin = self.sign_in("admin")

    def sign_in(self, login: str) -> dict[str, str]:
        token = self.client.post(
            "/v1/auth/login",
            json={"tenant": str(self.id), "login": login, "password": self.password},
        ).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    def user(self, login: str, *roles: str) -> dict[str, str]:
        self.client.post("/v1/users", headers=self.admin, json={
            "login": login, "password": self.password,
            "roles": [{"role": r} for r in roles]})  # fmt: skip
        return self.sign_in(login)

    def vehicle(self, name: str = "Truck", **changes: Any) -> str:
        vehicle = {**copy.deepcopy(VEHICLE), "name": name, **changes}
        response = self.client.post("/v1/vehicles", headers=self.admin, json={"vehicle": vehicle})
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def load_list(self, data: dict[str, Any] | None = None) -> str:
        response = self.client.post("/v1/load-lists", headers=self.admin,
                                    json=data or small_list())  # fmt: skip
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def compute(self, headers: dict[str, str], vehicle_id: str, list_id: str) -> Any:
        return self.client.post("/v1/plans", headers=headers, json={
            "name": "Monday", "vehicle_id": vehicle_id, "load_list_id": list_id})  # fmt: skip


def poll(client: TestClient, headers: dict[str, str], job_id: str,
         done: Callable[[dict[str, Any]], bool] = lambda j: j["state"] != "running"
         ) -> dict[str, Any]:  # fmt: skip
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        body: dict[str, Any] = client.get(f"/v1/plan-jobs/{job_id}", headers=headers).json()
        if done(body):
            return body
        time.sleep(0.2)
    raise AssertionError("the job did not finish")


# --- tests -------------------------------------------------------------------------------------


def test_plan_routes_answer_503_without_a_database() -> None:
    from tlo_api.auth.deps import current_principal
    from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role

    app = create_app(Settings(env=Environment.TEST))
    planner = Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.PLANNER)}), PrincipalKind.USER
    )
    app.dependency_overrides[current_principal] = lambda: planner
    assert TestClient(app).get("/v1/plans").status_code == 503


@pytest.mark.req("CA-01", "OP-07", "QL-02")
def test_a_computed_plan_is_validated_stored_and_read_again(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    created = acme.compute(planner, acme.vehicle(), acme.load_list())
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "validated"
    assert not [v for v in body["validation"] if v["severity"] == "error"]
    assert len(body["plan"]["placements"]) == 9
    assert (body["figures"]["units_loaded"], body["figures"]["units_total"]) == (9, 9)
    read = acme.client.get(f"/v1/plans/{body['id']}", headers=planner).json()
    assert (read["status"], read["plan"]) == ("validated", body["plan"])
    assert read["figures"] == body["figures"]
    listing = acme.client.get("/v1/plans", headers=planner).json()
    assert [(p["id"], p["status"], p["placed"]) for p in listing] == [(body["id"], "validated", 9)]


@pytest.mark.req("CA-06", "OP-07")
def test_the_list_counts_unplanned_pieces_and_an_outdated_status_is_said(
    engines: tuple[Engine, Engine],
) -> None:
    from sqlalchemy import text
    from tlo_api.db.session import tenant_session

    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    assert plan["outdated"] is False
    excluded = [
        {"line_id": f"X{n}", "designation": "Crate", "quantity": n, "priority": "optional",
         "reason": "missing_data", "detail": None}
        for n in (3, 4)
    ]  # fmt: skip
    with tenant_session(engines[1], acme.id, "test") as session:
        session.execute(text("UPDATE plans SET status = 'refused', data = "
                             "jsonb_set(data, '{excluded_lines}', CAST(:lines AS jsonb)) "
                             "WHERE id = :id"),
                        {"id": plan["id"], "lines": json.dumps(excluded)})  # fmt: skip
    listed = acme.client.get("/v1/plans", headers=planner).json()
    assert [(p["placed"], p["unplaced"]) for p in listed] == [(9, 7)]
    read = acme.client.get(f"/v1/plans/{plan['id']}", headers=planner).json()
    assert (read["status"], read["outdated"]) == ("refused", True)
    assert read["figures"]["units_total"] == 16


@pytest.mark.req("OP-07", "QL-02")
def test_a_faulty_engine_never_gets_a_plan_shown_as_valid(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=FaultyPlanner())
    planner = acme.user("planner-1", "planner")
    vehicle_id, list_id = acme.vehicle(), acme.load_list()
    created = acme.compute(planner, vehicle_id, list_id).json()
    assert created["status"] == "refused"
    assert "overlap" in {v["code"] for v in created["validation"]}
    plan_id = created["id"]
    assert acme.client.get(f"/v1/plans/{plan_id}", headers=planner).json()["status"] == "refused"
    assert acme.client.get("/v1/plans", headers=planner).json()[0]["status"] == "refused"
    again = acme.client.post(f"/v1/plans/{plan_id}/recompute", headers=planner, json={}).json()
    assert again["status"] == "refused"


@pytest.mark.req("LO-02", "OP-07")
def test_a_rental_plan_the_validator_refuses_is_never_recommended(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=FaultyPlanner())
    planner = acme.user("planner-1", "planner")
    small = acme.vehicle("Small")
    big = acme.vehicle("Big", interior={**VEHICLE["interior"], "length_cm": 700})
    answer = acme.client.post("/v1/rental", headers=planner, json={
        "load_list_id": acme.load_list(), "vehicle_ids": [small, big],
        "licences": ["C"]}).json()  # fmt: skip
    # The faulty engine breaks every option: each is refused, then asked again; a vehicle is
    # reported once even when it was both recommended and drivable.
    assert sorted(r["vehicle_id"] for r in answer["refused"]) == sorted([small, big])
    assert (answer["recommended"], answer["drivable"], answer["two_trips"]) == (None, None, None)


@pytest.mark.req("RP-01", "RP-02", "RP-03", "OP-07")
def test_a_faulty_engine_has_every_suggestion_refused(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    extra = {"line": {**small_list()["lines"][2], "id": "X1", "quantity": 1}}
    # The same database, behind an app whose engine breaks every added unit.
    faulty = TestClient(create_app(Settings(env=Environment.TEST, login_rate_per_min=1000),
                                   engine=engines[1], planner=FaultyPlanner()))  # fmt: skip
    found = faulty.post(f"/v1/plans/{plan['id']}/suggestions", headers=planner,
                        json={"item": extra}).json()  # fmt: skip
    assert (found["suggestions"], found["refused"] > 0) == ([], True)
    fits = faulty.post(f"/v1/plans/{plan['id']}/what-fits", headers=planner,
                       json={"items": [extra]}).json()  # fmt: skip
    assert fits == [{"item": "X1", "suggestion": None, "reason": "refused_by_validator"}]
    # RP-01: an added unit away from its suggested place is never stored, even as refused.
    added = faulty.post(f"/v1/plans/{plan['id']}/items", headers=planner, json={"item": extra})
    assert (added.status_code, added.json()["error"]["code"]) == (409, "conflict")
    # An engine whose result does not hold the suggested position: never shown as validated.
    unmoved = TestClient(create_app(Settings(env=Environment.TEST, login_rate_per_min=1000),
                                    engine=engines[1], planner=UnmovedPlanner()))  # fmt: skip
    found = unmoved.post(f"/v1/plans/{plan['id']}/suggestions", headers=planner,
                         json={"item": extra}).json()  # fmt: skip
    assert (found["suggestions"], found["refused"] > 0) == ([], True)
    added = unmoved.post(f"/v1/plans/{plan['id']}/items", headers=planner, json={"item": extra})
    assert added.status_code == 409


@pytest.mark.req("RP-01", "RP-02", "RP-03")
def test_one_more_item_is_suggested_added_and_checked(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    extra = {"line": {**small_list()["lines"][2], "id": "X1", "quantity": 1}}
    found = acme.client.post(f"/v1/plans/{plan['id']}/suggestions", headers=planner,
                             json={"item": extra, "limit": 2}).json()  # fmt: skip
    assert [s["rank"] for s in found["suggestions"]] == [1, 2]
    added = acme.client.post(f"/v1/plans/{plan['id']}/items", headers=planner,
                             json={"item": extra}).json()  # fmt: skip
    assert added["status"] == "validated"
    assert len(added["plan"]["placements"]) == len(plan["plan"]["placements"]) + 1
    # Nothing already loaded moves (RP-01): every earlier placement is kept as it was.
    before = {p["unit_id"]: p for p in plan["plan"]["placements"]}
    after = {p["unit_id"]: p for p in added["plan"]["placements"]}
    assert all(after[unit] == placement for unit, placement in before.items())
    fits = acme.client.post(f"/v1/plans/{plan['id']}/what-fits", headers=planner,
                            json={"items": [extra]}).json()  # fmt: skip
    assert fits[0]["suggestion"]["rank"] == 1
    huge = {"line": {**extra["line"], "id": "X2", "article": {
        **extra["line"]["article"], "shape": {"kind": "box", "size": {
            "length_cm": 2000, "width_cm": 200, "height_cm": 200}}}}}  # fmt: skip
    changes = acme.client.post(f"/v1/plans/{plan['id']}/minimal-changes", headers=planner,
                               json={"item": huge}).json()  # fmt: skip
    assert changes["proposals"] == []
    assert changes["refused"] == 0
    wrong = acme.client.post(f"/v1/plans/{plan['id']}/items", headers=planner,
                             json={"item": {"unit_id": "nope/1"}})  # fmt: skip
    assert wrong.status_code == 409


@pytest.mark.req("CF-04", "CF-05")
def test_the_free_spaces_of_a_plan_are_ranked_and_readable(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    found = acme.client.get(f"/v1/plans/{plan['id']}/free-spaces", headers=planner)
    assert found.status_code == 200
    spaces = found.json()
    assert spaces["total"] >= len(spaces["spaces"]) > 0
    assert [s["rank"] for s in spaces["spaces"]] == list(range(1, len(spaces["spaces"]) + 1))
    # Reachable from the doors first, by passes (CF-05).
    hops = [s["hops"] for s in spaces["spaces"]]
    assert hops == sorted(hops)
    for space in spaces["spaces"]:
        assert space["admissible_load_kg"] >= 0
        assert (space["load_area"] is None) == (space["admissible_load_kg"] == 0)
    # A driver may read them; another tenant may not see the plan at all.
    driver = acme.user("driver-1", "driver")
    assert acme.client.get(f"/v1/plans/{plan['id']}/free-spaces",
                           headers=driver).status_code == 200  # fmt: skip
    other = Tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert other.client.get(f"/v1/plans/{plan['id']}/free-spaces",
                            headers=stranger).status_code == 404  # fmt: skip


@pytest.mark.req("CA-07", "LI-06")
def test_a_changed_list_is_recomputed_keeping_what_still_holds(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    list_id = acme.load_list()
    plan = acme.compute(planner, acme.vehicle(), list_id).json()
    changed = small_list(quantities=(2, 3, 3))  # one unit less
    assert acme.client.put(f"/v1/load-lists/{list_id}", headers=planner,
                           json=changed).status_code == 200  # fmt: skip
    again = acme.client.post(f"/v1/plans/{plan['id']}/recompute", headers=planner, json={})
    assert again.status_code == 201, again.text
    body = again.json()
    assert (body["status"], len(body["plan"]["placements"])) == ("validated", 8)
    parameters = {p["name"]: p["value"] for p in body["plan"]["provenance"]["parameters"]}
    assert parameters["recomputations"] == "1"
    full = acme.client.post(f"/v1/plans/{plan['id']}/recompute", headers=planner,
                            json={"mode": "full"}).json()  # fmt: skip
    assert (full["status"], len(full["plan"]["placements"])) == ("validated", 8)


@pytest.mark.req("LO-02")
def test_rental_mode_recommends_a_validated_vehicle(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    small = acme.vehicle("Small", interior={**VEHICLE["interior"], "length_cm": 120})
    big = acme.vehicle("Big")
    answer = acme.client.post("/v1/rental", headers=planner, json={
        "load_list_id": acme.load_list(), "vehicle_ids": [small, big],
        "licences": ["C"]}).json()  # fmt: skip
    assert answer["recommended"]["vehicle_id"] == big
    assert [p["status"] for p in answer["recommended"]["plans"]] == ["validated"]
    assert answer["refused"] == []


@pytest.mark.req("CA-01")
def test_a_long_computation_answers_202_and_its_job_is_polled(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, plan_wait_s=0)
    planner = acme.user("planner-1", "planner")
    started = acme.compute(planner, acme.vehicle(), acme.load_list())
    assert started.status_code == 202
    job = poll(acme.client, planner, started.json()["id"])
    assert (job["state"], job["result"]["status"]) == ("done", "validated")
    other = Tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert other.client.get(f"/v1/plan-jobs/{job['id']}", headers=stranger).status_code == 404


@pytest.mark.req("SE-02", "SE-05")
def test_plans_follow_roles_sites_and_tenants(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    driver = acme.user("driver-1", "driver")
    assert acme.client.get(f"/v1/plans/{plan['id']}", headers=driver).status_code == 200
    assert acme.client.post(f"/v1/plans/{plan['id']}/recompute", headers=driver,
                            json={}).status_code == 403  # fmt: skip
    other = Tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert other.client.get(f"/v1/plans/{plan['id']}", headers=stranger).status_code == 404
    unknown = acme.client.post(
        "/v1/plans",
        headers=planner,
        json={"name": "x", "vehicle_id": str(uuid.uuid4()), "load_list_id": str(uuid.uuid4())},
    )
    assert unknown.status_code == 404
    rules = acme.client.post("/v1/plans", headers=planner, json={
        "name": "x", "vehicle_id": acme.vehicle("V2"), "load_list_id": acme.load_list(),
        "rule_sets": ["NOPE"]})  # fmt: skip
    assert rules.status_code == 422


def test_a_request_never_waits_longer_than_its_timeout_allows() -> None:
    from tlo_api.settings import SettingsError, load_settings

    with pytest.raises(SettingsError, match="plan_wait_s"):
        load_settings({"TLO_REQUEST_TIMEOUT_S": "10", "TLO_PLAN_WAIT_S": "10"})
    assert load_settings({"TLO_PLAN_WORKERS": "4"}).plan_workers == 4
    # Unset, the wait follows a short timeout instead of refusing to start.
    assert load_settings({"TLO_REQUEST_TIMEOUT_S": "6"}).plan_wait == 4.0
    # Below the web app's 15 s request timeout (P1.51).
    assert load_settings({}).plan_wait == 10.0


@pytest.mark.req("CA-06", "OP-07")
def test_a_plan_leaving_a_mandatory_unit_out_is_incomplete_not_validated(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    data = small_list()
    huge = copy.deepcopy(data["lines"][2])
    huge.update(id="HUGE", quantity=1, priority="mandatory")
    huge["article"]["shape"] = {"kind": "box", "size": {
        "length_cm": 2000, "width_cm": 200, "height_cm": 200}}  # fmt: skip
    data["lines"].append(huge)
    body = acme.compute(planner, acme.vehicle(), acme.load_list(data)).json()
    assert body["status"] == "incomplete"
    assert not [v for v in body["validation"] if v["severity"] == "error"]
    assert "mandatory_not_loaded" in {v["code"] for v in body["plan"]["violations"]}
    read = acme.client.get(f"/v1/plans/{body['id']}", headers=planner).json()
    assert read["status"] == "incomplete"


@pytest.mark.req("OP-07", "QL-02")
def test_a_stored_plan_changed_behind_the_api_is_read_as_refused(
    engines: tuple[Engine, Engine],
) -> None:
    from sqlalchemy import text
    from tlo_api.db.session import tenant_session

    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list()).json()
    with tenant_session(engines[1], acme.id, "test") as session:
        session.execute(text(
            "UPDATE plans SET data = jsonb_set(data, '{placements,1,position}', "
            "data->'placements'->0->'position') WHERE id = :id"), {"id": plan["id"]})  # fmt: skip
    read = acme.client.get(f"/v1/plans/{plan['id']}", headers=planner).json()
    assert read["status"] == "refused"
    assert "overlap" in {v["code"] for v in read["validation"]}
    assert plan["instructions"]["steps"]  # the stored plan was a loading instruction
    assert read["instructions"] is None  # a refused plan is none (CLAUDE.md 2.2)
    # What is left (CF-06): stated for the stored plan, never for the refused one.
    left = plan["indicators"]
    assert left["remaining_volume_cm3"] > 0
    assert left["remaining_weight_kg"] == pytest.approx(
        plan["figures"]["payload_kg"] - plan["figures"]["mass_kg"]
    )
    assert read["indicators"] is None
    # Nor are there free spaces to fill in it (CF-04).
    spaces = acme.client.get(f"/v1/plans/{plan['id']}/free-spaces", headers=planner)
    assert spaces.status_code == 409


@pytest.mark.req("CA-07", "OP-07")
def test_a_recomputation_uses_the_current_fleet_data(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    vehicle_id = acme.vehicle()
    plan = acme.compute(planner, vehicle_id, acme.load_list()).json()
    corrected = {**copy.deepcopy(VEHICLE), "name": "Truck (corrected)"}
    assert acme.client.put(f"/v1/vehicles/{vehicle_id}", headers=acme.admin,
                           json={"vehicle": corrected}).status_code == 204  # fmt: skip
    again = acme.client.post(f"/v1/plans/{plan['id']}/recompute", headers=planner, json={})
    assert again.json()["plan"]["vehicle"]["name"] == "Truck (corrected)"
    assert acme.client.post(f"/v1/vehicles/{vehicle_id}/archive",
                            headers=acme.admin).status_code == 204  # fmt: skip
    archived = acme.client.post(f"/v1/plans/{plan['id']}/recompute", headers=planner, json={})
    assert archived.status_code == 409


@pytest.mark.req("CA-01")
def test_a_failed_computation_is_reported_by_its_job(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=FailingPlanner(), plan_wait_s=0)
    planner = acme.user("planner-1", "planner")
    started = acme.compute(planner, acme.vehicle(), acme.load_list())
    assert started.status_code == 202
    job = poll(acme.client, planner, started.json()["id"])
    assert (job["state"], job["error"]["code"]) == ("failed", "internal_error")
    assert "engine bug" not in json.dumps(job)
    # Another account of the same tenant does not see the job.
    colleague = acme.user("planner-2", "planner")
    assert acme.client.get(f"/v1/plan-jobs/{job['id']}", headers=colleague).status_code == 404


@pytest.mark.req("CA-01")
def test_data_the_engine_refuses_give_a_conflict_not_a_server_error(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=RefusingPlanner())
    planner = acme.user("planner-1", "planner")
    refused = acme.compute(planner, acme.vehicle(), acme.load_list())
    assert refused.status_code == 409
    assert refused.json()["error"]["message"] == "the vehicle has no axle data"


@pytest.mark.req("TE-02", "FL-07")
def test_pinned_bulkheads_are_kept_or_refused_with_the_reason(
    engines: tuple[Engine, Engine],
) -> None:
    reefer = json.loads((ROOT / "tests" / "scenarios" / "multi-temperature.json")
                        .read_text("utf-8"))  # fmt: skip
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    response = acme.client.post("/v1/vehicles", headers=acme.admin,
                                json={"vehicle": reefer["vehicle"]})  # fmt: skip
    assert response.status_code == 201, response.text
    vehicle_id = str(response.json()["id"])
    list_id = acme.load_list(reefer["load_list"])

    def compute(vehicle: str, positions: list[float]) -> Any:
        return acme.client.post("/v1/plans", headers=planner, json={
            "name": "Pinned", "vehicle_id": vehicle, "load_list_id": list_id,
            "bulkhead_positions_cm": positions})  # fmt: skip

    created = compute(vehicle_id, [600])
    assert created.status_code == 201, created.text
    assert created.json()["plan"]["bulkhead_positions_cm"] == [600]
    # A full recomputation keeps the bulkhead the dispatcher has set.
    full = acme.client.post(f"/v1/plans/{created.json()['id']}/recompute", headers=planner,
                            json={"mode": "full"})  # fmt: skip
    assert full.status_code == 201, full.text
    assert full.json()["plan"]["bulkhead_positions_cm"] == [600]
    off_grid = compute(vehicle_id, [605])
    assert off_grid.status_code == 422
    assert off_grid.json()["error"]["message"] == (
        "bulkhead_positions_cm: bulkhead B1 at 605 cm is not one of its positions"
    )
    plain = compute(acme.vehicle(), [600])
    assert plain.status_code == 422
    assert "the vehicle has no movable bulkheads" in plain.json()["error"]["message"]
    assert compute(vehicle_id, []).status_code == 422  # leave the field out instead
    # The vehicle's rail changes afterwards: the pinned plan is a conflict, not a bad request.
    changed = copy.deepcopy(reefer["vehicle"])
    changed["multi_temperature"]["bulkheads"][0]["step_cm"] = 30
    changed["multi_temperature"]["bulkheads"][0]["max_x_cm"] = 1190
    assert acme.client.put(f"/v1/vehicles/{vehicle_id}", headers=acme.admin,
                           json={"vehicle": changed}).status_code == 204  # fmt: skip
    moved = acme.client.post(f"/v1/plans/{created.json()['id']}/recompute", headers=planner,
                             json={"mode": "full"})  # fmt: skip
    assert moved.status_code == 409
    assert moved.json()["error"]["message"] == (
        "the bulkheads pinned in this plan no longer fit the vehicle: "
        "bulkhead B1 at 600 cm is not one of its positions"
    )


# --- the job pool (no database) ----------------------------------------------------------------


def test_one_tenant_cannot_fill_the_job_queue() -> None:
    jobs = Jobs(workers=1, max_pending=8)
    release = threading.Event()
    a, b, owner = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    try:
        started = [jobs.submit(a, owner, release.wait) for _ in range(2)]
        with pytest.raises(ApiError) as refused:
            jobs.submit(a, owner, release.wait)
        assert (refused.value.status, refused.value.headers) == (503, {"Retry-After": "10"})
        other = jobs.submit(b, owner, release.wait)  # another tenant still gets a place
    finally:
        release.set()
    deadline = time.monotonic() + 10
    while any(jobs.state(t, owner, j) is None or jobs.state(t, owner, j)[0] is JobState.RUNNING
              for t, j in ((a, started[0]), (a, started[1]), (b, other))):  # fmt: skip
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert jobs.state(a, uuid.uuid4(), started[0]) is None  # another account
    assert jobs.state(b, owner, started[0]) is None  # another tenant
    jobs.shutdown()


def test_finished_jobs_are_not_kept_without_limit() -> None:
    jobs = Jobs(workers=1, max_pending=8, max_finished=2)
    tenant, owner = uuid.uuid4(), uuid.uuid4()
    ids = []
    for value in range(4):
        ids.append(jobs.submit(tenant, owner, lambda v=value: v))
        while jobs.state(tenant, owner, ids[-1])[0] is JobState.RUNNING:  # type: ignore[index]
            time.sleep(0.01)
    jobs.submit(tenant, owner, lambda: None)  # forgets the oldest finished ones
    assert jobs.state(tenant, owner, ids[0]) is None
    assert jobs.state(tenant, owner, ids[3]) == (JobState.DONE, 3, None)
    jobs.shutdown()
