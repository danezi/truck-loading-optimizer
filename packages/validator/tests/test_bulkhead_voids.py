"""Validator tests for voids and securing at bulkhead faces (plan step P2.84, ADR-0069 §4).

Acceptance criteria: a void at a bulkhead face is reported like any other longitudinal void
(securing needed); the bulkhead never counts as blocking: the units against a face need their own
securing, sized with the rule set's coefficients; rows are summed per compartment.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_securing import BOX, RULES, box, plan, unit
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_validator.geometry import extents
from tlo_validator.securing import STANDARD_GRAVITY_M_S2 as G
from tlo_validator.securing import (
    Direction,
    HintKind,
    _Chains,
    _Placed,
    check_securing,
    find_gaps,
)
from tlo_validator.stacking import _Unit

#: The rule set's longest void left without a warning (cm), and the row total.
SINGLE = RULES.stowage.max_gap_cm.value if RULES.stowage.max_gap_cm else 0.0
#: One bulkhead B1, 6 cm thick, on a 50 cm grid from 200 to 400 cm.
T = 6.0


def reefer(rigid: bool = True, **equipment: Any) -> dict[str, Any]:
    """The 600 cm box truck as a two-compartment reefer."""
    data = copy.deepcopy(BOX)
    data.update({"body_type": "reefer", "atp_class": "FRC", "body_temperature_min_c": -25,
                 "body_temperature_max_c": 12})  # fmt: skip
    data["equipment"] = {**data["equipment"], **equipment}
    data["multi_temperature"] = {
        "bulkheads": [{"label": "B1", "min_x_cm": 200, "max_x_cm": 400, "step_cm": 50,
                       "thickness_cm": T, "rigid": rigid}],
        "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
                  {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
    }  # fmt: skip
    return data


def bplan(units: list[dict[str, Any]], at: float = 200, **vehicle: Any) -> LoadPlan:
    """The units in the reefer with B1 at ``at``."""
    data = plan(units, BOX).model_dump(mode="json")
    data["vehicle"] = reefer(**vehicle)
    data["bulkhead_positions_cm"] = [at]
    return LoadPlan.model_validate(data)


CUBE = box((100, 100, 100), 200)
Y = 70.0  # centred across the 240 cm width


def found(p: LoadPlan, code: ViolationCode, rules: Any = RULES) -> list[Any]:
    return [v for v in check_securing(p, rules).violations if v.code is code]


@pytest.mark.req("AR-03", "TE-02")
@pytest.mark.parametrize("rigid", [True, False])
def test_a_void_in_front_of_a_bulkhead_is_reported_with_a_securing_hint(rigid: bool) -> None:
    # The unit ends at 100 cm, the bulkhead's front face is at 200 cm: a 100 cm void.
    p = bplan([unit(CUBE, 0, Y)], rigid=rigid)
    gaps = [g for g in find_gaps(p, SINGLE) if g.bulkhead == "B1"]
    assert [(g.direction, g.size_cm, g.towards, g.wall) for g in gaps] == [
        (Direction.REARWARD, pytest.approx(100.0), "bulkhead B1", None)]  # fmt: skip
    report = check_securing(p, RULES)
    hints = [h.kind for h in report.hints if h.gap.bulkhead == "B1"]
    assert hints == [HintKind.LASH_DIRECTLY]
    voids = [v for v in report.violations if v.code is ViolationCode.VOID
             and "bulkhead B1" in v.message]  # fmt: skip
    assert len(voids) == 1
    assert voids[0].unit_ids == ("L0/1",)
    assert "the bulkhead holds nothing" in voids[0].message


@pytest.mark.req("AR-03", "TE-02")
@pytest.mark.req("AR-06")
def test_with_rails_a_void_too_small_for_a_bar_is_lashed_never_a_dunnage_bag() -> None:
    # A 16 cm void would get a dunnage bag against a wall; against a bulkhead never. Rails alone
    # no longer give a bar (ADR-0084 section 7): the void is too small for one, so lash directly.
    p = bplan([unit(CUBE, 84, Y)], has_rails=True)
    report = check_securing(p, RULES)
    assert [h.kind for h in report.hints if h.gap.bulkhead] == [HintKind.LASH_DIRECTLY]
    message = next(v.message for v in report.violations if "bulkhead B1" in v.message
                   and v.code is ViolationCode.VOID)  # fmt: skip
    assert "no locking bar: a 16 cm void is too small for a bar" in message


@pytest.mark.req("AR-03", "TE-02")
def test_a_void_behind_a_bulkhead_is_measured_from_its_back_face() -> None:
    p = bplan([unit(CUBE, 200 + T + 30, Y)])
    gaps = [g for g in find_gaps(p, SINGLE) if g.bulkhead == "B1"]
    assert [(g.direction, g.size_cm) for g in gaps] == [(Direction.FORWARD, pytest.approx(30.0))]


@pytest.mark.req("AR-02", "AR-05", "TE-02")
def test_units_against_a_face_need_their_own_securing_sized_by_the_rule_set() -> None:
    # In front: 5 cm from the front face, pushed rearward when the truck accelerates.
    front = bplan([unit(CUBE, 95, Y)])
    rearward = RULES.accelerations.rearward_g.value  # type: ignore[union-attr]
    [warning] = [v for v in found(front, ViolationCode.BLOCKING_CAPACITY) if "B1" in v.message]
    assert warning.severity is Severity.WARNING
    assert warning.unit_ids == ("L0/1",)
    assert warning.measured == pytest.approx(G * 200 * rearward)
    assert f"{rearward:g} g rearward" in warning.message
    assert "front face" in warning.message
    # Behind: touching the back face, pushed forward when braking.
    behind = bplan([unit(CUBE, 200 + T, Y)])
    forward = RULES.accelerations.forward_g.value  # type: ignore[union-attr]
    [warning] = [v for v in found(behind, ViolationCode.BLOCKING_CAPACITY) if "B1" in v.message]
    assert warning.measured == pytest.approx(G * 200 * forward)
    assert f"{forward:g} g forward" in warning.message


@pytest.mark.req("AR-02", "AR-05", "TE-02")
def test_the_whole_chain_and_what_rests_on_it_push_on_the_face() -> None:
    units = [unit(CUBE, 200 + T, Y), unit(CUBE, 300 + T, Y), unit(CUBE, 400 + T, Y),
             unit(CUBE, 300 + T, Y, 100)]  # fmt: skip
    [warning] = [v for v in found(bplan(units), ViolationCode.BLOCKING_CAPACITY)
                 if "B1" in v.message]  # fmt: skip
    assert warning.unit_ids == ("L0/1", "L1/1", "L2/1", "L3/1")
    forward = RULES.accelerations.forward_g.value  # type: ignore[union-attr]
    assert warning.measured == pytest.approx(G * 800 * forward)


@pytest.mark.req("AR-01", "TE-02")
def test_without_a_coefficient_the_securing_cannot_be_sized() -> None:
    accelerations = RULES.accelerations.model_copy(update={"forward_g": None})
    rules = RULES.model_copy(update={"accelerations": accelerations})
    messages = [v.message for v in found(bplan([unit(CUBE, 200 + T, Y)]),
                                         ViolationCode.BLOCKING_CAPACITY, rules)
                if "B1" in v.message]  # fmt: skip
    assert messages == ["bulkhead B1 is not a blocking surface and the rule set gives no forward "
                        "coefficient: the securing of the units against its back face cannot be "
                        "sized (AR-01, DM-03)"]  # fmt: skip


@pytest.mark.req("AR-04", "TE-02")
def test_a_unit_that_can_tip_is_not_blocked_by_a_bulkhead() -> None:
    slim = box((50, 50, 200), 100)
    against_bulkhead = found(bplan([unit(slim, 200 + T, Y)]), ViolationCode.TIPPING)
    assert any("tip forward" in v.message and "not against bulkhead B1" in v.message
               for v in against_bulkhead)  # fmt: skip
    at_headboard = found(bplan([unit(slim, 0, Y)]), ViolationCode.TIPPING)
    assert not any("tip forward" in v.message for v in at_headboard)


@pytest.mark.req("AR-02", "TE-02")
def test_no_blocking_chain_crosses_a_bulkhead() -> None:
    # Units on both sides of a very thin bulkhead touch it: none is held through it.
    p = bplan([unit(CUBE, 0, Y), unit(CUBE, 100, Y), unit(CUBE, 200 + T, Y)])
    report = check_securing(p, RULES)
    headboard = [v for v in report.violations if v.code is ViolationCode.BLOCKING_CAPACITY
                 and "headboard" in v.message]  # fmt: skip
    assert all("L2/1" not in v.unit_ids for v in headboard)
    # Three touching units from the headboard: the third is held through the other two, unless
    # a bulkhead of any thickness stands between the second and the third.
    touching = plan([unit(CUBE, 0, Y), unit(CUBE, 100, Y), unit(CUBE, 200, Y)], BOX)
    units = [_Placed(_Unit(b, pl, touching.unit(b.label).article), (0.0, 0.0, 0.0))
             for b, pl in zip(sorted_boxes(touching), touching.loading_sequence(),
                              strict=True)]  # fmt: skip
    third = next(u for u in units if u.label == "L2/1")
    assert _Chains(units, touching.vehicle, 0.0).held(third, Direction.FORWARD)
    split = _Chains(units, touching.vehicle, 0.0, [("B1", 200.0, 200.0)])
    assert not split.held(third, Direction.FORWARD)


def sorted_boxes(p: LoadPlan) -> list[Any]:
    """The plan's boxes in loading order."""
    by_label = {b.label: b for b in extents(p)}
    return [by_label[pl.unit_id] for pl in p.loading_sequence()]


