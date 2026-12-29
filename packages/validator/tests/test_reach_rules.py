"""Tests for the validator's hand-reach and fork-reach rules (plan step P2.74, ADR-0068).

The validator reads the shared definition on its own (ADR-0004): a unit carried by hand needs a
free lane from the rear doors to a standing line within reach, and a bounded sideways shift; a
unit set by forks from the side lies within the declared (or assumed 120 cm) fork reach.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_cargo import ADR, BOX_VAN, COMPAT, DEFAULTS, box, of, plan, unit
from tlo_domain.article import Article
from tlo_domain.plan import ViolationCode
from tlo_validator.cargo import check_cargo
from tlo_validator.geometry import TOLERANCE_CM, Extent
from tlo_validator.reach import fork_reach_cm, lane_cm, rear_lane_free, standing_depth_cm

BODY = (600.0, 240.0, 240.0)
DOOR = [(0.0, 240.0)]


def article(mass: float) -> Article:
    return Article.model_validate(box(mass=mass))


LIGHT = article(20)  # carried by one loader (TLO-DEFAULTS reference 25 kg)
HEAVY = article(40)  # a team of two


def extent(x: float, y: float, size: tuple[float, float, float], z: float = 0.0) -> Extent:
    return Extent("u", (x, y, z), (x + size[0], y + size[1], z + size[2]))


@pytest.mark.req("ST-03")
def test_the_standing_depth_follows_the_posture() -> None:
    assert standing_depth_cm(50, 0, 50, LIGHT, DEFAULTS) == 60.0  # pushed on the floor
    assert standing_depth_cm(50, 50, 50, LIGHT, DEFAULTS) == 15.0  # held: 40 cm to the centre
    assert standing_depth_cm(50, 50, 50, HEAVY, DEFAULTS) == 0.0  # a team never holds at reach
    assert standing_depth_cm(40, 150, 40, LIGHT, DEFAULTS) == 10.0  # above the shoulder: 30 cm
    assert standing_depth_cm(40, 150, 40, HEAVY, DEFAULTS) == 0.0  # a team, at any height
    assert standing_depth_cm(120, 50, 50, LIGHT, DEFAULTS) == 0.0  # never negative


@pytest.mark.req("ST-03")
def test_the_lane_width_of_one_loader_and_of_a_team() -> None:
    assert lane_cm(30, LIGHT, DEFAULTS) == 60.0 - TOLERANCE_CM
    assert lane_cm(80, LIGHT, DEFAULTS) == 95.0 - TOLERANCE_CM
    assert lane_cm(80, HEAVY, DEFAULTS) == 120.0 - TOLERANCE_CM
    assert lane_cm(170, HEAVY, DEFAULTS) == 185.0 - TOLERANCE_CM  # never narrower than one
    assert lane_cm(80, HEAVY, None) == 95.0 - TOLERANCE_CM  # no rule set: no team reference


@pytest.mark.req("ST-05")
def test_forks_reach_120_cm_unless_declared() -> None:
    assert fork_reach_cm(None) == 120.0
    assert fork_reach_cm(200.0) == 200.0


@pytest.mark.req("ST-03", "AD-04")
@pytest.mark.parametrize(("gap", "free"), [(59.0, False), (61.0, True)])
def test_a_lane_narrower_than_60_cm_is_refused(gap: float, free: bool) -> None:
    target = extent(0, 0, (50, 40, 50))
    wall = [extent(300, gap, (50, 240 - gap, 240))]
    lane = lane_cm(40, LIGHT, DEFAULTS)
    assert rear_lane_free(target, wall, BODY, DOOR, 60.0, lane) is free


@pytest.mark.req("ST-03")
@pytest.mark.parametrize(("offset", "free"), [(24.0, True), (26.0, False)])
def test_the_sideways_shift_is_at_most_25_cm(offset: float, free: bool) -> None:
    wall = [extent(300, 60, (50, 180, 240))]
    target = extent(0, 60 - 40 + offset, (50, 40, 50))
    lane = lane_cm(40, LIGHT, DEFAULTS)
    assert rear_lane_free(target, wall, BODY, DOOR, 60.0, lane) is free


@pytest.mark.req("ST-03", "ST-04")
def test_a_unit_carried_into_a_closed_lane_is_a_loading_access_error() -> None:
    # A row of boxes across the body leaves a 64 cm gap at the left: a 50 cm box needs a lane
    # of 50 + 15 = 65 cm.
    row = [unit(box(), 300, y) for y in (64, 114, 164, 190)]
    found = check_cargo(plan([*row, unit(box(), 0)], BOX_VAN), COMPAT, ADR, DEFAULTS)
    assert [v.unit_ids[0] for v in of(found, ViolationCode.LOADING_ACCESS)] == ["L4/1"]
    # With the gap 66 cm wide, the loader walks in.
    row = [unit(box(), 300, y) for y in (66, 116, 166, 190)]
    found = check_cargo(plan([*row, unit(box(), 0)], BOX_VAN), COMPAT, ADR, DEFAULTS)
    assert of(found, ViolationCode.LOADING_ACCESS) == []


#: Only the left side opens: forks are the only way in for a heavy unit.
LEFT_ONLY: dict[str, Any] = {
    **BOX_VAN, "name": "Left only",
    "openings": [{"wall": "left", "width_cm": 600, "height_cm": 240}],
}  # fmt: skip

CRATE = box((80, 80, 80), 300, packaging={"type": "wooden_crate"})


@pytest.mark.req("ST-05")
@pytest.mark.parametrize(("reach", "errors"), [(None, 1), (150.0, 1), (200.0, 0)])
def test_forks_set_a_unit_down_within_their_reach(reach: float | None, errors: int) -> None:
    # The crate's far face is 160 cm from the left wall.
    loaded = plan([unit(CRATE, 0, 80)], LEFT_ONLY, openings=("left",), fork_reach=reach)
    found = check_cargo(loaded, COMPAT, ADR, DEFAULTS)
    assert len(of(found, ViolationCode.LOADING_ACCESS)) == errors


extents = st.builds(
    lambda x, y, z, dx, dy, dz: extent(x, y, (dx, dy, dz), z),
    st.integers(0, 550),
    st.integers(0, 200),
    st.integers(0, 200),
    st.integers(10, 150),
    st.integers(10, 150),
    st.integers(10, 150),
)


@pytest.mark.req("ST-03", "AD-04")
@given(target=extents, others=st.lists(extents, max_size=5), extra=extents,
       standing=st.sampled_from([0.0, 15.0, 60.0]))  # fmt: skip
@settings(max_examples=300, deadline=None)
def test_one_more_box_never_opens_a_lane(
    target: Extent, others: list[Extent], extra: Extent, standing: float
) -> None:
    lane = lane_cm(target.high[1] - target.low[1], LIGHT, DEFAULTS)
    with_extra = rear_lane_free(target, [*others, extra], BODY, DOOR, standing, lane)
    assert not with_extra or rear_lane_free(target, others, BODY, DOOR, standing, lane)


def mirror(e: Extent) -> Extent:
    return Extent(e.label, (e.low[0], BODY[1] - e.high[1], e.low[2]),
                  (e.high[0], BODY[1] - e.low[1], e.high[2]))  # fmt: skip


@pytest.mark.req("ST-03")
@given(target=extents, others=st.lists(extents, max_size=5))
@settings(max_examples=300, deadline=None)
def test_the_lane_is_the_same_in_the_mirrored_body(target: Extent, others: list[Extent]) -> None:
    lane = lane_cm(target.high[1] - target.low[1], LIGHT, DEFAULTS)
    straight = rear_lane_free(target, others, BODY, DOOR, 60.0, lane)
    mirrored = rear_lane_free(mirror(target), [mirror(o) for o in others], BODY, DOOR, 60.0, lane)
    assert straight is mirrored


@pytest.mark.req("ST-03")
def test_a_raised_ergonomic_threshold_keeps_the_shoulder_reach() -> None:
    threshold = DEFAULTS.ergonomics.max_hand_height_10_15kg_cm
    assert threshold is not None
    ergonomics = DEFAULTS.ergonomics.model_copy(
        update={"max_hand_height_10_15kg_cm": threshold.model_copy(update={"value": 175.0})}
    )
    raised = DEFAULTS.model_copy(update={"ergonomics": ergonomics})
    assert standing_depth_cm(40, 150, 40, LIGHT, raised) == 10.0


@pytest.mark.req("ST-03", "LI-04")
def test_the_band_covers_the_depth_of_the_unit() -> None:
    # Counter-example of the domain review: U on a support, E beside its place, C behind it.
    # The band to the standing line (20 cm) is empty, but the 20 cm shift happens while U
    # travels its own 40 cm depth: C and E leave no rigid path without lifting it over.
    body = (400.0, 240.0, 200.0)
    target = extent(0, 50, (40, 40, 40), 40)
    beside = extent(0, 90, (40, 30, 80))
    behind = extent(60, 50, (140, 20, 80))
    standing = standing_depth_cm(40, 40, 40, LIGHT, DEFAULTS)
    lane = lane_cm(40, LIGHT, DEFAULTS)
    assert standing == 20.0
    assert not rear_lane_free(target, [beside, behind], body, [(0.0, 240.0)], standing, lane)
    assert rear_lane_free(target, [beside], body, [(0.0, 240.0)], standing, lane)


@pytest.mark.req("AD-04")
def test_dangerous_goods_held_above_the_floor_need_a_straight_way_out() -> None:
    # A unit on a support, the straight corridor to the doors closed, a lane free beside it:
    # a loader could shift it out, but a leaking package is not lifted at reach (ADR-0068).
    goods = box(
        (40, 40, 40),
        20,
        categories=(),
        dangerous_goods={
            "un_number": "1993",
            "adr_class": "3",
            "labels": ["3"],
            "packing_group": "III",
        },
    )
    support = box((40, 40, 40), 20)
    units = [unit(support, 0, 0), unit(box((40, 40, 40), 20), 100, 0, 40),
             unit(goods, 0, 0, 40)]  # fmt: skip
    found = check_cargo(plan(units, BOX_VAN, openings=("rear",)), COMPAT, ADR, DEFAULTS)
    assert of(found, ViolationCode.DANGEROUS_GOODS, "accessible")
    units = [unit(support, 0, 0), unit(goods, 0, 0, 40)]
    found = check_cargo(plan(units, BOX_VAN, openings=("rear",)), COMPAT, ADR, DEFAULTS)
    assert not of(found, ViolationCode.DANGEROUS_GOODS, "accessible")
