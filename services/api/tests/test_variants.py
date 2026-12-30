"""Tests for the plan variants route (plan step P2.28; CA-05, LO-03, ADR-0058).

Acceptance criteria: each variant passes the validator; the comparison shows the same indicators
for all variants. A variant the validator refuses is never shown as an option and stores
nothing, while the other variants are still stored.
"""

from __future__ import annotations

import dataclasses
import json
import time
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from sqlalchemy import Engine
from test_plans import ROOT, VEHICLE, RefusingPlanner, Tenant, overlapping, poll
from tlo_api.planning import Planner
from tlo_api.variants import VariantFiguresOut
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters
from tlo_engine.construct import Builder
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

#: The common indicators every computed variant must carry.
FIELDS = set(VariantFiguresOut.model_fields)


class WallBreakingPlanner(Planner):
    """An engine whose walls plans overlap: only the fast-loading variant must be refused."""

    def build(self, load_list: LoadList, vehicle: Vehicle, rules: RuleSet, *, seed: int,
              tractor: Tractor | None, parameters: EngineParameters, name: str,
              bulkhead_positions_cm: tuple[float, ...] | None = None) -> LoadPlan:  # fmt: skip
        plan = super().build(load_list, vehicle, rules, seed=seed, tractor=tractor,
                             parameters=parameters, name=name,
                             bulkhead_positions_cm=bulkhead_positions_cm)  # fmt: skip
        return overlapping(plan) if parameters.builder is Builder.WALLS else plan


class WallRefusingPlanner(Planner):
    """An engine that refuses the data for the walls builder only."""

    def build(self, load_list: LoadList, vehicle: Vehicle, rules: RuleSet, *, seed: int,
              tractor: Tractor | None, parameters: EngineParameters, name: str,
              bulkhead_positions_cm: tuple[float, ...] | None = None) -> LoadPlan:  # fmt: skip
        if parameters.builder is Builder.WALLS:
            raise ValueError("the walls builder cannot use this list")
        return super().build(load_list, vehicle, rules, seed=seed, tractor=tractor,
                             parameters=parameters, name=name,
                             bulkhead_positions_cm=bulkhead_positions_cm)  # fmt: skip


class ExtraTruckPlanner(Planner):
    """An engine whose split puts the load on the extra one of two identical trucks."""

    extra = ""

    def split(self, load_list: LoadList, fleet: Sequence[FleetVehicle], rules: RuleSet, *,
              seed: int, objective: FleetObjective | None, keep_together: KeepTogether,
              time_limit_s: float | None = None) -> FleetSplit:  # fmt: skip
        answer = super().split(load_list, fleet, rules, seed=seed, objective=objective,
                               keep_together=keep_together, time_limit_s=time_limit_s)  # fmt: skip
        loads = tuple(dataclasses.replace(x, fleet_id=self.extra) for x in answer.loads)
        return dataclasses.replace(answer, loads=loads)


class SlowPlanner(Planner):
    """An engine that takes longer than the whole time limit for its first plan."""

    def build(self, *args: Any, **kwargs: Any) -> LoadPlan:
        time.sleep(1.2)
        return super().build(*args, **kwargs)


class LosingSplitPlanner(Planner):
    """An engine whose split mixes up two lines in the bookkeeping."""

    def split(self, load_list: LoadList, fleet: Sequence[FleetVehicle], rules: RuleSet, *,
              seed: int, objective: FleetObjective | None, keep_together: KeepTogether,
              time_limit_s: float | None = None) -> FleetSplit:  # fmt: skip
        answer = super().split(load_list, fleet, rules, seed=seed, objective=objective,
                               keep_together=keep_together, time_limit_s=time_limit_s)  # fmt: skip
        first, *rest = answer.loads
        mixed = dataclasses.replace(first, source_unit_ids=tuple(reversed(first.source_unit_ids)))
        return dataclasses.replace(answer, loads=(mixed, *rest))