@pytest.mark.req("AR-03", "TE-02")
def test_rows_are_summed_per_compartment() -> None:
    # 8 cm of voids in each compartment: under the 15 cm row limit in each, 22 cm over the whole
    # length with the slab counted, which the old row sum would have reported.
    split = [unit(box((96, 100, 100)), 0, Y), unit(box((96, 100, 100)), 100, Y),
             unit(box((194, 100, 100)), 206, Y), unit(box((192, 100, 100)), 404, Y)]  # fmt: skip
    rows = [v for v in found(bplan(split), ViolationCode.VOID) if "row of" in v.message]
    assert rows == []
    # 16 cm in the rear compartment alone: reported, for that compartment's units only.
    rear = [unit(box((182, 100, 100)), 206, Y), unit(box((196, 100, 100)), 394, Y)]
    rows = [v for v in found(bplan(rear), ViolationCode.VOID) if "row of" in v.message]
    assert len(rows) == 1
    assert rows[0].measured == pytest.approx(16.0)


@pytest.mark.req("AR-03", "TE-02")
def test_a_unit_named_like_the_bulkhead_keeps_its_own_voids() -> None:
    p = bplan([unit(CUBE, 0, Y), unit(CUBE, 200 + T + 30, Y)])
    data = p.model_dump(mode="json")
    data["load_list"]["lines"][0]["id"] = "B1"
    data["placements"][0]["unit_id"] = "B1/1"
    renamed = LoadPlan.model_validate(data)
    gaps = find_gaps(renamed, SINGLE)
    assert {(g.unit_id, g.towards) for g in gaps if g.bulkhead} == {
        ("B1/1", "bulkhead B1"), ("L1/1", "bulkhead B1")}  # fmt: skip


