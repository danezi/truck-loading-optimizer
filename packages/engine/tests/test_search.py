"""Tests for the multi-start ALNS improvement (plan step P1.19, ADR-0021)."""

from __future__ import annotations

import math
import random
import zlib
from collections import Counter
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, VAN, box, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import instances
from tlo_domain.load_list import Priority
from tlo_domain.plan import LoadPlan
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import EngineParameters, Objective, build_plan
from tlo_engine.search import OPERATORS, Candidate, SearchSpace, search

CRATE = {"type": "wooden_crate"}

#: A mixed van load where the constructive order leaves much space unused.
MIXED: list[dict[str, Any]] = [
    {"article": box((120, 80, 100), 200, packaging=CRATE), "quantity": 3},
    {"article": box((100, 60, 70), 80, packaging=CRATE), "quantity": 5},
    {"article": box((60, 40, 40), 15), "quantity": 12},
    {"article": box((150, 50, 40), 40, packaging=CRATE), "quantity": 4},
    {"article": box((80, 80, 120), 60, packaging=CRATE, orientation={"this_side_up": True}),
     "quantity": 3},
]  # fmt: skip


def run(lines: list[dict[str, Any]], vehicle: dict[str, Any] = VAN, stops: int = 0,
        tractor: dict[str, Any] | None = None, seed: int = 5,
        **settings_: Any) -> LoadPlan:  # fmt: skip
    clock = settings_.pop("clock", None)
    return build_plan(load_list(lines, stops), Vehicle.model_validate(vehicle), RULES, COMPAT,
                      ADR, seed=seed, tractor=Tractor.model_validate(tractor) if tractor else None,
                      parameters=EngineParameters(**settings_), clock=clock)  # fmt: skip


def objective_key(plan: LoadPlan, objective: Objective) -> tuple[float, ...]:
    """Mandatory units loaded, then the objective over each class in priority order."""
    units = [plan.unit(p.unit_id) for p in plan.placements]

    def gain(priority: Priority) -> float:
        chosen = [u for u in units if u.priority is priority]
        if objective is Objective.COUNT:
            return float(len(chosen))
        if objective is Objective.WEIGHT:
            return math.fsum(u.article.mass_band_kg[1] for u in chosen)
        if objective is Objective.VALUE:
            return math.fsum(u.value or 0.0 for u in chosen)
        return math.fsum(u.article.bounding_box().volume_cm3 for u in chosen)

    mandatory = sum(1 for u in units if u.priority is Priority.MANDATORY)
    return (float(mandatory), gain(Priority.MANDATORY), gain(Priority.DESIRED),
            gain(Priority.OPTIONAL))  # fmt: skip


def fill_rate(plan: LoadPlan) -> float:
    v = plan.vehicle.interior
    loaded = sum(plan.unit(p.unit_id).article.bounding_box().volume_cm3 for p in plan.placements)
    return loaded / (v.length_cm * v.width_cm * v.height_cm)


def recorded(plan: LoadPlan) -> dict[str, str]:
    return {p.name: p.value for p in plan.provenance.parameters}


# --- acceptance: never worse, deterministic ----------------------------------------------------


@pytest.mark.req("CA-01")
@pytest.mark.req("CA-04")
@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), seed=st.integers(0, 2**31),
       objective=st.sampled_from(list(Objective)))  # fmt: skip
def test_the_improved_plan_is_never_worse_than_the_constructive_one(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    seed: int,
    objective: Objective,
) -> None:
    lines, vehicle, stops, tractor = instance
    constructive = run(lines, vehicle, stops, tractor, seed, objective=objective)
    improved = run(lines, vehicle, stops, tractor, seed, objective=objective, starts=2,
                   iterations=4)  # fmt: skip
    assert objective_key(improved, objective) >= objective_key(constructive, objective)
    assert errors(improved) == []


@pytest.mark.req("OP-05")
def test_a_fixed_seed_and_iteration_budget_give_the_same_bytes() -> None:
    first = run(MIXED, starts=2, iterations=8)
    second = run(MIXED, starts=2, iterations=8)
    assert first.to_json() == second.to_json()


@pytest.mark.req("CA-01")
def test_the_search_fills_a_mixed_van_better_than_the_constructive_order() -> None:
    constructive = run(MIXED)
    improved = run(MIXED, starts=3, iterations=20)
    assert fill_rate(improved) > fill_rate(constructive)
    assert errors(improved) == []
    assert recorded(improved)["iterations_run"] == "20"
    assert recorded(improved)["starts_run"] == "3"


@pytest.mark.req("OP-05")
def test_a_run_stopped_by_the_clock_is_reproduced_by_its_recorded_budget() -> None:
    ticks = iter(range(10_000))

    def clock() -> float:
        return float(next(ticks))

    stopped = run(MIXED, starts=2, iterations=50, time_budget_s=6.5, clock=clock)
    done = recorded(stopped)
    assert int(done["iterations_run"]) < 50
    again = run(MIXED, starts=int(done["starts_run"]), iterations=int(done["iterations_run"]))
    assert [p.model_dump() for p in again.placements] == [
        p.model_dump() for p in stopped.placements
    ]


@pytest.mark.req("SA-06")
def test_the_search_never_loads_fewer_mandatory_units() -> None:
    lines = [{**line, "priority": "optional"} for line in MIXED[1:]]
    lines.insert(0, {**MIXED[0], "priority": "mandatory"})
    constructive = run(lines)
    improved = run(lines, starts=2, iterations=10)
    assert objective_key(improved, Objective.VOLUME) >= objective_key(constructive,
                                                                      Objective.VOLUME)  # fmt: skip
    assert not improved.has_errors


