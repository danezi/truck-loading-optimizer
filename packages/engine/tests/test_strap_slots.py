"""Tests of the strap slots of the lashing mode (plan step P2.89, ADR-0080).

A strap slot is a floor position centred between the two lashing points of a strap, with
nothing above the strap's leg lines beside it, so that top-over straps can hold a unit that
tips sideways (ADR-0079). The engine offers it only after every ordinary position refused the
unit; the validator judges the straps unchanged (ADR-0004).

Reference geometry (ADR-0080 Confirmation): body 248 cm wide, floor anchors at y 0 and 248,
crate 80 cm wide and 200 cm high: centred at y 84, both legs atan(200 / 84) = 67.2 degrees.
"""

from __future__ import annotations

import copy
import math
import sys
from pathlib import Path
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, build, errors, load_list
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import ExpandedUnit, LoadList
from tlo_domain.plan import LoadPlan, UnplacedReason
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine.axles import AxleModel
from tlo_engine.geometry import Placed
from tlo_engine.hold import _CAPACITY_MARGIN, G, Hold, hold_for_plan
from tlo_engine.openings import OpeningsInUse
from tlo_engine.recompute import recompute
from tlo_engine.slots import SlotPlanner, StrapSlot
from tlo_engine.strapping import StrapSettings, assign_straps, strap_settings
from tlo_validator.loads import strap_clamps

sys.path.insert(0, str(Path(__file__).parents[2] / "validator" / "tests"))
from test_strapping import STRONG
from test_straps import Y, strapped, unit

MODE = {"top_over_lashing": True}
UPRIGHT = Rotation("+L+W+H")
SIZE = (240.0, 80.0, 200.0)
_TOLERANCE = RULES.lashing.placement_tolerance_cm
assert _TOLERANCE is not None
#: How a slot reason the placement tolerance tightens ends (ADR-0081).
TOLERANCE_NOTE = (f" (checked with the unit up to {_TOLERANCE.value:g} cm off its planned "
                  "position, placement tolerance)")  # fmt: skip


def crate(mass: float = 300, limit: float | None = 6000, width: float = 80,
          length: float = 240) -> dict[str, Any]:  # fmt: skip
    """An upright machine crate that tips sideways on its own but not lengthwise."""
    data: dict[str, Any] = {
        "reference": "C", "designation": "Crate", "gross_mass_kg": mass,
        "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                          "height_cm": 200}},
        "contents": {"fragility": "low", "categories": ["general"]},
        "underside_material": "wood", "packaging": {"type": "wooden_crate"},
        "orientation": {"this_side_up": True, "allowed": ["LWH"]},
    }  # fmt: skip
    if limit is not None:
        data["stacking"] = {"max_levels": 2, "max_load_on_top_kg": limit}
    return data


def low_box(width: float = 40, height: float = 40, limit: float | None = None) -> dict[str, Any]:
    """A low box that stands on its own; ``limit`` declares its load on top (kg)."""
    data: dict[str, Any] = {
        "reference": "L", "designation": "Low box", "gross_mass_kg": 40,
        "shape": {"kind": "box", "size": {"length_cm": 100, "width_cm": width,
                                          "height_cm": height}},
        "contents": {"fragility": "low", "categories": ["general"]},
        "underside_material": "wood", "packaging": {"type": "wooden_crate"},
    }  # fmt: skip
    if limit is not None:
        data["stacking"] = {"max_levels": 3, "max_load_on_top_kg": limit}
    return data