@given(at=st.sampled_from([200, 250, 300, 350, 400]),
       xs=st.lists(st.integers(0, 50), min_size=1, max_size=5))  # fmt: skip
@settings(max_examples=40, deadline=None)
@pytest.mark.req("AR-03", "TE-02")
def test_bulkhead_gaps_are_positive_and_never_name_a_bulkhead_as_a_unit(
    at: int, xs: list[int]
) -> None:
    units = []
    cursor = 0.0
    for step in xs:
        x = cursor + step
        if x < at < x + 50 or x < at + T < x + 50 or at <= x < at + T:
            x = at + T  # never inside the slab
        if x + 50 > 600:
            break
        units.append(unit(box((50, 50, 50)), x, Y))
        cursor = x + 50
    if not units:
        return
    p = bplan(units, at)
    labels = {pl.unit_id for pl in p.placements}
    for gap in find_gaps(p, SINGLE):
        assert gap.size_cm > SINGLE
        assert gap.wall is None or gap.bulkhead is None
        assert gap.unit_id in labels
    for violation in check_securing(p, RULES).violations:
        assert set(violation.unit_ids) <= labels


@pytest.mark.req("AR-03", "TE-02")
def test_without_a_layout_no_void_names_a_bulkhead() -> None:
    p = plan([unit(CUBE, 0, Y)], BOX)
    assert all(g.bulkhead is None for g in find_gaps(p, SINGLE))


