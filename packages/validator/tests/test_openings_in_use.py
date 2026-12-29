"""Tests for the validator's reading of the openings in use (plan step P2.73, ADR-0067).

Door passage and ways in use the sides open at loading (rear only when undeclared), the delivery
order the sides open at the unit's stop, and units kept accessible the sides open at loading and
at every stop of the list's lines. The validator reads the sets on its own (ADR-0004).
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_cargo import ADR, COMPAT, CURTAIN, DEFAULTS, box, dg, of, plan, unit
from tlo_domain.load_list import OpeningSide
from tlo_domain.plan import ViolationCode
from tlo_validator.cargo import check_cargo, ways_in
from tlo_validator.geometry import check_geometry

SIDE_NAMES = [s.value for s in OpeningSide]
#: The hard codes the openings in use can change.
ACCESS_CODES = {ViolationCode.DOOR, ViolationCode.LOADING_ACCESS, ViolationCode.DELIVERY_ORDER,
                ViolationCode.DANGEROUS_GOODS}  # fmt: skip


def found(units: list[dict[str, Any]], openings: tuple[str, ...] | None,
          stop_openings: dict[int, tuple[str, ...] | None] | None = None
          ) -> set[tuple[ViolationCode, str]]:  # fmt: skip
    checked = plan(units, CURTAIN, openings, stop_openings)
    every = [*check_geometry(checked), *check_cargo(checked, COMPAT, ADR, DEFAULTS)]
    return {(v.code, v.unit_ids[0]) for v in every if v.code in ACCESS_CODES}


@pytest.mark.req("ST-05")
def test_undeclared_openings_mean_the_rear_only() -> None:
    # A unit in the middle row behind another: only the sides reach it.
    units = [unit(box(), 500, 0), unit(box(), 0, 0)]
    assert ways_in(plan(units, CURTAIN, None)) == {"L0/1": ("rear",), "L1/1": ()}
    # Carried by hand: the right wall is out of a loader's reach (ADR-0068).
    assert ways_in(plan(units, CURTAIN)) == {"L0/1": ("rear", "left"),
                                              "L1/1": ("left",)}  # fmt: skip
    assert (ViolationCode.LOADING_ACCESS, "L1/1") in found(units, None)
    assert found(units, ("left",)) == set()


@pytest.mark.req("ST-05")
@pytest.mark.req("LO-04")
def test_a_unit_passing_only_a_side_not_declared_fails_the_door_check() -> None:
    # A rear portal lower than the unit: only the left side lets it in.
    low = {**CURTAIN, "openings": [
        {"wall": "rear", "width_cm": 240, "height_cm": 100},
        {"wall": "left", "width_cm": 600, "height_cm": 240}]}  # fmt: skip
    checked = plan([unit(box((50, 50, 150)), 0)], low, None)
    doors = of(check_geometry(checked), ViolationCode.DOOR)
    assert [v.unit_ids for v in doors] == [("L0/1",)]
    assert "open at loading (rear)" in doors[0].message
    assert of(check_geometry(plan([unit(box((50, 50, 150)), 0)], low, ("left",))),
              ViolationCode.DOOR) == []  # fmt: skip


@pytest.mark.req("LI-04")
@pytest.mark.req("ST-05")
def test_the_delivery_order_uses_the_sides_open_at_the_stop() -> None:
    # Stop 1 at the front, stop 2 behind it: stop 1 comes out through the left side only.
    units = [unit(box(), 0, 0, stop=1), unit(box(), 200, 0, stop=2)]
    every = ("rear", "left", "right")
    assert found(units, every, {1: ("left",), 2: ("rear",)}) == set()
    blocked = found(units, every, {1: ("rear",), 2: ("rear",)})
    assert blocked == {(ViolationCode.DELIVERY_ORDER, "L0/1")}
    # Undeclared at the stop: the rear only.
    assert found(units, every, {1: None, 2: None}) == blocked


@pytest.mark.req("AD-04")
@pytest.mark.req("ST-05")
def test_dangerous_goods_need_a_side_open_at_loading_and_at_every_stop() -> None:
    toxic = dg("1230", "3", ("3", "6.1"), size=(50, 50, 50))
    # Reachable from the left only: the rear corridor is closed by the unit behind it.
    units = [unit(toxic, 0, 0, stop=1), unit(box(), 200, 0, stop=1)]
    every = ("rear", "left", "right")
    assert found(units, every, {1: every}) == set()
    # The only stop opens the rear only: in an incident the left side cannot be counted on.
    assert (ViolationCode.DANGEROUS_GOODS, "L0/1") in found(units, every, {1: ("rear",)})


@st.composite
def grids(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Units of two stops on a grid of 50 cm cells, in a random loading order."""
    cells = draw(st.lists(st.tuples(st.integers(0, 11), st.integers(0, 3), st.integers(0, 1)),
                          min_size=1, max_size=10, unique=True))  # fmt: skip
    return [unit(box(), i * 50, j * 60, k * 50, stop=1 + (i + j) % 2) for i, j, k in cells]


sides = st.lists(st.sampled_from(SIDE_NAMES), min_size=1, max_size=4, unique=True)


@pytest.mark.req("ST-05")
@pytest.mark.req("LI-04")
@given(units=grids(), loading=sides, first=sides, second=sides, drop=st.sampled_from(SIDE_NAMES))
def test_closing_a_side_anywhere_never_turns_an_error_into_a_pass(
    units: list[dict[str, Any]],
    loading: list[str],
    first: list[str],
    second: list[str],
    drop: str,
) -> None:
    before = found(units, tuple(loading), {1: tuple(first), 2: tuple(second)})

    def without(names: list[str]) -> tuple[str, ...]:
        return tuple(n for n in names if n != drop)

    # Closing ``drop`` at loading, then at each stop, in turn; a set left empty is skipped
    # (a declared set has at least one side).
    for changed in (
        (without(loading), {1: tuple(first), 2: tuple(second)}),
        (tuple(loading), {1: without(first), 2: tuple(second)}),
        (tuple(loading), {1: tuple(first), 2: without(second)}),
    ):
        if changed[0] and all(changed[1].values()):
            # The code may change (a unit passing no opening any more is a door error, not a
            # loading-access one), never the unit's failing.
            assert {u for _, u in before} <= {u for _, u in found(units, *changed)}


@st.composite
def with_goods(draw: st.DrawFn) -> list[dict[str, Any]]:
    """The grid units of :func:`grids`, the first one dangerous goods to keep accessible."""
    units = draw(grids())
    toxic = dg("1230", "3", ("3", "6.1"), size=(50, 50, 50))
    return [{**units[0], "article": toxic}, *units[1:]]


@pytest.mark.req("AD-04")
@pytest.mark.req("ST-05")
@given(units=with_goods(), loading=sides, first=sides, second=sides,
       drop=st.sampled_from(SIDE_NAMES))  # fmt: skip
def test_closing_a_side_never_makes_dangerous_goods_accessible(
    units: list[dict[str, Any]],
    loading: list[str],
    first: list[str],
    second: list[str],
    drop: str,
) -> None:
    before = found(units, tuple(loading), {1: tuple(first), 2: tuple(second)})
    narrowed = tuple(n for n in second if n != drop)
    if narrowed:
        after = found(units, tuple(loading), {1: tuple(first), 2: narrowed})
        assert {f for f in before if f[0] is ViolationCode.DANGEROUS_GOODS} <= after
