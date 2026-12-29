"""Tests for the recalculation after a change of the load list (CA-07, LI-06, OP-03; ADR-0030)."""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, VAN, box, build, errors, load_list
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st
from test_construct import instances
from tlo_domain.load_list import LoadList
from tlo_domain.plan import ExcludedLine, LoadPlan, Severity, Violation, ViolationCode
from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.construct import ENGINE_VERSION
from tlo_engine.recompute import RECOMPUTE_PARAMETER, recompute

LINES: list[dict[str, Any]] = [
    {"article": box((120, 80, 100), 120), "quantity": 4},
    {"article": box((60, 40, 40), 15), "quantity": 10},
    {"article": box((50, 50, 50), 30), "quantity": 3},
]


def placements(plan: LoadPlan) -> dict[str, tuple[object, ...]]:
    return {p.unit_id: (p.position, p.rotation) for p in plan.placements}


def parameter(plan: LoadPlan, name: str) -> str | None:
    return next((p.value for p in plan.provenance.parameters if p.name == name), None)


def with_quantities(lines: list[dict[str, Any]], *quantities: int) -> list[dict[str, Any]]:
    return [{**line, "quantity": q} for line, q in zip(lines, quantities, strict=True) if q]


@pytest.mark.req("CA-07", "LI-06")
def test_an_unchanged_list_keeps_every_placement() -> None:
    plan = build(LINES)
    again = recompute(plan, plan.load_list, RULES, COMPAT, ADR)
    assert placements(again) == placements(plan)
    assert [p.unit_id for p in again.loading_sequence()] == [
        p.unit_id for p in plan.loading_sequence()]  # fmt: skip
    assert parameter(again, RECOMPUTE_PARAMETER) == "1"
    assert parameter(recompute(again, again.load_list, RULES, COMPAT, ADR),
                     RECOMPUTE_PARAMETER) == "2"  # fmt: skip
    assert errors(again) == []


@pytest.mark.req("CA-07", "LI-06")
def test_a_removed_unit_leaves_the_others_where_they_were() -> None:
    plan = build(LINES)
    changed = load_list(with_quantities(LINES, 4, 9, 3))
    again = recompute(plan, changed, RULES, COMPAT, ADR)
    assert "L1/10" not in placements(again)
    kept = {u: p for u, p in placements(plan).items() if u != "L1/10"}
    # A unit that rested only on the removed one may move; every other one stays.
    moved = {u for u, p in kept.items() if placements(again).get(u) != p}
    assert len(moved) <= 1
    assert len(again.placements) == len(plan.placements) - 1
    assert errors(again) == []


@pytest.mark.req("CA-07", "LI-06")
def test_an_added_or_changed_unit_is_placed_and_checked() -> None:
    plan = build(LINES)
    heavier = [*LINES[:2], {**LINES[2], "article": box((50, 50, 50), 45)}]
    changed = load_list([*with_quantities(heavier, 4, 11, 3)])
    again = recompute(plan, changed, RULES, COMPAT, ADR)
    assert {"L1/11", "L2/1", "L2/2", "L2/3"} <= set(placements(again))
    # Units of the changed line are placed again, the unchanged ones keep their places.
    assert all(placements(again)[u] == placements(plan)[u] for u in placements(plan)
               if u.startswith("L0/"))  # fmt: skip
    assert errors(again) == []


def test_without_axle_data_the_recalculation_is_refused() -> None:
    van = {**VAN, "supports": [{k: v for k, v in s.items() if k != "tare_load_kg"}
                               for s in VAN["supports"]]}  # fmt: skip
    plan = build(LINES[:1], van)
    with pytest.raises(ValueError, match="axle"):
        recompute(plan, plan.load_list, RULES, COMPAT, ADR)


def test_lines_removed_from_the_list_lose_their_notices_and_excluded_lines_stay() -> None:
    plan = build(LINES)
    changed = LoadList.model_validate({"name": "l", "lines": [
        {"id": "L0", **LINES[0]}]})  # fmt: skip
    again = recompute(plan, changed, RULES, COMPAT, ADR)
    assert {p.unit_id.split("/")[0] for p in again.placements} == {"L0"}
    assert all(set(v.line_ids) <= {"L0"} for v in again.violations)
    assert again.excluded_lines == plan.excluded_lines