def face(p: LoadPlan, side: str, rules: Any = RULES, label: str = "B1") -> list[Any]:
    """The blocking warnings at one face of a bulkhead."""
    return [v for v in found(p, ViolationCode.BLOCKING_CAPACITY, rules)
            if f"bulkhead {label} " in v.message and side in v.message]  # fmt: skip


@pytest.mark.req("AR-02", "AR-05", "TE-02")
def test_an_upper_unit_pushing_through_another_upper_unit_counts_at_the_face() -> None:
    # A touches the back face and carries A_top; B stands 20 cm behind A and carries B_top,
    # which touches A_top only: B_top pushes on the face through A_top and A.
    a = unit(CUBE, 200 + T, Y)
    a_top = unit(CUBE, 200 + T, Y, 100)
    b = unit(box((86, 100, 100), 200), 320 + T, Y)
    b_top = unit(CUBE, 300 + T, Y, 100)
    [warning] = face(bplan([a, a_top, b, b_top]), "back face")
    assert warning.unit_ids == ("L0/1", "L1/1", "L3/1")


def two_bulkheads(units: list[dict[str, Any]]) -> LoadPlan:
    """The units in a three-compartment reefer, B1 at 200 cm and B2 at 400 cm."""
    data = plan(units, BOX).model_dump(mode="json")
    vehicle = reefer()
    vehicle["multi_temperature"]["bulkheads"] = [
        {"label": "B1", "min_x_cm": 150, "max_x_cm": 250, "step_cm": 50, "thickness_cm": T,
         "rigid": True},
        {"label": "B2", "min_x_cm": 350, "max_x_cm": 450, "step_cm": 50, "thickness_cm": T,
         "rigid": True}]  # fmt: skip
    vehicle["multi_temperature"]["bands"].append(
        {"label": "fresh", "temperature_min_c": 8, "temperature_max_c": 12}
    )
    data["vehicle"] = vehicle
    data["bulkhead_positions_cm"] = [200, 400]
    return LoadPlan.model_validate(data)


@pytest.mark.req("AR-02", "AR-03", "TE-02")
def test_the_middle_compartment_is_bounded_by_both_bulkheads() -> None:
    # Two touching units fill the middle compartment from B1's back face to B2's front face.
    middle = two_bulkheads([unit(box((94, 100, 100), 200), 200 + T, Y),
                            unit(CUBE, 300, Y)])  # fmt: skip
    [back] = face(middle, "back face")
    [front] = face(middle, "front face", label="B2")
    assert back.unit_ids == front.unit_ids == ("L0/1", "L1/1")
    assert face(middle, "front face") == []  # nothing in front of B1
    assert [g for g in find_gaps(middle, SINGLE) if g.bulkhead] == []
    # One unit in the middle: a void to each face, both named.
    alone = two_bulkheads([unit(CUBE, 250, Y)])
    gaps = sorted((g.direction.value, g.towards, g.size_cm)
                  for g in find_gaps(alone, SINGLE) if g.bulkhead)  # fmt: skip
    assert gaps == [("forward", "bulkhead B1", pytest.approx(44.0)),
                    ("rearward", "bulkhead B2", pytest.approx(50.0))]  # fmt: skip


