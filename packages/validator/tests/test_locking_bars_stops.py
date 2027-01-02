"""Validator tests of the locking bars after each stop (plan step P2.95, ADR-0084 section 9).

Acceptance criteria: the rear gap that a stop opens is read on the load left on board; a bar is
listed for a stop only when it is not already in place; a bar set earlier stays in place while
its units are on board; a bar is put back, stowed or replaced as the load changes; the voids a
stop opens or widens, in every direction, are ``void`` warnings tagged with the stop; the bars
on board are compared with the most bars in place at once; the reading after the stops is
bounded and says so when it is not done.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_locking_bars import PALLET, railed
from test_securing import BOX, RULES, box, plan, unit
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_validator import bars as bars_module
from tlo_validator.bars import (
    LockingBar,
    _context,
    _listed,
    _replaces,
    check_locking_bars,
    listed_bars,
    load_states,
    state_derivations,
)
from tlo_validator.securing import check_securing


def stopped(units: list[dict[str, Any]], stops: list[int], vehicle: dict[str, Any]) -> LoadPlan:
    """The plan of ``units`` with unit ``i`` delivered at stop ``s<stops[i]>`` (1 first)."""
    data = plan(units, vehicle).model_dump(mode="json")
    data["load_list"]["stops"] = [{"id": f"s{n}", "sequence": n} for n in sorted(set(stops))]
    for line, stop in zip(data["load_list"]["lines"], stops, strict=True):
        line["stop_id"] = f"s{stop}"
    return LoadPlan.model_validate(data)


def listing(p: LoadPlan, *bars: tuple[str | None, tuple[str, ...]]) -> LoadPlan:
    """The plan with locking bars ``(stop or None, units)`` listed, in the list's order."""
    ranks = {pl.unit_id: pl.loading_rank for pl in p.placements}
    sequence = {s.id: s.sequence for s in p.load_list.stops}
    items = []
    for stop, units in bars:
        item: dict[str, Any] = {"kind": "locking_bar", "reason": "a void towards the doors",
                                "unit_ids": sorted(units, key=lambda u: ranks[u])}  # fmt: skip
        if stop is not None:
            item["stop_id"] = stop
        items.append(item)
    items.sort(key=lambda i: (0 if "stop_id" not in i else sequence[i["stop_id"]],
                              ranks[i["unit_ids"][0]], i["unit_ids"]))  # fmt: skip
    data = p.model_dump(mode="json")
    data["equipment"] = items
    return LoadPlan.model_validate(data)


def derived_listing(p: LoadPlan) -> list[tuple[str | None, LockingBar]]:
    """The bars a planner lists: per state, each derived bar not already in place."""
    listed: list[tuple[str | None, LockingBar]] = []
    in_place: list[LockingBar] = []
    for stop, present, derived in state_derivations(p, RULES):
        kept = [b for b in in_place if present is None or present.issuperset(b.unit_ids)]
        new = [b for b in derived.bars if all(b.unit_ids != o.unit_ids for o in kept)]
        kept = [o for o in kept if not any(_replaces(n, o) for n in new)]
        in_place = kept + new
        listed += [(stop, b) for b in new]
    return listed


def as_derived(p: LoadPlan) -> LoadPlan:
    """The plan with the bars a planner lists for the full load and each stop."""
    return listing(p, *((stop, b.unit_ids) for stop, b in derived_listing(p)))


def errors(p: LoadPlan) -> list[str]:
    """The ``equipment`` errors of the locking-bar check."""
    return [v.message for v in check_locking_bars(p, RULES) if v.code is ViolationCode.EQUIPMENT]


def required(p: LoadPlan) -> list[str]:
    """The ``locking_bar_required`` messages of the bars, in the list's order."""
    return [v.message for v in check_locking_bars(p, RULES)
            if v.code is ViolationCode.LOCKING_BAR_REQUIRED and v.unit_ids]  # fmt: skip


def two_rows(vehicle: dict[str, Any] | None = None) -> LoadPlan:
    """Row A (L0, L1) at the headboard for stop 2, row B (L2, L3) behind it for stop 1."""
    units = [unit(PALLET, 0, 0), unit(PALLET, 0, 100), unit(PALLET, 120, 0),
             unit(PALLET, 120, 100)]  # fmt: skip
    return stopped(units, [2, 2, 1, 1], railed([95.0]) if vehicle is None else vehicle)


