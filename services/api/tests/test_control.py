"""Tests for the final control view's server data (plan step P1.42; CF-01, CF-02, CF-06).

The final indicators are the engine's free-space report, confirmed by the independent
validator; the neighbours of a unit use the validator's touch tolerance, like its supports.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import sys
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_api import control
from tlo_api.control import MAX_SPACES, final_indicators, free_spaces
from tlo_api.figures import plan_figures
from tlo_api.instructions import (
    TOUCH_CM,
    Corners,
    loading_instructions,
    neighbour_ranks,
    touched_walls,
)
from tlo_api.planning import Checked, PlanStatus, check, reference
from tlo_engine.free_space import analyse_free_space

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "scenarios"))
import golden  # noqa: E402


@cache
def planned(name: str) -> Checked:
    """A golden scenario, planned and checked."""
    scenario = golden.load_scenario(golden.SCENARIO_DIR / f"{name}.json")
    return check(golden.run(scenario), scenario.rules)


@pytest.mark.req("CF-06")
@pytest.mark.parametrize("name", ["truck-7t5-mixed", "multi-stop", "removal"])
def test_the_indicators_are_the_engine_report_and_add_up(name: str) -> None:
    checked = planned(name)
    assert checked.rules is not None
    found = final_indicators(checked)
    assert found is not None
    data = reference()
    report = analyse_free_space(checked.plan, checked.rules, data.compatibility, data.adr)
    # Without the load search the spaces and indicators are the same.
    assert found.remaining_volume_cm3 == report.remaining_volume_cm3
    assert found.remaining_weight_kg == report.remaining_weight_kg
    # remaining = body - loaded - unusable, unusable = too small + inaccessible + forbidden.
    assert found.remaining_volume_cm3 == pytest.approx(
        found.body_volume_cm3 - found.loaded_volume_cm3 - found.unusable_volume_cm3, abs=1.0
    )
    assert found.unusable_volume_cm3 == pytest.approx(
        found.too_small_volume_cm3 + found.inaccessible_volume_cm3
        + found.forbidden_volume_cm3, abs=1.0)  # fmt: skip
    # The same remaining weight as the top bar: payload minus the high mass.
    figures = plan_figures(checked)
    assert found.remaining_weight_kg == pytest.approx(figures.payload_kg - figures.mass_kg)
    vehicle = checked.plan.vehicle.interior
    body = vehicle.length_cm * vehicle.width_cm * vehicle.height_cm
    assert found.body_volume_cm3 == pytest.approx(body)


@pytest.mark.req("CF-06")
def test_no_indicators_for_a_refused_plan_or_without_rules() -> None:
    checked = planned("truck-7t5-mixed")
    assert final_indicators(dataclasses.replace(checked, status=PlanStatus.REFUSED)) is None
    assert final_indicators(dataclasses.replace(checked, rules=None)) is None


@pytest.mark.req("CF-06")
def test_a_report_the_validator_does_not_confirm_is_never_shown(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def disagree(*_: Any) -> tuple[str, ...]:
        return ("remaining volume differs",)

    monkeypatch.setattr(control, "check_free_spaces", disagree)
    with caplog.at_level(logging.ERROR, logger="tlo_api.control"):
        assert final_indicators(planned("truck-7t5-mixed")) is None
    assert "remaining volume differs" in caplog.text


@pytest.mark.req("CF-04", "CF-05")
@pytest.mark.parametrize("name", ["truck-7t5-mixed", "multi-stop", "removal"])
def test_the_free_spaces_are_the_usable_spaces_of_the_report_in_rank_order(name: str) -> None:
    checked = planned(name)
    assert checked.rules is not None
    found = free_spaces(checked)
    assert found is not None
    data = reference()
    report = analyse_free_space(checked.plan, checked.rules, data.compatibility, data.adr)
    usable = [space for space in report.spaces if space.usable]
    assert found.total == len(usable)
    assert len(found.spaces) == min(len(usable), MAX_SPACES)
    for rank, (out, space) in enumerate(zip(found.spaces, usable, strict=False), start=1):
        assert out.rank == rank
        assert out.hops == space.hops
        assert (out.box.x_cm, out.box.length_cm) == (space.box.origin.x_cm,
                                                     space.box.size.length_cm)  # fmt: skip
        assert out.admissible_load_kg == space.admissible_load_kg
    assert found.loads_checked == report.axle_loads_checked


@pytest.mark.req("CF-04")
def test_no_free_spaces_for_a_refused_plan_or_an_unconfirmed_report(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    checked = planned("truck-7t5-mixed")
    assert free_spaces(dataclasses.replace(checked, status=PlanStatus.REFUSED)) is None
    assert free_spaces(dataclasses.replace(checked, rules=None)) is None

    def disagree(*_: Any) -> tuple[str, ...]:
        return ("space 3 is not maximal",)

    monkeypatch.setattr(control, "check_free_spaces", disagree)
    with caplog.at_level(logging.ERROR, logger="tlo_api.control"):
        assert free_spaces(checked) is None
    assert "space 3 is not maximal" in caplog.text


def _box(x: float, y: float, z: float, size: tuple[float, float, float]) -> Corners:
    return (x, y, z), (x + size[0], y + size[1], z + size[2])


@pytest.mark.req("CF-02")
def test_neighbours_share_a_side_face_and_nothing_else() -> None:
    size = (60.0, 40.0, 40.0)
    boxes = {
        "A": _box(0, 0, 0, size),
        "front": _box(60, 0, 0, size),  # touches A's face towards the doors
        "left": _box(0, 40 + TOUCH_CM / 2, 0, size),  # within the tolerance
        "gap": _box(-61, 0, 0, size),  # 1 cm away
        "edge": _box(60, 40, 0, size),  # only an edge in common
        "above": _box(0, 0, 40, size),  # on top: a support, not a neighbour
        "sliver": _box(0, -40, 40 - TOUCH_CM / 2, size),  # overlap thinner than the tolerance
    }
    rank = {name: i + 1 for i, name in enumerate(boxes)}
    assert neighbour_ranks("A", boxes, rank) == [rank["front"], rank["left"]]


@st.composite
def stacks(draw: st.DrawFn) -> dict[str, Corners]:
    """Units on a 20 cm grid, touching or apart, never overlapping."""
    cells = draw(st.sets(st.tuples(st.integers(0, 4), st.integers(0, 3), st.integers(0, 2)),
                         min_size=1, max_size=20))  # fmt: skip
    return {f"U{i}": _box(20.0 * x, 20.0 * y, 20.0 * z, (20.0, 20.0, 20.0))
            for i, (x, y, z) in enumerate(sorted(cells))}  # fmt: skip


@pytest.mark.req("CF-02")
@given(stacks())
def test_neighbours_are_mutual_and_are_the_side_cells(boxes: dict[str, Corners]) -> None:
    rank = {name: i + 1 for i, name in enumerate(boxes)}
    cell = {name: tuple(round(v / 20) for v in low) for name, (low, _) in boxes.items()}
    by_cell = {c: name for name, c in cell.items()}
    for name in boxes:
        found = neighbour_ranks(name, boxes, rank)
        x, y, z = cell[name]
        expected = sorted(rank[by_cell[c]] for c in ((x - 1, y, z), (x + 1, y, z),
                                                     (x, y - 1, z), (x, y + 1, z))
                          if c in by_cell)  # fmt: skip
        assert found == expected
        for other in found:
            back = next(n for n, r in rank.items() if r == other)
            assert rank[name] in neighbour_ranks(back, boxes, rank)


@pytest.mark.req("CF-01")
@pytest.mark.req("CF-02")
def test_every_step_names_its_neighbours_apart_from_its_supports() -> None:
    checked = planned("multi-stop")
    instructions = loading_instructions(checked)
    assert instructions is not None
    steps = {s.rank: s for s in instructions.steps}
    assert any(s.neighbours for s in steps.values())
    for step in steps.values():
        assert not set(step.neighbours) & set(step.support)
        assert step.rank not in step.neighbours
        for other in step.neighbours:
            assert step.rank in steps[other].neighbours


@pytest.mark.req("CF-03")
def test_the_sample_round_has_fragile_and_robust_goods() -> None:
    """The e2e plan needs both, for the "fragile only" filter (CF-03)."""
    fixture = ROOT / "apps" / "web" / "src" / "test" / "fixtures" / "plan.json"
    lines = json.loads(fixture.read_text("utf-8"))["plan"]["load_list"]["lines"]
    fragility = {line["article"]["contents"]["fragility"] for line in lines}
    assert {"low", "medium"} <= fragility


@pytest.mark.req("CF-02")
def test_the_walls_a_unit_touches_are_named() -> None:
    checked = planned("multi-stop")
    interior = checked.plan.vehicle.interior
    size = (60.0, 40.0, 40.0)
    corner = _box(0, interior.width_cm - 40, 0, size)
    assert touched_walls(corner, checked.plan) == ["headboard", "right wall"]
    rear = _box(interior.length_cm - 60, 0, 0, size)
    assert touched_walls(rear, checked.plan) == ["rear wall", "left wall"]
    # Half a centimetre away is no contact.
    assert touched_walls(_box(0.5, 0.5, 0, size), checked.plan) == []
    instructions = loading_instructions(checked)
    assert instructions is not None
    assert any("headboard" in step.walls for step in instructions.steps)


@pytest.mark.req("CF-02", "EM-03")
@pytest.mark.parametrize("name", ["truck-7t5-mixed", "multi-stop"])
def test_the_card_gets_static_masses_that_give_back_the_checked_forces(name: str) -> None:
    from tlo_validator.loads import STANDARD_GRAVITY_M_S2

    checked = planned(name)
    instructions = loading_instructions(checked)
    assert instructions is not None
    assert checked.rules is not None
    dynamic = checked.rules.accelerations.vertical_dynamic_factor
    assert dynamic is not None
    capacities = [s.capacity for s in instructions.steps if s.capacity is not None]
    assert capacities
    for found in capacities:
        assert found.dynamic_factor == dynamic.value
        per_kg = dynamic.value * STANDARD_GRAVITY_M_S2
        assert found.load_kg * per_kg == pytest.approx(found.load_n, rel=1e-9, abs=1e-9)
        if found.limit_n is None:
            assert found.limit_kg is None
        else:
            assert found.limit_kg is not None
            assert found.limit_kg * per_kg == pytest.approx(found.limit_n, rel=1e-9, abs=1e-9)
            # The static mass is below "10 N is 1 kg" whenever the factor is above 1.
            assert found.limit_kg <= found.limit_n / 9.80665 + 1e-9


@pytest.mark.req("TE-02", "SI-03")
def test_the_steps_say_when_to_set_each_bulkhead() -> None:
    checked = planned("multi-temperature")
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    (bulkhead,) = instructions.bulkheads
    plan = checked.plan
    assert (bulkhead.label, bulkhead.position_cm, bulkhead.thickness_cm) == (
        "B1",
        plan.bulkhead_positions_cm[0],
        6.0,
    )
    first_chilled = min(p.loading_rank for p in plan.placements if not p.unit_id.startswith("F1/"))
    assert bulkhead.before_step == first_chilled
    # A vehicle without movable bulkheads has none to set.
    other = loading_instructions(planned("multi-stop"))
    assert other is not None
    assert other.bulkheads == []