def ask(tenant: Tenant, headers: dict[str, str], list_id: str, vehicle_id: str,
        **extra: Any) -> Any:  # fmt: skip
    body = {"name": "Monday", "load_list_id": list_id, "vehicle_id": vehicle_id, **extra}
    return tenant.client.post("/v1/variants", headers=headers, json=body)


def plan_count(tenant: Tenant, headers: dict[str, str]) -> int:
    return len(tenant.client.get("/v1/plans", headers=headers).json())


def by_kind(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {v["kind"]: v for v in body["variants"]}


@pytest.mark.req("CA-05", "LO-03")
def test_every_variant_passes_the_validator_with_the_same_indicators(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    main, extra = acme.vehicle("Short 1", **SHORT), acme.vehicle("Short 2", **SHORT)
    answer = ask(acme, planner, acme.load_list(), main, extra_vehicle_ids=[extra])
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert [v["kind"] for v in body["variants"]] == ["max_fill", "fast_loading",
                                                     "fewest_vehicles"]  # fmt: skip
    assert body["skipped"] == []
    for variant in body["variants"]:
        assert variant["status"] != "refused"
        assert variant["problems"] == []
        assert set(variant["figures"]) == FIELDS
        figures = variant["figures"]
        assert figures["units_total"] == 9
        assert figures["units_loaded"] + sum(i["pieces"] for i in variant["left_over"]) == 9
        assert figures["vehicles_used"] == len(variant["plans"]) >= 1
        assert 0 < figures["volume_share"] <= 1
        assert 0 < figures["floor_share"] <= 1
        assert 1 <= figures["handling_runs"] <= figures["units_loaded"]
        for plan in variant["plans"]:
            # Each stored plan opens like any other, with the validator's verdict.
            opened = acme.client.get(f"/v1/plans/{plan['plan_id']}", headers=planner).json()
            assert opened["status"] == plan["status"] != "refused"
            assert opened["outdated"] is False
    variants = by_kind(body)
    assert variants["fewest_vehicles"]["figures"]["vehicles_used"] == 2
    assert variants["fewest_vehicles"]["status"] == "validated"
    assert variants["fewest_vehicles"]["figures"]["mandatory_left"] == 0
    # One short truck cannot take everything: the single-vehicle variants leave units over.
    assert variants["max_fill"]["status"] == "incomplete"
    assert variants["max_fill"]["left_over"]
    names = {p["name"] for p in acme.client.get("/v1/plans", headers=planner).json()}
    assert "Monday - max fill" in names


@pytest.mark.req("CA-05")
def test_fewest_vehicles_needs_a_second_vehicle(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    body = ask(acme, planner, acme.load_list(), acme.vehicle()).json()
    assert body["skipped"] == [{"kind": "fewest_vehicles", "reason": "needs_two_vehicles"}]
    assert [v["kind"] for v in body["variants"]] == ["max_fill", "fast_loading"]
    for variant in body["variants"]:
        assert variant["status"] == "validated"
        assert {p.get("name") for p in variant["parameters"]} >= {"builder", "objective"}


@pytest.mark.req("CA-05")
def test_identical_variants_are_stored_once(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    # The split opens the larger truck first, then moves the load to the smaller one that still
    # takes everything: the main truck, planned with the settings of max fill.
    larger = {
        "interior": {**VEHICLE["interior"], "length_cm": VEHICLE["interior"]["length_cm"] + 100}
    }
    main, extra = acme.vehicle("Main"), acme.vehicle("Larger", **larger)
    body = ask(acme, planner, acme.load_list(), main, extra_vehicle_ids=[extra]).json()
    variants = by_kind(body)
    fewest = variants["fewest_vehicles"]
    assert fewest["same_as"] == "max_fill"
    assert variants["max_fill"]["same_as"] is None
    assert [p["plan_id"] for p in fewest["plans"]] == [
        p["plan_id"] for p in variants["max_fill"]["plans"]
    ]
    stored = {p["plan_id"] for v in body["variants"] for p in v["plans"]}
    assert plan_count(acme, planner) == before + len(stored)


@pytest.mark.req("OP-07", "CA-05")
def test_a_refused_variant_stores_nothing_and_the_others_are_kept(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=WallBreakingPlanner())
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    body = ask(acme, planner, acme.load_list(), acme.vehicle()).json()
    variants = by_kind(body)
    refused = variants["fast_loading"]
    assert refused["status"] == "refused"
    assert refused["problems"] == ["plan_refused"]
    # Nothing of a refused variant is passed on.
    assert (refused["plans"], refused["figures"], refused["left_over"]) == ([], None, [])
    assert variants["max_fill"]["status"] == "validated"
    assert plan_count(acme, planner) == before + 1


@pytest.mark.req("OP-07", "CA-05")
def test_a_split_failing_its_bookkeeping_refuses_the_whole_variant(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=LosingSplitPlanner())
    planner = acme.user("planner-1", "planner")
    main, extra = acme.vehicle("A", **SHORT), acme.vehicle("B", **SHORT)
    body = ask(acme, planner, acme.load_list(), main, extra_vehicle_ids=[extra]).json()
    fewest = by_kind(body)["fewest_vehicles"]
    assert fewest["status"] == "refused"
    assert fewest["problems"] == ["unit_identity"]
    assert fewest["plans"] == []


@pytest.mark.req("CA-05")
def test_the_time_limit_skips_the_variants_not_started(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=SlowPlanner(), plan_split_limit_s=1)
    planner = acme.user("planner-1", "planner")
    main, extra = acme.vehicle("A"), acme.vehicle("B")
    body = ask(acme, planner, acme.load_list(), main, extra_vehicle_ids=[extra]).json()
    assert [v["kind"] for v in body["variants"]] == ["max_fill"]
    assert body["skipped"] == [{"kind": "fast_loading", "reason": "time_limit"},
                               {"kind": "fewest_vehicles", "reason": "time_limit"}]  # fmt: skip


@pytest.mark.req("CA-05")
def test_the_same_request_gives_the_same_variant_plans(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    truck, list_id = acme.vehicle(), acme.load_list()

    def plans() -> list[str]:
        body = ask(acme, planner, list_id, truck, seed=7).json()
        out = []
        for variant in body["variants"]:
            for plan in variant["plans"]:
                opened = acme.client.get(f"/v1/plans/{plan['plan_id']}", headers=planner).json()
                # The whole stored plan, provenance included, compared as canonical JSON.
                out.append(json.dumps(opened["plan"], sort_keys=True))
        return out

    assert plans() == plans()


@pytest.mark.req("CA-05")
def test_a_repeated_idempotency_key_replays_the_first_comparison(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    truck, list_id = acme.vehicle(), acme.load_list()
    headers = {**planner, "Idempotency-Key": "compare-monday"}
    first = ask(acme, headers, list_id, truck)
    count = plan_count(acme, planner)
    again = ask(acme, headers, list_id, truck)
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json() == first.json()
    assert plan_count(acme, planner) == count


@pytest.mark.req("CA-05", "LO-03")
@pytest.mark.parametrize("scenario", ["truck-7t5-mixed", "van-parcels", "multi-stop"])
def test_every_variant_of_a_golden_scenario_passes_the_validator(
    engines: tuple[Engine, Engine], scenario: str
) -> None:
    data = json.loads((ROOT / "tests" / "scenarios" / f"{scenario}.json").read_text("utf-8"))
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    vehicle = {k: v for k, v in data["vehicle"].items() if k != "name"}
    main = acme.vehicle("Main", **vehicle)
    extra = acme.vehicle("Extra", **vehicle)
    body = ask(acme, planner, acme.load_list(data["load_list"]), main,
               extra_vehicle_ids=[extra]).json()  # fmt: skip
    assert [v["kind"] for v in body["variants"]] == ["max_fill", "fast_loading",
                                                     "fewest_vehicles"]  # fmt: skip
    for variant in body["variants"]:
        assert variant["status"] != "refused", (scenario, variant["kind"], variant["problems"])
        assert set(variant["figures"]) == FIELDS
        for plan in variant["plans"]:
            opened = acme.client.get(f"/v1/plans/{plan['plan_id']}", headers=planner).json()
            errors = [v for v in opened["validation"] if v["severity"] == "error"]
            assert opened["status"] != "refused"
            assert all(v["code"] == "mandatory_not_loaded" for v in errors), errors


@pytest.mark.req("CA-05")
def test_identical_trucks_keep_their_own_plans(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=ExtraTruckPlanner())
    planner = acme.user("planner-1", "planner")
    main, extra = acme.vehicle(), acme.vehicle()
    ExtraTruckPlanner.extra = extra
    body = ask(acme, planner, acme.load_list(), main, extra_vehicle_ids=[extra]).json()
    variants = by_kind(body)
    fewest = variants["fewest_vehicles"]
    # The same placements on the other truck are another plan: never shown under a wrong truck.
    assert fewest["status"] == "validated"
    assert fewest["same_as"] is None
    assert [p["vehicle_id"] for p in fewest["plans"]] == [extra]
    assert fewest["plans"][0]["plan_id"] != variants["max_fill"]["plans"][0]["plan_id"]


@pytest.mark.req("CA-05")
def test_an_engine_refusing_one_variant_refuses_only_that_one(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, planner=WallRefusingPlanner())
    planner = acme.user("planner-1", "planner")
    body = ask(acme, planner, acme.load_list(), acme.vehicle()).json()
    variants = by_kind(body)
    assert variants["fast_loading"]["problems"] == ["engine_refused"]
    assert variants["max_fill"]["status"] == "validated"


def test_an_engine_refusing_every_variant_answers_409(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines, planner=RefusingPlanner())
    planner = acme.user("planner-1", "planner")
    before = plan_count(acme, planner)
    answer = ask(acme, planner, acme.load_list(), acme.vehicle())
    assert answer.status_code == 409
    assert plan_count(acme, planner) == before


@pytest.mark.req("CA-05")
def test_the_request_is_checked_at_the_boundary(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    planner = acme.user("planner-1", "planner")
    truck, list_id = acme.vehicle(), acme.load_list()
    assert ask(acme, planner, list_id, truck, extra_vehicle_ids=[truck]).status_code == 422
    other = acme.vehicle("Other")
    twice = ask(acme, planner, list_id, truck, extra_vehicle_ids=[other, other])
    assert twice.status_code == 422
    assert ask(acme, planner, list_id, truck, unknown=1).status_code == 422
    assert ask(acme, planner, list_id, truck, search_iterations=-1).status_code == 422


@pytest.mark.req("SE-02")
def test_only_planners_compare_and_only_their_tenants_vehicles(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines)
    loader = acme.user("loader-1", "loader")
    truck, list_id = acme.vehicle(), acme.load_list()
    assert ask(acme, loader, list_id, truck).status_code == 403
    other = Tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert ask(other, stranger, other.load_list(), truck).status_code == 404
    mine = other.vehicle()
    assert ask(other, stranger, other.load_list(), mine,
               extra_vehicle_ids=[truck]).status_code == 404  # fmt: skip


@pytest.mark.req("CA-05")
def test_a_long_comparison_answers_202_and_its_job_is_polled(
    engines: tuple[Engine, Engine],
) -> None:
    acme = Tenant(engines, plan_wait_s=0)
    planner = acme.user("planner-1", "planner")
    started = ask(acme, planner, acme.load_list(), acme.vehicle())
    assert started.status_code == 202
    job = poll(acme.client, planner, started.json()["id"])
    assert job["state"] == "done"
    assert [v["kind"] for v in job["result"]["variants"]] == ["max_fill", "fast_loading"]