def gapped(count: int = 4) -> LoadPlan:
    """Row A for stop 2 with a 60 cm void behind it, row B for stop 1 behind the void."""
    units = [unit(PALLET, 0, 0), unit(PALLET, 0, 100), unit(PALLET, 180, 0),
             unit(PALLET, 180, 100)]  # fmt: skip
    return stopped(units, [2, 2, 1, 1], railed([95.0], count=count))


@pytest.mark.req("RE-01")
def test_the_load_states_are_the_full_load_then_each_stop_with_what_it_unloads() -> None:
    p = two_rows()
    assert load_states(p) == ((None, ()), ("s1", ("L2/1", "L3/1")), ("s2", ("L0/1", "L1/1")))
    # The last stop leaves nothing on board: no state follows it.
    assert [(stop, present) for stop, present, _ in state_derivations(p, RULES)] == [
        (None, None), ("s1", frozenset({"L0/1", "L1/1"}))]  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
def test_the_rear_gap_a_stop_opens_needs_a_new_bar_listed_for_that_stop() -> None:
    p = two_rows()
    assert [(stop, b.unit_ids, b.x_cm) for stop, b in derived_listing(p)] == [
        (None, ("L2/1", "L3/1"), 240.0), ("s1", ("L0/1", "L1/1"), 120.0)]  # fmt: skip
    only_loading = listing(p, (None, ("L2/1", "L3/1")))
    assert errors(only_loading) == [
        "after stop s1: no locking bar listed behind L0/1, L1/1: a void of 480, 480 cm towards "
        "the doors on a vehicle with rails, and a bar fits (AR-06, AR-03)"
    ]
    done = as_derived(p)
    assert [e.stop_id for e in done.equipment] == [None, "s1"]
    assert errors(done) == []
    loading, after = required(done)
    assert after.startswith(
        "After unloading at stop s1, set a locking bar in the side-wall rails at 95 cm (the "
        "highest rail between 75 and 135 cm), against the rear faces of L0/1, L1/1 at 120 cm "
        "from the headboard: inserted fully"
    )
    # The bar behind row B leaves with it: stowed, never told to go back in.
    assert "After unloading at stop s1 it is no longer needed: stow it secured." in loading
    assert "goes back in" not in loading
    # Nothing is left after stop 2: the bar set after stop 1 has no later fate.
    assert "goes back in" not in after
    assert "stow it" not in after


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_still_in_place_after_a_stop_goes_back_in_and_is_not_listed_again() -> None:
    # Row A for stop 2 with a 60 cm void behind it, row B for stop 1 behind the void: the bar
    # behind A stays in place after stop 1.
    p = gapped()
    assert [(stop, b.unit_ids) for stop, b in derived_listing(p)] == [
        (None, ("L2/1", "L3/1")), (None, ("L0/1", "L1/1"))]  # fmt: skip
    done = as_derived(p)
    assert errors(done) == []
    behind_a, behind_b = required(done)
    assert (
        "If it is taken out to unload at a stop, it goes back in the same rail and "
        "position, against the rear faces, with no play, before driving on."
    ) in behind_a
    assert "stow it secured" in behind_b
    assert "goes back in" not in behind_b


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_whose_units_leave_in_part_is_stowed_and_the_rest_gets_its_own_bar() -> None:
    # L0 (stop 1) and the set-back L1 (stop 2, 8 cm shorter, within max_gap_cm) share a bar at
    # L0's rear face; after stop 1 the bar goes behind L1 alone.
    short = box((112, 80, 150), packaging={"type": "wooden_crate"})
    p = stopped([unit(PALLET, 0, 0), unit(short, 0, 100)], [1, 2], railed([95.0]))
    assert [(stop, b.unit_ids, b.x_cm) for stop, b in derived_listing(p)] == [
        (None, ("L0/1", "L1/1"), 120.0), ("s1", ("L1/1",), 112.0)]  # fmt: skip
    done = as_derived(p)
    assert errors(done) == []
    first, _ = required(done)
    assert "After unloading at stop s1 it is no longer needed: stow it secured." in first
    # Without the bar for stop 1, L1 is left with none in place.
    assert any(e.startswith("after stop s1: no locking bar listed behind L1/1")
               for e in errors(listing(p, (None, ("L0/1", "L1/1")))))  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_later_bar_at_the_same_position_with_all_the_units_replaces_the_earlier() -> None:
    old = LockingBar(("a",), 120.0, 60.0, 100.0, 95.0, 1000.0, False, 1)
    wider = LockingBar(("a", "b"), 120.0, 70.0, 110.0, 95.0, 2000.0, False, 2)
    assert _replaces(wider, old)
    assert not _replaces(old, wider)  # fewer units: not a replacement
    assert not _replaces(LockingBar(("a", "b"), 140.0, 70.0, 110.0, 95.0, 1.0, False, 2), old)
    assert not _replaces(LockingBar(("a", "b"), 120.0, 101.0, 110.0, None, 1.0, False, 2), old)


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_the_bars_on_board_are_compared_with_the_most_in_place_at_once() -> None:
    # Two bars are listed in all, but the one behind row B leaves with it: one at a time.
    done = as_derived(two_rows(railed([95.0], count=1)))
    assert len(done.equipment) == 2
    assert not [v for v in check_locking_bars(done, RULES) if v.measured == 2.0]
    none = as_derived(two_rows(railed([95.0], count=0)))
    [count] = [v.message for v in check_locking_bars(none, RULES) if v.unit_ids == ()]
    assert count.startswith("no locking bars declared on board: bring at least 1, one per")
    # Both bars in place during loading: two at once.
    [both] = [v.message for v in check_locking_bars(as_derived(gapped(count=1)), RULES)
              if v.unit_ids == ()]  # fmt: skip
    assert both.startswith("the plan sets locking bars at 2 positions; the vehicle declares 1")


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_listed_for_a_stop_with_no_load_state_is_an_error() -> None:
    data = as_derived(two_rows()).model_dump(mode="json")
    # Stop s0 comes first, but no unit is unloaded there: no load state follows it.
    data["load_list"]["stops"] = [{"id": "s0", "sequence": 1}, {"id": "s1", "sequence": 2},
                                  {"id": "s2", "sequence": 3}]  # fmt: skip
    data["equipment"].insert(1, {"kind": "locking_bar", "unit_ids": ["L2/1", "L3/1"],
                                 "reason": "x", "stop_id": "s0"})  # fmt: skip
    odd = LoadPlan.model_validate(data)
    assert ("the locking bar listed after stop s0 behind L2/1, L3/1 cannot be used as listed: "
            "no unit is unloaded at stop s0, so no load state follows it (AR-06, AR-03)"
            in errors(odd))  # fmt: skip
    assert listed_bars(odd, RULES)[1].bar == (
        "no unit is unloaded at stop s0, so no load state follows it")  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_listed_for_a_stop_is_read_on_the_load_left_then() -> None:
    # Behind row A during loading, row B stands in the bar's slab: the bar cannot be set then.
    p = two_rows()
    early = listing(p, (None, ("L2/1", "L3/1")), (None, ("L0/1", "L1/1")))
    assert any(m.startswith("the locking bar listed behind L0/1, L1/1 cannot be used as listed")
               for m in errors(early))  # fmt: skip
    readings = listed_bars(as_derived(p), RULES)
    assert [(r.number, r.stop_id, isinstance(r.bar, LockingBar)) for r in readings] == [
        (1, None, True), (2, "s1", True)]  # fmt: skip
    assert (readings[0].ended_at, readings[0].put_back) == ("s1", False)


