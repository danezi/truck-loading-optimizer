"""Tests for the engine's speed-ups (plan steps P1.20 and P2.11, ADR-0006, ADR-0050).

The fast paths (slab index, possible carriers, the load path graph, incremental extreme points,
the reused refusal of an identical unit) are compared with brute-force references kept here: on
random instances, the plans built with either must be byte-identical.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRACTOR, TRAILER, TRUCK, box, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_construct import instances
from tlo_domain.article import Article
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import Builder, EngineParameters, build_plan
from tlo_engine import construct as construct_module
from tlo_engine import hold as hold_module
from tlo_engine.geometry import TOLERANCE_CM, Placed, SlabIndex, footprints_overlap, is_above
from tlo_engine.openings import OpeningsInUse

ARTICLE = Article.model_validate(box((10, 10, 10)))

boxes = st.lists(
    st.tuples(st.floats(0, 900), st.floats(0.5, 300)), min_size=0, max_size=30
)  # (x, length)


def placed(rank: int, x: float, length: float) -> Placed:
    return Placed(f"U{rank}", ARTICLE, Rotation.PL_PW_PH, (x, 0.0, 0.0), (length, 10.0, 10.0),
                  None, rank)  # fmt: skip


@settings(max_examples=200, deadline=None)
@given(units=boxes, query=st.tuples(st.floats(0, 1000), st.floats(0.01, 400)),
       width=st.sampled_from([1.0, 7.5, 50.0, 1000.0]))  # fmt: skip
def test_the_slab_index_returns_every_unit_meeting_the_range_once_in_loading_order(
    units: list[tuple[float, float]], query: tuple[float, float], width: float
) -> None:
    index = SlabIndex(width)
    all_units = [placed(i + 1, x, length) for i, (x, length) in enumerate(units)]
    for unit in all_units:
        index.add(unit)
    x0, x1 = query[0], query[0] + query[1]
    near = index.near(x0, x1)
    meeting = [u for u in all_units if min(u.high[0], x1) - max(u.low[0], x0) > TOLERANCE_CM]
    assert set(map(id, meeting)) <= set(map(id, near))
    assert [u.rank for u in near] == sorted({u.rank for u in near})
    assert set(map(id, index.scan(x0, x1))) == set(map(id, near))
    index.clear()
    assert index.near(x0, x1) == []


def test_cached_corners_follow_the_placed_box() -> None:
    unit = placed(1, 5.0, 20.0)
    assert unit.high == (25.0, 10.0, 10.0)
    assert unit.footprint() == (5.0, 25.0, 0.0, 10.0)


# --- brute-force references (the code before P1.20) -------------------------------------------


class FlatIndex:
    """Every unit for every query: no bucketing at all."""

    def __init__(self, width_cm: float = 50.0) -> None:
        self._units: list[Placed] = []

    def add(self, unit: Placed) -> None:
        self._units.append(unit)

    def clear(self) -> None:
        self._units.clear()

    def scan(self, x0: float, x1: float) -> Iterator[Placed]:
        return iter(list(self._units))

    def near(self, x0: float, x1: float) -> list[Placed]:
        return sorted(self._units, key=lambda u: u.rank)


def every_carrier(self: hold_module.Hold, c: Placed) -> list[Placed]:
    return list(self.placed)


def carried_by_all(self: hold_module.Hold, lower: Placed, c: Placed) -> list[Placed]:
    units = [*self.placed, c]
    found = {p.unit_id: p for p in units if p is not lower and is_above(p, lower)}
    frontier = list(found.values())
    while frontier:
        current = frontier.pop()
        for other in units:
            if other.unit_id in found or other is lower:
                continue
            touching = abs(current.high[2] - other.low[2]) <= TOLERANCE_CM
            if touching and footprints_overlap(current.footprint(), other.footprint()):
                found[other.unit_id] = other
                frontier.append(other)
    return list(found.values())


def below_by_scan(self: hold_module.Hold, c: Placed) -> list[Placed]:
    return [p for p in self._index.near(c.low[0], c.high[0])
            if abs(p.high[2] - c.low[2]) <= TOLERANCE_CM
            and footprints_overlap(p.footprint(), c.footprint())]  # fmt: skip


def add_with_full_filter(self: Any, unit: Placed, placed: list[Placed]) -> None:
    (x, y, z), (xh, yh, zh) = unit.low, unit.high
    for corner in ((xh, y, z), (x, yh, z), (x, y, zh)):
        self.points.add(corner)
        self.points.add(self._drop(corner, placed))
    self.points = {
        q for q in self.points
        if not any(all(p.low[i] - TOLERANCE_CM < q[i] < p.high[i] - TOLERANCE_CM
                       for i in range(3)) for p in placed)
    }  # fmt: skip
    # Back and right points (ADR-0068), each checked against every unit on board.
    added = {(xh, y, zh)} if xh - x > construct_module.PUSH_REACH_CM else set()
    self.back = {q for q in {*self.back, *added}
                 if not any(construct_module._inside_back(q, p) for p in placed)}  # fmt: skip
    if self.right_on:
        rights = set(self.right)
        for cx, cy, cz in ((xh, yh, z), (x, y, z), (x, yh, zh)):
            rights.add((cx, cy, cz))
            rights.add((cx, cy, self._drop((cx, cy - 2 * TOLERANCE_CM, cz), placed)[2]))
        self.right = {q for q in rights
                      if not any(construct_module._inside_right(q, p) for p in placed)}  # fmt: skip


def plan_json(lines: list[dict[str, Any]], vehicle: dict[str, Any], stops: int,
              tractor: dict[str, Any] | None, builder: Builder, iterations: int = 0
              ) -> str:  # fmt: skip
    from engine_scenarios import load_list

    return build_plan(load_list(lines, stops), Vehicle.model_validate(vehicle), RULES, COMPAT,
                      ADR, seed=3, tractor=Tractor.model_validate(tractor) if tractor else None,
                      parameters=EngineParameters(builder=builder, iterations=iterations)
                      ).to_json()  # fmt: skip


CRATE = {"type": "wooden_crate"}

#: Stacked loads where load paths spread: bridges over stacks, limits on top.
STACKED: list[tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None]] = [
    ([{"article": box((60, 120, 50), 40, packaging=CRATE,
                      stacking={"max_levels": 3, "max_load_on_top_kg": 60}), "quantity": 8},
      {"article": box((120, 245, 40), 50, packaging=CRATE), "quantity": 3},
      {"article": box((60, 40, 40), 15, packaging=CRATE), "quantity": 12}], TRUCK, 0, None),
    ([{"article": box((60, 40, 40), 15, packaging=CRATE,
                      stacking={"max_levels": 4, "max_load_on_top_kg": 250}), "quantity": 20},
      {"article": box((120, 80, 60), 60, packaging=CRATE), "quantity": 6}], TRAILER, 0, TRACTOR),
    # More than fits: runs of identical units are refused one after the other (ADR-0050).
    ([{"article": box((120, 80, 100), 100, packaging=CRATE,
                      stacking={"max_levels": 2, "max_load_on_top_kg": 300}), "quantity": 40},
      {"article": box((60, 40, 40), 15, packaging=CRATE), "quantity": 30}], TRUCK, 2, None),
]  # fmt: skip


def same_plans_as_brute_force(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    builder: Builder,
    monkeypatch: pytest.MonkeyPatch,
    iterations: int = 0,
) -> None:
    fast = plan_json(*instance, builder, iterations)
    with monkeypatch.context() as patch:
        patch.setattr(hold_module, "SlabIndex", FlatIndex)
        patch.setattr(hold_module.Hold, "_possible_carriers", every_carrier)
        patch.setattr(hold_module.Hold, "_carried_by", carried_by_all)
        patch.setattr(hold_module.Hold, "_below", below_by_scan)
        patch.setattr(construct_module, "_same_checks", lambda a, b: False)
        patch.setattr(construct_module._Points, "add", add_with_full_filter)
        slow = plan_json(*instance, builder, iterations)
    assert fast == slow


@pytest.mark.req("CA-01", "EM-01")
@pytest.mark.parametrize("builder", [Builder.BEST, Builder.EXTREME_POINTS])
@pytest.mark.parametrize("instance", STACKED, ids=["bridges", "crates", "overloaded"])
def test_stacked_loads_give_the_same_plan_as_the_brute_force_checks(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    builder: Builder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    same_plans_as_brute_force(instance, builder, monkeypatch)


@pytest.mark.req("CA-01")
@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(instance=instances())  # fmt: skip
def test_random_loads_give_the_same_plan_as_the_brute_force_checks(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The best builder restores a saved state between its two builders (Hold.restore).
    same_plans_as_brute_force(instance, Builder.BEST, monkeypatch)


@pytest.mark.req("CA-01")
@pytest.mark.parametrize("instance", STACKED, ids=["bridges", "crates", "overloaded"])
def test_stacked_loads_planned_with_the_index_pass_the_validator(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
) -> None:
    lines, vehicle, _, tractor = instance
    plan = build(lines, vehicle, tractor=tractor)
    assert any(p.position.z_cm > 0 for p in plan.placements)
    assert errors(plan) == []


@pytest.mark.req("CA-01")
@pytest.mark.parametrize("instance", STACKED, ids=["bridges", "crates", "overloaded"])
def test_the_improvement_search_gives_the_same_plan_as_the_brute_force_checks(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The search rebuilds with preferred rotations: the reused refusal must respect them.
    same_plans_as_brute_force(instance, Builder.BEST, monkeypatch, iterations=6)


def test_the_overloaded_load_reuses_refusals(monkeypatch: pytest.MonkeyPatch) -> None:
    # Without this, the brute-force comparison of the overloaded load could pass without ever
    # taking the reused refusal (ADR-0050).
    calls = {"count": 0}
    original = construct_module._place

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls["count"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(construct_module, "_place", counting)
    plan_json(*STACKED[2], Builder.EXTREME_POINTS)
    fast = calls["count"]
    calls["count"] = 0
    monkeypatch.setattr(construct_module, "_same_checks", lambda a, b: False)
    plan_json(*STACKED[2], Builder.EXTREME_POINTS)
    assert fast < calls["count"]


corners = st.tuples(st.floats(0, 300), st.floats(0, 300), st.floats(0, 300))
sizes = st.tuples(st.floats(0.5, 120), st.floats(0.5, 120), st.floats(0.5, 120))


@settings(max_examples=300, deadline=None)
@given(units=st.lists(st.tuples(corners, sizes), max_size=25), query=st.tuples(corners, sizes))
def test_overlaps_any_matches_overlaps(
    units: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    query: tuple[tuple[float, float, float], tuple[float, float, float]],
) -> None:
    from tlo_engine.geometry import overlaps, overlaps_any

    boxes = [Placed(f"U{i}", ARTICLE, Rotation.PL_PW_PH, low, size, None, i + 1)
             for i, (low, size) in enumerate(units)]  # fmt: skip
    low, size = query
    high = (low[0] + size[0], low[1] + size[1], low[2] + size[2])
    assert overlaps_any(boxes, low, high) == any(overlaps(b, low, high) for b in boxes)


# Boxes on a coarse grid, so that many touch top to bottom and stand above one another.
grid_boxes = st.lists(
    st.tuples(st.integers(0, 6), st.integers(0, 3), st.integers(0, 4),
              st.sampled_from([40.0, 60.0, 80.0]), st.sampled_from([40.0, 60.0])),
    max_size=30,
)  # fmt: skip


def _pairwise(units: list[Placed]) -> dict[str, tuple[set[str], set[str], set[str], set[str]]]:
    result = {}
    for u in units:
        under = {p.unit_id for p in units if p is not u and is_above(u, p)}
        over = {p.unit_id for p in units if p is not u and is_above(p, u)}
        down = {p.unit_id for p in units if p is not u
                and abs(p.high[2] - u.low[2]) <= TOLERANCE_CM
                and footprints_overlap(p.footprint(), u.footprint())}  # fmt: skip
        up = {p.unit_id for p in units if p is not u
              and abs(u.high[2] - p.low[2]) <= TOLERANCE_CM
              and footprints_overlap(p.footprint(), u.footprint())}  # fmt: skip
        result[u.unit_id] = (under, down, over, up)
    return result


@pytest.mark.req("CA-01")
@settings(max_examples=100, deadline=None)
@given(raw=grid_boxes, order=st.randoms(use_true_random=False), cut=st.integers(0, 30))
def test_the_load_path_graph_equals_a_pairwise_scan_in_any_loading_order(
    raw: list[tuple[int, int, int, float, float]], order: Any, cut: int
) -> None:
    from tlo_engine.axles import AxleModel
    from tlo_engine.hold import Hold

    vehicle = Vehicle.model_validate(TRUCK)
    hold = Hold(
        vehicle,
        None,
        RULES,
        COMPAT,
        ADR,
        AxleModel(vehicle, None, RULES),
        {},
        openings=OpeningsInUse.every(),
    )
    units = [Placed(f"U{i}", ARTICLE, Rotation.PL_PW_PH,
                    (gx * 40.0, gy * 40.0, gz * 40.0), (length, width, 40.0), None, i + 1)
             for i, (gx, gy, gz, length, width) in enumerate(raw)]  # fmt: skip
    # Any loading order, upper units first included (hold_for_plan accepts stored plans).
    order.shuffle(units)
    for unit in units:
        hold.place(unit)

    def as_sets(uid: str) -> tuple[set[str], set[str], set[str], set[str]]:
        graph = hold._graph  # restore() replaces the graph: read it each time.
        return tuple({p.unit_id for p in rel[uid]}  # type: ignore[return-value]
                     for rel in (graph.under, graph.down, graph.over, graph.up))  # fmt: skip

    assert {u.unit_id: as_sets(u.unit_id) for u in units} == _pairwise(units)
    # A return to a saved state, given the hold's own list, keeps exactly those units.
    kept = list(hold.placed[:cut])
    hold.restore(hold.placed[:cut])
    hold.restore(hold.placed)
    assert list(hold.placed) == kept
    assert {u.unit_id: as_sets(u.unit_id) for u in kept} == _pairwise(kept)
    if kept:
        with pytest.raises(ValueError, match="already on board"):
            hold.place(kept[0])