@pytest.mark.req("CA-07", "QL-02")
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), data=st.data())
def test_every_recalculated_plan_passes_the_validator(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    data: st.DataObject,
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, tractor=tractor)
    assume(errors(plan) == [])
    quantities = [data.draw(st.integers(0, line["quantity"] + 1)) for line in lines]
    assume(any(quantities))
    # Line identifiers stay those of the original list; emptied lines are dropped. A line may
    # also get heavier or lighter, or another priority, so that kept units are re-checked
    # (axle fallback, supports that changed) and the class order is exercised.
    original = plan.load_list.model_dump()
    changed = []
    for line, q in zip(original["lines"], quantities, strict=True):
        if q == 0:
            continue
        factor = data.draw(st.sampled_from([1.0, 1.0, 0.5, 2.0]))
        article = {
            **line["article"],
            "gross_mass_kg": round(line["article"]["gross_mass_kg"] * factor, 1),
        }
        # An estimated mass scales as a whole: the low estimate stays at or below the high one.
        if line["article"].get("mass_low_kg") is not None:
            article["mass_low_kg"] = min(
                round(line["article"]["mass_low_kg"] * factor, 1), article["gross_mass_kg"]
            )
        priority = data.draw(st.sampled_from([line["priority"], "mandatory", "optional"]))
        changed.append({**line, "quantity": q, "article": article, "priority": priority})
    kept = LoadList.model_validate({**original, "lines": changed})
    try:
        AxleModel(plan.vehicle, plan.tractor, RULES)
    except NotComputableError:
        assume(False)  # no axle data: refused like a new computation (tested above)
    again = recompute(plan, kept, RULES, COMPAT, ADR)
    assert errors(again) == []
    units = {u.id for u in kept.expand()}
    assert {p.unit_id for p in again.placements} | {u.unit_id for u in again.unplaced} == units


@pytest.mark.req("CA-07")
def test_recalculation_is_deterministic_and_idempotent() -> None:
    plan = build(LINES)
    changed = load_list(with_quantities(LINES, 3, 10, 3))
    first = recompute(plan, changed, RULES, COMPAT, ADR)
    assert first.model_dump_json() == recompute(plan, changed, RULES, COMPAT, ADR).model_dump_json()
    again = recompute(first, first.load_list, RULES, COMPAT, ADR)
    assert placements(again) == placements(first)


@pytest.mark.req("CA-07", "LI-06")
def test_a_new_mandatory_unit_takes_the_place_of_kept_optional_ones() -> None:
    # Four optional crates fill the van's length; a fifth, mandatory one is added (spec 6.1).
    # Two people carry each one: 155 cm wide, it leaves them a lane of 170 cm (ADR-0068).
    crate = box((100, 155, 120), 50, orientation={"this_side_up": True})
    plan = build([{"article": crate, "quantity": 4, "priority": "optional"}], VAN)
    assert len(plan.placements) == 4
    changed = load_list([{"article": crate, "quantity": 4, "priority": "optional"},
                         {"article": crate, "quantity": 1, "priority": "mandatory"}])  # fmt: skip
    again = recompute(plan, changed, RULES, COMPAT, ADR)
    assert "L1/1" in placements(again)
    assert ViolationCode.MANDATORY_NOT_LOADED not in {v.code for v in again.violations}
    assert errors(again) == []


@pytest.mark.req("CA-07", "LI-04")
def test_new_units_of_a_later_stop_are_loaded_first() -> None:
    # The later stop is unloaded last: its units go in before those of an earlier stop.
    plan = build([{"article": box((120, 80, 100), 100), "quantity": 2, "stop_id": "S2"}],
                 stops=2)  # fmt: skip
    changed = load_list([
        {"article": box((120, 80, 100), 100), "quantity": 2, "stop_id": "S2"},
        {"article": box((120, 240, 250), 100), "quantity": 1, "stop_id": "S1"},
        {"article": box((120, 240, 250), 100), "quantity": 1, "stop_id": "S2"},
    ], stops=2)  # fmt: skip
    again = recompute(plan, changed, RULES, COMPAT, ADR)
    ranks = {p.unit_id: p.loading_rank for p in again.placements}
    assert ranks["L2/1"] < ranks["L1/1"]
    assert errors(again) == []


def test_the_provenance_names_the_versions_that_recomputed_the_plan() -> None:
    plan = build(LINES)
    old = plan.model_copy(update={"provenance": plan.provenance.model_copy(
        update={"engine_version": "0.0.1"})})  # fmt: skip
    again = recompute(old, old.load_list, RULES, COMPAT, ADR)
    assert again.provenance.engine_version == ENGINE_VERSION
    assert again.provenance.rule_set_version == RULES.version
    assert again.provenance.seed == plan.provenance.seed


def test_a_line_fixed_since_its_exclusion_loses_its_error() -> None:
    plan = build(LINES[:1])
    missing = ExcludedLine(line_id="L9", designation="Crate", quantity=1, priority="mandatory")
    error = Violation(code=ViolationCode.MANDATORY_NOT_LOADED, severity=Severity.ERROR,
                      message="mandatory lines left out for missing data: Crate",
                      line_ids=("L9",))  # fmt: skip
    old = plan.model_copy(update={"excluded_lines": (missing,), "violations": (error,)})
    still = recompute(old, old.load_list, RULES, COMPAT, ADR)
    assert [v.line_ids for v in still.violations
            if v.code is ViolationCode.MANDATORY_NOT_LOADED] == [("L9",)]  # fmt: skip
    fixed = LoadList.model_validate(
        {
            "name": "l",
            "lines": [
                {"id": "L0", **LINES[0]},
                {"id": "L9", "article": box((50, 50, 50)), "quantity": 1},
            ],
        }
    )
    again = recompute(old, fixed, RULES, COMPAT, ADR)
    assert again.excluded_lines == ()
    assert ViolationCode.MANDATORY_NOT_LOADED not in {v.code for v in again.violations}
    assert "L9/1" in placements(again)