@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
def test_a_void_a_stop_opens_is_a_warning_tagged_with_the_stop() -> None:
    done = as_derived(two_rows())
    voids = [v.message for v in check_securing(done, RULES).violations
             if v.code is ViolationCode.VOID and v.message.startswith("after stop")]  # fmt: skip
    assert voids == [
        "after stop s1: a 480 cm void rearward of L0/1 (to the rear wall): use a locking bar in "
        "the rails, as listed in the securing equipment (ADR-0084) (AR-03, RP-04, RE-01)",
        "after stop s1: a 480 cm void rearward of L1/1 (to the rear wall): use a locking bar in "
        "the rails, as listed in the securing equipment (ADR-0084) (AR-03, RP-04, RE-01)",
    ]
    # Without rails too, with the fallback, and no step hint for it.
    report = check_securing(two_rows(BOX), RULES)
    tagged = [v.message for v in report.violations if v.message.startswith("after stop s1:")]
    assert len(tagged) == 2
    assert all("timber beam bracing" in m for m in tagged)
    assert all(h.gap.unit_id in {"L2/1", "L3/1"} for h in report.hints
               if h.gap.direction.value == "rearward")  # fmt: skip


@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
def test_a_side_void_a_stop_opens_is_reported_and_an_unchanged_void_is_not() -> None:
    # L0 leaves at stop 1 from beside L1: the void left of L1 opens to the left wall. The
    # 480 cm void behind L1 is the same before and after: reported once, for the full load.
    p = stopped([unit(PALLET, 0, 0), unit(PALLET, 0, 100)], [1, 2], BOX)
    tagged = [v.message for v in check_securing(p, RULES).violations
              if v.message.startswith("after stop")]  # fmt: skip
    assert len(tagged) == 1
    assert tagged[0].startswith("after stop s1: a 100 cm void left of L1/1 (to the left wall)")
    assert tagged[0].endswith("(AR-03, RP-04, RE-01)")


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_the_reading_after_the_stops_is_bounded_and_says_when_it_is_not_done(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bars_module, "MAX_STOP_STATE_UNITS", 1)
    done = as_derived(two_rows())
    assert any(e.startswith("locking bars after each stop cannot be checked: the stops leave 2 "
                            "units on board in all, more than 1")
               for e in errors(done))  # fmt: skip
    # Without rails only the voids are read after the stops: a warning, never silence.
    [warning] = [v for v in check_securing(two_rows(BOX), RULES).violations
                 if v.message.startswith("voids after each stop are not checked")]  # fmt: skip
    assert warning.severity.value == "warning"