def test_without_search_the_plan_records_no_search_settings() -> None:
    names = set(recorded(run(MIXED[:1])))
    assert {"iterations", "starts", "iterations_run", "starts_run"}.isdisjoint(names)


# --- settings ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings_", "message"),
    [
        ({"starts": 0}, "starts"),
        ({"iterations": -1}, "iterations"),
        ({"iterations": 10**9}, "iterations"),
        ({"time_budget_s": 0.0}, "time budget"),
        ({"time_budget_s": math.inf}, "time budget"),
    ],
)
def test_bad_search_settings_are_refused(settings_: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        EngineParameters(**settings_)


def test_a_time_budget_needs_a_clock() -> None:
    with pytest.raises(ValueError, match="clock"):
        run(MIXED[:1], iterations=2, time_budget_s=1.0)


def test_the_time_budget_is_recorded() -> None:
    plan = run(MIXED[:1], iterations=2, time_budget_s=30.0, clock=lambda: 0.0)
    assert recorded(plan)["time_budget_s"] == "30.0"


# --- the search itself --------------------------------------------------------------------------

UNITS = [f"U{i}" for i in range(9)]


def seeded(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - reproducible test generator


SPACE = SearchSpace(
    stop_of={u: (1 if i < 4 else 2) for i, u in enumerate(UNITS)},
    rotations=dict.fromkeys(UNITS, (Rotation.PL_PW_PH, Rotation.MW_PL_PH)),
)


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**31), k=st.integers(0, len(OPERATORS) - 1))
def test_operators_keep_every_unit_in_its_class_and_stop_block(seed: int, k: int) -> None:
    initial = Candidate(orders=(tuple(UNITS[6:]) + tuple(UNITS[:2]), (), tuple(UNITS[2:6])))
    rng = seeded(seed)
    neighbour = OPERATORS[k][1](initial, SPACE, ["U7", "U3"], rng)
    if neighbour is None:
        return
    for before, after in zip(initial.orders, neighbour.orders, strict=True):
        assert Counter(before) == Counter(after)
        assert [SPACE.stop_of[u] for u in before] == [SPACE.stop_of[u] for u in after]
    for unit, rotation in neighbour.preferred:
        assert rotation in SPACE.rotations[unit]


def test_the_search_keeps_the_initial_candidate_unless_strictly_better() -> None:
    initial = Candidate(orders=(tuple(UNITS),))
    outcome = search(initial, lambda c: ((0.0,), []), SPACE, seeded(1), starts=3,
                     iterations=20)  # fmt: skip
    assert outcome.candidate == initial
    assert (outcome.starts_run, outcome.iterations_run) == (3, 20)


def test_the_search_finds_a_better_order_and_keeps_every_operator_alive() -> None:
    initial = Candidate(orders=(tuple(UNITS[:4]),))

    def evaluate(c: Candidate) -> tuple[tuple[float, ...], list[str]]:
        # Better the closer the order is to reversed.
        target = list(reversed(UNITS[:4]))
        return (float(sum(a == b for a, b in zip(c.orders[0], target, strict=True))),), []

    # Rotations do not matter to this score; without them every move changes the order.
    fixed = SearchSpace(stop_of=SPACE.stop_of, rotations={})
    outcome = search(initial, evaluate, fixed, seeded(3), starts=1, iterations=60)
    assert outcome.score == (4.0,)
    assert [n for n, _ in outcome.operator_weights] == [n for n, _ in OPERATORS]
    assert all(w >= 0.1 for _, w in outcome.operator_weights)


def test_the_search_refuses_bad_budgets() -> None:
    initial = Candidate(orders=(tuple(UNITS),))
    with pytest.raises(ValueError, match="starts"):
        search(initial, lambda c: ((0.0,), []), SPACE, seeded(1), starts=0, iterations=1)


@pytest.mark.req("CA-04")
@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**31), starts=st.integers(1, 4), iterations=st.integers(0, 60),
       salt=st.integers(0, 2**31))  # fmt: skip
def test_the_search_never_returns_a_worse_score_than_the_initial_candidate(
    seed: int, starts: int, iterations: int, salt: int
) -> None:
    initial = Candidate(orders=(tuple(UNITS[:4]), (), tuple(UNITS[4:])))

    def evaluate(c: Candidate) -> tuple[tuple[float, ...], list[str]]:
        # An arbitrary but fixed score per candidate: plateaus and dips everywhere.
        score = float(zlib.crc32(repr((c, salt)).encode()) % 7)
        left_out = [u for u in UNITS if zlib.crc32(repr((u, c)).encode()) % 3 == 0]
        return (score,), left_out

    outcome = search(initial, evaluate, SPACE, seeded(seed), starts=starts,
                     iterations=iterations)  # fmt: skip
    assert outcome.score >= evaluate(initial)[0]
    assert outcome.score == evaluate(outcome.candidate)[0]


def test_a_blocked_vehicle_records_that_no_search_ran() -> None:
    vehicle = {**VAN, "supports": [{k: v for k, v in s.items() if k != "tare_load_kg"}
                                    for s in VAN["supports"]]}  # fmt: skip
    plan = run(MIXED[:1], vehicle, starts=2, iterations=3)
    assert (recorded(plan)["starts_run"], recorded(plan)["iterations_run"]) == ("0", "0")