def truck(left: tuple[float, float] = (0.0, 0.0), right: tuple[float, float] = (248.0, 0.0),
          step: int = 20, xs: tuple[float, float] = (0.0, 720.0),
          height: float = 260) -> dict[str, Any]:  # fmt: skip
    """The 18 t curtainsider, 248 cm wide, anti-slip floor, anchors ``(y, z)`` every ``step``.

    Anchors only between ``xs`` (cm); ``height`` is the interior height (cm).
    """
    data = copy.deepcopy(TRUCK)
    data["interior"] = {**data["interior"], "width_cm": 248, "height_cm": height}
    data["openings"] = [{"wall": "rear", "width_cm": 248, "height_cm": height},
                        {"wall": "left", "width_cm": 720, "height_cm": height}]  # fmt: skip
    data["floor"] = {"material": "anti_slip"}
    points = []
    for x in range(step // 2, 720, step):
        if not xs[0] <= x <= xs[1]:
            continue
        for y, z in (left, right):
            points.append({"position": {"x_cm": float(x), "y_cm": y, "z_cm": z},
                           "capacity_n": 20_000.0})  # fmt: skip
    data["equipment"] = {**data["equipment"], "lashing_points": points}
    return data


def parameters(plan: LoadPlan) -> dict[str, str]:
    return {p.name: p.value for p in plan.provenance.parameters}


class Setup:
    """A hold in the lashing mode with its slot planner, for one load list."""

    def __init__(self, lines: list[dict[str, Any]], data: dict[str, Any], stops: int = 0) -> None:
        self.load_list: LoadList = load_list(lines, stops, securing=MODE)
        self.vehicle = Vehicle.model_validate(data)
        found = strap_settings(self.load_list, self.vehicle, RULES)
        assert found is not None
        self.settings: StrapSettings = found
        self.hold = Hold(self.vehicle, None, RULES, COMPAT, ADR,
                         AxleModel(self.vehicle, None, RULES), {},
                         openings=OpeningsInUse.of(self.load_list),
                         strap_credit=frozenset())  # fmt: skip
        self.planner = SlotPlanner(self.settings, self.vehicle)
        self.units = {u.id: u for u in self.load_list.expand()}

    def unit(self, uid: str) -> ExpandedUnit:
        found = self.units[uid]
        self.hold.info(found)
        return found

    def tries(self, uid: str, size: tuple[float, float, float] = SIZE
              ) -> tuple[list[Any], str | None]:  # fmt: skip
        return self.planner.candidates(self.unit(uid), [(UPRIGHT, size)], self.hold, [0.0])

    def place(self, uid: str, low: tuple[float, float, float], size: tuple[float, float, float],
              slot: StrapSlot | None = None) -> None:  # fmt: skip
        found = self.unit(uid)
        assert self.hold.reason(found, UPRIGHT, low, slot=slot) is None
        self.hold.place(Placed(uid, found.article, UPRIGHT, low, size, found.stop_sequence,
                               len(self.hold.placed) + 1), slot)  # fmt: skip


# --- where the slot is ------------------------------------------------------------------------


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_crate_goes_to_a_slot_centred_on_its_anchors_and_the_validator_credits_it() -> None:
    plan = build([{"article": crate()}], truck(), securing=MODE)
    (placement,) = plan.placements
    assert placement.position.as_tuple() == (0.0, 84.0, 0.0)
    assert round(math.degrees(math.atan2(200, 84)), 1) == 67.2  # both legs
    assert parameters(plan)["lashing_slots"] == "1"
    assert plan.straps
    assert {s.credited_to for s in plan.straps} == {"L0/1"}
    assert errors(plan) == []


@pytest.mark.req("AR-04")
def test_the_slot_is_centred_on_the_anchor_pair_not_on_the_vehicle_centreline() -> None:
    plan = build([{"article": crate()}], truck(left=(-15.0, 0.0)), securing=MODE)
    assert plan.placements[0].position.y_cm == 76.5  # (-15 + 248) / 2 - 40
    assert errors(plan) == []
    # 76.65 is rounded to 0.1 cm towards the centreline (124 cm): up, to 76.7.
    plan = build([{"article": crate()}], truck(left=(-15.0, 0.0), right=(248.3, 0.0)),
                 securing=MODE)  # fmt: skip
    assert plan.placements[0].position.y_cm == 76.7
    assert errors(plan) == []


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_slot_needs_legs_of_at_least_the_minimum_angle_within_the_tolerance() -> None:
    # ADR-0081: the slot unit (84 cm from each anchor) may stand t off; a leg is flattest with
    # the unit t away from its anchor, so the boundary lies at a run of 84 + t, not 84.
    angle, tolerance = RULES.lashing.min_top_over_angle_deg, RULES.lashing.placement_tolerance_cm
    assert angle is not None
    assert tolerance is not None
    t = tolerance.value
    for run, degrees, offered in (
        (84 + t, angle.value - 0.1, False),
        (84 + t, angle.value + 0.1, True),
        (84, angle.value + 0.1, False),
    ):  # exact only: refused
        z = 200 - run * math.tan(math.radians(degrees))
        setup = Setup([{"article": crate()}], truck(left=(0.0, z), right=(248.0, z)))
        tries, why = setup.tries("L0/1")
        assert bool(tries) is offered
        if not offered:
            assert why == f"its legs would be flatter than {angle.value:g} degrees{TOLERANCE_NOTE}"


@pytest.mark.req("AR-04")
def test_a_unit_that_also_tips_forward_gets_no_slot_and_says_why() -> None:
    narrow = crate(length=60, width=60)
    plan = build([{"article": narrow}], truck(), securing=MODE)
    assert plan.placements == ()
    (left_out,) = plan.unplaced
    assert left_out.reason is UnplacedReason.TIPPING
    assert "strap slot: it would also tip forward or rearward" in (left_out.detail or "")


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_a_slot_is_offered_only_when_the_crate_takes_the_clamp_force() -> None:
    setup = Setup([{"article": crate()}], truck())
    s = setup.settings
    n_min = max(s.minimum, 1)
    if SIZE[0] > s.two_strap_cm:
        n_min = max(n_min, s.min_straps, 2)
    factor = RULES.accelerations.vertical_dynamic_factor
    assert factor is not None
    limit = math.ceil(n_min * s.clamp_n / G * factor.value / (1 - _CAPACITY_MARGIN))
    tries, _ = Setup([{"article": crate(limit=limit)}], truck()).tries("L0/1")
    assert tries
    tries, why = Setup([{"article": crate(limit=limit - 1)}], truck()).tries("L0/1")
    assert tries == []
    assert why == "its straps' clamp force exceeds what it takes on top"


@pytest.mark.req("AR-05")
def test_a_crate_that_cannot_take_the_clamp_is_left_out_with_the_slot_reason() -> None:
    plan = build([{"article": crate(limit=None)}], truck(), securing=MODE)
    (left_out,) = plan.unplaced
    assert "strap slot: its straps' clamp force exceeds what it takes on top" in (
        left_out.detail or ""
    )
    assert errors(plan) == []


# --- the space above the leg lines ------------------------------------------------------------


@pytest.mark.req("AR-04")
def test_nothing_may_rise_above_the_leg_lines_beside_a_slot() -> None:
    setup = Setup([{"article": crate()}, {"article": low_box(80, 120)},
                   {"article": low_box()}], truck())  # fmt: skip
    (first, *_), _ = setup.tries("L0/1")
    setup.place("L0/1", first.point, SIZE, first.slot)
    # 120 cm high against the left wall: above the leg line (which starts at the anchor).
    tall = setup.unit("L1/1")
    assert setup.hold.reason(tall, UPRIGHT, (0.0, 0.0, 0.0)) is UnplacedReason.ZONE
    # 40 cm high from y 30: below the leg line there (71 cm) by far.
    low = setup.unit("L2/1")
    assert setup.hold.reason(low, UPRIGHT, (0.0, 30.0, 0.0)) is None
    # Beyond the slot's length nothing is reserved.
    assert setup.hold.reason(tall, UPRIGHT, (240.0, 0.0, 0.0)) is None


@pytest.mark.req("AR-04")
def test_a_unit_already_in_the_space_refuses_the_slot() -> None:
    setup = Setup([{"article": crate()}, {"article": low_box(80, 120)}], truck())
    setup.place("L1/1", (0.0, 0.0, 0.0), (100.0, 80.0, 120.0))
    tries, why = setup.tries("L0/1")
    assert tries == []
    assert why == f"the space above the leg lines is taken{TOLERANCE_NOTE}"


@pytest.mark.req("AR-04")
@pytest.mark.req("LI-04")
def test_a_neighbour_of_another_stop_may_not_stand_beside_a_slot() -> None:
    lines = [{"article": crate(), "stop_id": "S1"}, {"article": low_box(), "stop_id": "S2"}]
    setup = Setup(lines, truck(), stops=2)
    (first, *_), _ = setup.tries("L0/1")
    setup.place("L0/1", first.point, SIZE, first.slot)
    low = setup.unit("L1/1")
    assert setup.hold.reason(low, UPRIGHT, (0.0, 30.0, 0.0)) is UnplacedReason.ZONE


# --- the fallback and the narrowed rule -------------------------------------------------------


@pytest.mark.req("AR-04")
def test_a_unit_that_stands_keeps_its_ordinary_position() -> None:
    plan = build([{"article": low_box(80, 60)}], truck(), securing=MODE)
    assert plan.placements[0].position.as_tuple() == (0.0, 0.0, 0.0)
    assert parameters(plan)["lashing_slots"] == "0"


@pytest.mark.req("AR-04")
def test_a_sideways_tipping_column_may_stand_only_in_a_slot() -> None:
    # P2.87 let it stand anywhere; at a wall its legs are uneven and no strap holds it.
    setup = Setup([{"article": crate()}], truck())
    found = setup.unit("L0/1")
    assert setup.hold.reason(found, UPRIGHT, (0.0, 0.0, 0.0)) is UnplacedReason.TIPPING
    (first, *_), _ = setup.tries("L0/1")
    assert setup.hold.reason(found, UPRIGHT, first.point, slot=first.slot) is None
    # The same spot without the slot keeps the rule of the mode off.
    assert setup.hold.reason(found, UPRIGHT, first.point) is UnplacedReason.TIPPING


@pytest.mark.req("AR-04")
@pytest.mark.req("OP-05")
def test_the_strap_slots_are_deterministic() -> None:
    lines = [{"article": crate(), "quantity": 2}, {"article": low_box(80, 60), "quantity": 4}]
    first = build(lines, truck(), securing=MODE, seed=5)
    again = build(lines, truck(), securing=MODE, seed=5)
    assert first.to_json() == again.to_json()
    assert parameters(first)["lashing_slots"] == "2"
    assert errors(first) == []


@pytest.mark.req("AR-05")
@pytest.mark.req("CA-07")
def test_recompute_keeps_the_crates_in_their_slots() -> None:
    plan = build([{"article": crate(), "quantity": 2}], truck(), securing=MODE)
    again = recompute(plan, plan.load_list, RULES, COMPAT, ADR)
    assert [p.position for p in again.placements] == [p.position for p in plan.placements]
    assert again.straps == plan.straps
    assert errors(again) == []


# --- off-centre never needs fewer straps (ADR-0080 Confirmation) ------------------------------


def _count(offset: float) -> float:
    """The straps the engine needs for the validator's reference crate ``offset`` off centre."""
    plan = strapped([unit(STRONG, 250, Y - offset)], xs=())
    hold = hold_for_plan(plan, RULES, COMPAT, ADR, AxleModel(plan.vehicle, None, RULES))
    result = assign_straps(plan.load_list, plan.vehicle, hold, RULES)
    return math.inf if result.failed else len(result.straps)


@pytest.mark.req("AR-04")
@settings(max_examples=40, deadline=None, derandomize=True, database=None)
@given(offset=st.floats(0.0, 60.0))
def test_moving_a_column_off_the_anchors_midpoint_never_lowers_its_strap_count(
    offset: float,
) -> None:
    assert _count(offset) >= _count(0.0)


# --- why a unit gets no slot, and the column on a slot (review of P2.89) ----------------------


@pytest.mark.req("AR-05")
@pytest.mark.parametrize(
    ("data", "why"),
    [
        (truck(xs=(300.0, 720.0)),
         f"no pair of lashing points of at least the strap LC within its length{TOLERANCE_NOTE}"),
        (truck(left=(90.0, 0.0), right=(160.0, 0.0)),
         "its lashing points are closer together across than it is wide"),
        (truck(xs=(0.0, 100.0)),
         f"no anchor pair on each side of its centre of gravity{TOLERANCE_NOTE}"),
        (truck(step=200), f"fewer than 2 anchor pairs fit within its length{TOLERANCE_NOTE}"),
        (truck(height=203), "too little room between its top and the roof for a strap"),
    ],
)  # fmt: skip
def test_a_unit_without_a_slot_says_precisely_why(data: dict[str, Any], why: str) -> None:
    tries, found = Setup([{"article": crate()}], data).tries("L0/1")
    assert tries == []
    assert found == why


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_a_unit_on_a_slot_column_must_leave_every_unit_able_to_take_the_clamp() -> None:
    s = Setup([{"article": crate()}], truck()).settings
    n_min = max(s.minimum, 1, s.min_straps, 2)  # the crate is longer than two_strap_cm
    factor = RULES.accelerations.vertical_dynamic_factor
    assert factor is not None
    just = math.ceil(n_min * s.clamp_n / G * factor.value / (1 - _CAPACITY_MARGIN))
    for limit, accepted in ((just, False), (6000, True)):
        setup = Setup([{"article": crate(limit=limit)}, {"article": low_box(80, 40, 6000)}],
                      truck())  # fmt: skip
        (first, *_), _ = setup.tries("L0/1")
        setup.place("L0/1", first.point, SIZE, first.slot)
        on_top = setup.unit("L1/1")
        found = setup.hold.reason(on_top, UPRIGHT, (0.0, first.point[1], 200.0))
        # With room for the clamp another rule may still refuse it (no way in at 2 m).
        assert (found is UnplacedReason.PACKAGING_STRENGTH) is not accepted


@pytest.mark.req("AR-05")
@pytest.mark.req("LI-04")
def test_a_unit_of_another_stop_may_not_go_on_a_slot_column() -> None:
    lines = [{"article": crate(), "stop_id": "S1"},
             {"article": low_box(80, 40, 6000), "stop_id": "S2"}]  # fmt: skip
    setup = Setup(lines, truck(), stops=2)
    (first, *_), _ = setup.tries("L0/1")
    setup.place("L0/1", first.point, SIZE, first.slot)
    on_top = setup.unit("L1/1")
    assert setup.hold.reason(on_top, UPRIGHT, (0.0, first.point[1], 200.0)) is UnplacedReason.ZONE


@pytest.mark.req("AR-05")
def test_low_neighbours_never_stand_within_the_tolerance_beside_a_slot() -> None:
    lines = [{"article": crate()}, {"article": low_box(40, 40), "quantity": 2}]
    plan = build(lines, truck(), securing=MODE)
    assert errors(plan) == []
    assert plan.straps
    crate_at = next(p for p in plan.placements if p.unit_id == "L0/1").position
    t = _TOLERANCE.value
    for p in plan.placements:
        if (p.unit_id == "L0/1" or p.position.x_cm >= crate_at.x_cm + 240
                or p.position.x_cm + 100 <= crate_at.x_cm):  # fmt: skip
            continue
        # Beside the crate a box keeps more than the placement tolerance clear (ADR-0081).
        assert p.position.y_cm + 40 < crate_at.y_cm - t or p.position.y_cm > crate_at.y_cm + 80 + t
    clamp, _ = strap_clamps(plan, RULES, COMPAT)
    assert set(clamp) == {"L0/1"}


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_neighbour_within_the_tolerance_is_refused_in_both_orders() -> None:
    # The slot unit first: a box 3 cm beside it is refused, one 10 cm beside it is accepted.
    setup = Setup([{"article": crate()}, {"article": low_box(40, 40)}], truck())
    (first, *_), _ = setup.tries("L0/1")
    assert first.point == (0.0, 84.0, 0.0)
    setup.place("L0/1", first.point, SIZE, first.slot)
    low = setup.unit("L1/1")
    assert setup.hold.reason(low, UPRIGHT, (0.0, 41.0, 0.0)) is UnplacedReason.ZONE
    assert setup.hold.reason(low, UPRIGHT, (0.0, 34.0, 0.0)) is None
    # The box first, 3 cm from where the slot would be: the slot is refused.
    setup = Setup([{"article": crate()}, {"article": low_box(40, 40)}], truck())
    setup.place("L1/1", (0.0, 41.0, 0.0), (100.0, 40.0, 40.0))
    tries, why = setup.tries("L0/1")
    assert tries == []
    assert why == f"the space above the leg lines is taken{TOLERANCE_NOTE}"


def _slot(shift: float) -> StrapSlot:
    """The reference slot: the crate at y 84..164 under anchors at y 0 and 248, floor level."""
    return StrapSlot(
        x0=0.0,
        x1=240.0,
        y0=84.0,
        y1=164.0,
        top_z=200.0,
        stop=None,
        left_y=0.0,
        left_z=0.0,
        right_y=248.0,
        right_z=0.0,
        clamp_kg=0.0,
        shift_cm=shift,
    )


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
@pytest.mark.parametrize(
    ("y0", "y1", "height", "blocked"),
    [
        (44.0, 84.0, 40.0, True),  # flush beside it: the crate placed t left meets it
        (41.0, 81.0, 40.0, True),  # 3 cm beside it, less than t
        (34.0, 74.0, 40.0, False),  # 10 cm beside it, far under the leg line
        # Under the leg line with the crate in place (95.2 cm over its corner at y 40), above
        # it with the crate t further right (89.9 cm there).
        (40.0, 44.0, 92.0, True),
    ],
)  # fmt: skip
def test_a_neighbour_must_clear_the_slot_at_every_shift(y0: float, y1: float, height: float,
                                                         blocked: bool) -> None:  # fmt: skip
    t = _TOLERANCE.value
    assert _slot(t).blocks((0.0, y0, 0.0), (100.0, y1, height), None) is blocked
    if (y0, height) in ((44.0, 40.0), (41.0, 40.0), (40.0, 92.0)):
        # Without the tolerance (P2.89) the same box was allowed: the tolerance refuses it.
        assert _slot(0.0).blocks((0.0, y0, 0.0), (100.0, y1, height), None) is False


@pytest.mark.req("AR-04")
def test_a_column_30_cm_off_the_midpoint_is_refused() -> None:
    assert _count(30.0) == math.inf
    assert _count(0.0) == 3


@pytest.mark.req("AR-04")
def test_a_unit_placed_ordinarily_where_a_slot_was_is_no_slot_unit() -> None:
    setup = Setup([{"article": crate()}, {"article": low_box(80, 40, 6000)}], truck())
    (first, *_), _ = setup.tries("L0/1")
    setup.place("L0/1", first.point, SIZE, first.slot)
    assert setup.hold.slot_count == 1
    placed = list(setup.hold.placed)
    setup.hold.restore([])
    setup.hold.restore(placed)  # back to a state with the slot unit: it keeps its slot
    assert setup.hold.slot_count == 1
    crate_unit = setup.hold.placed[0]
    setup.hold.restore([])
    setup.hold.place(crate_unit)  # the same spot, but not from a slot candidate
    assert setup.hold.slot_count == 0
