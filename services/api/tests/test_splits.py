"""Tests for the split route (plan step P2.27; CA-03, LO-03, ADR-0057).

Acceptance criteria: a planner splits a list and opens each vehicle's plan; a split is never
shown as complete when a vehicle plan is refused, a mandatory unit is in no vehicle or the
engine's bookkeeping does not hold (an injected faulty engine).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Sequence
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import Engine
from test_plans import VEHICLE, Tenant, overlapping, poll, small_list
from tlo_api.planning import DEFAULT_RULE_SETS, Planner, rules_for
from tlo_api.splits import plan_name, split_problems
from tlo_domain.load_list import LoadList, OpeningSide, Stop
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Vehicle
from tlo_engine.fleet import FleetObjective, FleetSplit, FleetVehicle, KeepTogether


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


#: A short truck: the reference list does not fit one, so the split needs two.
SHORT = {"interior": {**VEHICLE["interior"], "length_cm": 300}}


class FaultyPlanner(Planner):
    """An engine whose split answer is changed by ``fault`` before the API sees it."""

    def __init__(self, fault: Callable[[FleetSplit], FleetSplit]) -> None:
        self.fault = fault

    def split(self, load_list: LoadList, fleet: Sequence[FleetVehicle], rules: RuleSet, *,
              seed: int, objective: FleetObjective | None, keep_together: KeepTogether,
              time_limit_s: float | None = None) -> FleetSplit:  # fmt: skip
        answer = super().split(load_list, fleet, rules, seed=seed, objective=objective,
                               keep_together=keep_together, time_limit_s=time_limit_s)  # fmt: skip
        return self.fault(answer)


def broken_plans(answer: FleetSplit) -> FleetSplit:
    """Vehicle plans that overlap: the validator must refuse every one."""
    loads = tuple(dataclasses.replace(x, plan=overlapping(x.plan)) for x in answer.loads)
    return dataclasses.replace(answer, loads=loads)


def losing(answer: FleetSplit) -> FleetSplit:
    """A unit lost in the bookkeeping and two lines mixed up."""
    first, *rest = answer.loads
    mixed = dataclasses.replace(first, source_unit_ids=tuple(reversed(first.source_unit_ids)))
    return dataclasses.replace(answer, loads=(mixed, *rest), unassigned=answer.unassigned[1:])


def miscounting(answer: FleetSplit) -> FleetSplit:
    """An incomplete split that claims no mandatory unit is left over."""
    return dataclasses.replace(answer, mandatory_unassigned=0)


def reordering(answer: FleetSplit) -> FleetSplit:
    """A vehicle list whose stops differ from the stored list's (another delivery order)."""
    first, *rest = answer.loads
    own = first.plan.load_list
    stops = [*own.stops, Stop(id="ghost", sequence=len(own.stops) + 1)]
    plan = first.plan.model_copy(update={"load_list": own.model_copy(update={"stops": stops})})
    return dataclasses.replace(answer, loads=(dataclasses.replace(first, plan=plan), *rest))


def widening(answer: FleetSplit) -> FleetSplit:
    """A vehicle list that opens every side, wider than the stored list (ADR-0067)."""
    first, *rest = answer.loads
    own = first.plan.load_list.model_copy(update={"loading_openings": tuple(OpeningSide)})
    plan = first.plan.model_copy(update={"load_list": own})
    return dataclasses.replace(answer, loads=(dataclasses.replace(first, plan=plan), *rest))


def reaching(answer: FleetSplit) -> FleetSplit:
    """A vehicle list that assumes a longer fork reach than the stored list (ADR-0068)."""
    first, *rest = answer.loads
    own = first.plan.load_list.model_copy(update={"fork_side_reach_cm": 300.0})
    plan = first.plan.model_copy(update={"load_list": own})
    return dataclasses.replace(answer, loads=(dataclasses.replace(first, plan=plan), *rest))


def ask(tenant: Tenant, headers: dict[str, str], list_id: str, vehicles: list[dict[str, Any]],
        **extra: Any) -> Any:  # fmt: skip
    body = {"name": "Monday round", "load_list_id": list_id, "vehicles": vehicles, **extra}
    return tenant.client.post("/v1/splits", headers=headers, json=body)