@pytest.mark.req("AR-03", "AR-04", "TE-02")
def test_a_rolling_unit_towards_a_bulkhead_is_chocked() -> None:
    drum = {"reference": "D", "designation": "Drum", "gross_mass_kg": 200,
            "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 100,
                      "axis": "longitudinal"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    # Turned across the vehicle: it rolls along the length, 40 cm to the front face.
    report = check_securing(bplan([unit(drum, 100, Y, 0, "-W+L+H")]), RULES)
    assert [h.kind for h in report.hints if h.gap.bulkhead] == [HintKind.CHOCKS]


@pytest.mark.req("AR-02", "TE-02")
def test_friction_alone_can_hold_the_units_at_a_face() -> None:
    # Floor friction 0.9 with f_mu 0.75 and c_z 1.0: a credit of 0.675 g.
    data = bplan([unit(CUBE, 95, Y), unit(CUBE, 200 + T, Y)]).model_dump(mode="json")
    data["vehicle"]["floor"] = {"friction_coefficient": 0.9}
    grippy = LoadPlan.model_validate(data)
    # 0.9 x 0.75 = 0.675 >= 0.5 g rearward: no securing needed at the front face.
    assert face(grippy, "front face") == []
    forward = RULES.accelerations.forward_g.value  # type: ignore[union-attr]
    [back] = face(grippy, "back face")
    assert back.measured == pytest.approx(G * 200 * (forward - 0.9 * 0.75))


@pytest.mark.req("AR-02", "DM-03", "TE-02")
def test_without_the_longest_void_the_nearest_units_rest_against_the_face() -> None:
    stowage = RULES.stowage.model_copy(update={"max_gap_cm": None})
    rules = RULES.model_copy(update={"stowage": stowage})
    p = bplan([unit(CUBE, 0, Y), unit(box((50, 100, 100), 200), 140, Y, 0)])
    [warning] = face(p, "front face", rules)
    assert warning.unit_ids == ("L1/1",)


@given(left=st.lists(st.integers(0, 40), max_size=3),
       right=st.lists(st.integers(0, 40), max_size=3),
       at=st.sampled_from([200, 300, 400]))  # fmt: skip
@settings(max_examples=60, deadline=None)
@pytest.mark.req("AR-02", "TE-02")
def test_a_bulkhead_never_blocks_and_every_unit_at_a_face_is_named(
    left: list[int], right: list[int], at: int
) -> None:
    # Units of 50 cm packed towards the bulkhead from both sides with random small voids.
    units, fronts, backs = [], [], []
    cursor = float(at)
    for step in left:
        x = cursor - step - 50
        if x < 0:
            break
        units.append(unit(box((50, 50, 50)), x, Y))
        fronts.append((len(units) - 1, at - (x + 50)))
        cursor = x
    cursor = float(at) + T
    for step in right:
        x = cursor + step
        if x + 50 > 600:
            break
        units.append(unit(box((50, 50, 50)), x, Y))
        backs.append((len(units) - 1, x - at - T))
        cursor = x + 50
    if not units:
        return
    p = bplan(units, at)
    report = [v for v in check_securing(p, RULES).violations
              if v.code is ViolationCode.BLOCKING_CAPACITY]  # fmt: skip
    in_front = {f"L{i}/1" for i, _ in fronts}
    behind = {f"L{i}/1" for i, _ in backs}
    for v in report:
        if "headboard" in v.message:
            assert not set(v.unit_ids) & behind  # nothing is held through the bulkhead
        if "rear wall" in v.message or "doors" in v.message:
            assert not set(v.unit_ids) & in_front
    for side, near in (("front face", fronts), ("back face", backs)):
        named = {u for v in face(p, side) for u in v.unit_ids}
        for i, gap in near:
            if gap <= SINGLE:
                assert f"L{i}/1" in named