@st.composite
def rows(draw: st.DrawFn) -> LoadPlan:
    """Up to four rows of two units along the length, each unit with its own stop."""
    count = draw(st.integers(1, 4))
    x, units, stops = 0.0, [], []
    for _ in range(count):
        depth = draw(st.sampled_from([60.0, 80.0, 120.0]))
        height = draw(st.sampled_from([120.0, 150.0, 200.0]))
        gap = draw(st.sampled_from([0.0, 0.0, 40.0, 70.0]))
        x += gap
        if x + depth > 600:
            break
        for y in (0, 100):
            # A unit up to 8 cm shorter stands set back within max_gap_cm.
            short = draw(st.sampled_from([0.0, 0.0, 8.0]))
            article = box((depth - short, 80, height), packaging={"type": "wooden_crate"})
            units.append(unit(article, x, y))
            stops.append(draw(st.integers(1, 3)))
        x += depth
    return stopped(units, stops, railed(draw(st.sampled_from([None, [95.0], [40.0, 110.0]]))))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.req("RE-01")
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rows())
def test_every_rear_gap_after_each_stop_gets_a_bar_or_a_reason(p: LoadPlan) -> None:
    done = as_derived(p)
    assert errors(done) == []
    in_place: list[LockingBar] = []
    for _, present, derived in state_derivations(done, RULES):
        for uid in derived.voids:
            # Every void towards the doors above max_gap_cm has a bar or a reason for none.
            assert uid in derived.covered or uid in derived.why_not
        # A bar in place stays valid on the load left, and its force does not grow.
        kept = [b for b in in_place if present is None or present.issuperset(b.unit_ids)]
        ctx, why, missing = _context(done, RULES, present)
        for bar in kept:
            again = _listed(ctx, why, missing, bar.unit_ids, RULES)
            assert isinstance(again, LockingBar)
            assert (again.x_cm, again.low_cm, again.high_cm) == (bar.x_cm, bar.low_cm, bar.high_cm)
            if bar.force_n is not None and again.force_n is not None:
                assert again.force_n <= bar.force_n + 1e-6
        new = [b for b in derived.bars if all(b.unit_ids != o.unit_ids for o in kept)]
        in_place = [o for o in kept if not any(_replaces(n, o) for n in new)] + new
    # Leaving out any bar listed for a stop fails the check: no other bar covers its units.
    for index, item in enumerate(done.equipment):
        if item.stop_id is not None:
            data = done.model_dump(mode="json")
            del data["equipment"][index]
            assert errors(LoadPlan.model_validate(data))