def plan_count(tenant: Tenant, headers: dict[str, str]) -> int:
    return len(tenant.client.get("/v1/plans", headers=headers).json())


@pytest.mark.req("CA-03", "LO-03")
def test_a_planner_splits_a_list_and_opens_each_vehicles_plan(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    first, second = acme.vehicle("Short 1", **SHORT), acme.vehicle("Short 2", **SHORT)
    answer = ask(acme, planner, acme.load_list(),
                 [{"vehicle_id": first}, {"vehicle_id": second}])  # fmt: skip
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["status"] == "validated"
    assert body["objective"] == "vehicle_count"
    assert body["problems"] == []
    assert body["unassigned"] == []
    assert len(body["vehicles"]) == 2
    loaded = 0
    for vehicle in body["vehicles"]:
        assert vehicle["status"] == "validated"
        opened = acme.client.get(f"/v1/plans/{vehicle['plan_id']}", headers=planner)
        assert opened.status_code == 200
        plan = opened.json()
        assert plan["status"] == "validated"
        assert plan["plan"]["name"].startswith("Monday round - Short")
        loaded += vehicle["figures"]["units_loaded"]
    assert loaded == 9


@pytest.mark.req("CA-03")
def test_a_split_leaving_mandatory_units_out_is_incomplete(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    body = ask(acme, planner, acme.load_list(),
               [{"vehicle_id": acme.vehicle("Short", **SHORT)}]).json()  # fmt: skip
    assert body["status"] == "incomplete"
    assert body["mandatory_unassigned"] > 0
    assert {u["reason"] for u in body["unassigned"]} == {"fleet_exhausted"}
    assert all(u["designation"] for u in body["unassigned"])


@pytest.mark.req("CA-03")
def test_the_cost_objective_takes_the_cheaper_vehicle(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    dear, cheap = acme.vehicle("Dear"), acme.vehicle("Cheap")
    offered = [{"vehicle_id": dear, "cost": 300}, {"vehicle_id": cheap, "cost": 200}]
    body = ask(acme, planner, acme.load_list(small_list(quantities=(1, 1, 1))), offered).json()
    assert body["objective"] == "cost"
    assert [v["vehicle_id"] for v in body["vehicles"]] == [cheap]
    assert body["total_cost"] == 200


def test_the_request_is_checked_at_the_boundary(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    truck, list_id = acme.vehicle(), acme.load_list()
    twice = ask(acme, planner, list_id, [{"vehicle_id": truck}, {"vehicle_id": truck}])
    assert twice.status_code == 422
    other = acme.vehicle("Other")
    partial = ask(acme, planner, list_id, [{"vehicle_id": truck, "cost": 10},
                                           {"vehicle_id": other}])  # fmt: skip
    assert partial.status_code == 422
    no_cost = ask(acme, planner, list_id, [{"vehicle_id": truck}], objective="cost")
    assert no_cost.status_code == 422
    assert ask(acme, planner, list_id, []).status_code == 422
    negative = ask(acme, planner, list_id, [{"vehicle_id": truck, "cost": -1}])
    assert negative.status_code == 422


@pytest.mark.req("SE-02")
def test_only_planners_split_and_only_their_tenants_vehicles(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    loader = acme.user("loader-1", "loader")
    truck, list_id = acme.vehicle(), acme.load_list()
    assert ask(acme, loader, list_id, [{"vehicle_id": truck}]).status_code == 403
    other = Tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert ask(other, stranger, other.load_list(), [{"vehicle_id": truck}]).status_code == 404


@pytest.mark.req("OP-07", "CA-03")
def test_a_faulty_engine_never_gets_a_split_shown_as_valid(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=FaultyPlanner(broken_plans))
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    body = ask(acme, planner, acme.load_list(),
               [{"vehicle_id": acme.vehicle("A", **SHORT)},
                {"vehicle_id": acme.vehicle("B", **SHORT)}]).json()  # fmt: skip
    # Every plan is checked before any is stored: a refused plan stores nothing.
    assert body["status"] == "refused"
    assert body["problems"] == ["vehicle_plan_refused"]
    assert body["vehicles"] == []
    assert plan_count(acme, planner) == before


@pytest.mark.req("OP-07", "CA-03")
def test_lost_or_mixed_up_units_store_nothing_and_refuse_the_split(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=FaultyPlanner(losing))
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    body = ask(acme, planner, acme.load_list(),
               [{"vehicle_id": acme.vehicle("A", **SHORT)}]).json()  # fmt: skip
    assert body["status"] == "refused"
    assert {"unit_identity", "unit_partition"} <= set(body["problems"])
    # Nothing of an answer that failed its check is passed on.
    assert (body["vehicles"], body["unassigned"], body["splits"]) == ([], [], [])
    assert plan_count(acme, planner) == before


@pytest.mark.req("OP-07", "CA-03")
@pytest.mark.parametrize(("fault", "code"), [(miscounting, "mandatory_count"),
                                             (reordering, "vehicle_list_changed"),
                                             (widening, "vehicle_list_changed"),
                                             (reaching, "vehicle_list_changed")])  # fmt: skip
def test_a_miscounted_or_reordered_split_is_refused(
    engines: tuple[Engine, Engine], fault: Callable[[FleetSplit], FleetSplit], code: str
) -> None:
    acme = Tenant(engines, planner=FaultyPlanner(fault))
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    body = ask(acme, planner, acme.load_list(),
               [{"vehicle_id": acme.vehicle("A", **SHORT)}]).json()  # fmt: skip
    assert body["status"] == "refused"
    assert code in body["problems"]
    assert plan_count(acme, planner) == before


@pytest.mark.req("CA-03")
def test_a_long_split_answers_202_and_its_job_is_polled(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, plan_wait_s=0)
    planner = acme.user("planner-1", "planner")
    started = ask(acme, planner, acme.load_list(), [{"vehicle_id": acme.vehicle()}])
    assert started.status_code == 202
    job = poll(acme.client, planner, started.json()["id"])
    assert (job["state"], job["result"]["status"]) == ("done", "validated")


def test_plan_names_fit_the_label_length() -> None:
    assert plan_name("Round", "Van") == "Round - Van"
    assert len(plan_name("r" * 120, "Van")) == 120
    assert plan_name("Round", "v" * 120) == "v" * 120


# -- the bookkeeping check on its own (no database) ---------------------------------------------


def pure_split() -> tuple[LoadList, FleetSplit, dict[str, Any]]:
    """A real two-vehicle split of the reference list and the records it was offered."""
    load_list = LoadList.model_validate(small_list())
    short = Vehicle.model_validate({**VEHICLE, **SHORT})
    fleet = [FleetVehicle("a", short), FleetVehicle("b", short)]
    answer = Planner().split(load_list, fleet, rules_for(DEFAULT_RULE_SETS), seed=0, objective=None,
                             keep_together=KeepTogether.STOP_AND_GROUP)  # fmt: skip
    # split_problems only reads the stored vehicle of a record.
    offered = {"a": SimpleNamespace(vehicle=short), "b": SimpleNamespace(vehicle=short)}
    return load_list, answer, offered


def first_load_changed(answer: FleetSplit, **change: Any) -> FleetSplit:
    first, *rest = answer.loads
    return dataclasses.replace(answer, loads=(dataclasses.replace(first, **change), *rest))


@pytest.mark.req("OP-07", "CA-03")
def test_each_bookkeeping_fault_has_its_own_code() -> None:
    load_list, answer, offered = pure_split()
    assert len(answer.loads) == 2
    assert split_problems(load_list, answer, offered) == []
    first, second = answer.loads
    twice = dataclasses.replace(answer, loads=(first, dataclasses.replace(second, fleet_id="a")))
    assert "vehicle_used_twice" in split_problems(load_list, twice, offered)
    stranger = first_load_changed(answer, fleet_id="z")
    assert "vehicle_not_offered" in split_problems(load_list, stranger, offered)
    dropped = first_load_changed(
        answer,
        plan=first.plan.model_copy(update={"excluded_lines": (first.plan.load_list.lines[0].id,)}),
    )
    assert "vehicle_plan_incomplete" in split_problems(load_list, dropped, offered)
    shorter = first_load_changed(answer, source_unit_ids=first.source_unit_ids[1:])
    assert {"vehicle_plan_incomplete", "unit_partition"} <= set(
        split_problems(load_list, shorter, offered)
    )
