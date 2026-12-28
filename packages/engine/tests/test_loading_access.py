"""Tests for the engine's loading access: side and top loading (plan step P2.35, ADR-0061).

The engine refuses a position without a free way in at the unit's rank (``no_way_in``) and
implements the corridors on its own; every plan it returns must pass the validator, whose
``loading_access`` error is the independent check (ADR-0004).
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import SIDE_DOOR_VAN, TRUCK, VAN, box, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_validator.cargo import ways_in

#: A curtainsider whose rear portal is much lower than its side openings.
LOW_PORTAL: dict[str, Any] = {
    **TRUCK, "name": "Low portal",
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 150},
                 {"wall": "left", "width_cm": 720, "height_cm": 260},
                 {"wall": "right", "width_cm": 720, "height_cm": 260}],
}  # fmt: skip

#: An open-top body: a rear door for low units and a roof opening over the front 300 cm.
OPEN_TOP: dict[str, Any] = {
    **TRUCK, "name": "Open top", "body_type": "box",
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 60}],
    "roof_openings": [{"length_cm": 300, "width_cm": 245}],
}  # fmt: skip

#: Both sides open over the full length, the rear closed.
SIDES: dict[str, Any] = {
    **TRUCK, "name": "Sides",
    "openings": [{"wall": "left", "width_cm": 720, "height_cm": 260},
                 {"wall": "right", "width_cm": 720, "height_cm": 260}],
}  # fmt: skip

CRATE = {"packaging": {"type": "wooden_crate"}, "orientation": {"this_side_up": True}}


@pytest.mark.req("ST-05")
def test_a_crate_too_high_for_the_rear_portal_comes_in_from_the_side() -> None:
    plan = build([{"article": box((160, 160, 158), 200, **CRATE), "quantity": 2}], LOW_PORTAL)
    assert len(plan.placements) == 2
    assert errors(plan) == []
    assert all(ways and "rear" not in ways for ways in ways_in(plan).values())


@pytest.mark.req("ST-05")
def test_an_open_top_body_takes_a_tall_unit_through_the_roof_only_under_the_opening() -> None:
    plan = build([{"article": box((100, 100, 100), 300, **CRATE), "quantity": 3}], OPEN_TOP)
    assert errors(plan) == []
    assert all(ways == ("top",) for ways in ways_in(plan).values())
    assert all(p.position.x_cm + 100 <= 300 + 1e-6 for p in plan.placements)
    # Units as wide as the body: three fill the 300 cm under the opening, a fourth would stand
    # behind it, too high for the rear door, and has no way in.
    four = build([{"article": box((100, 245, 100), 300, **CRATE), "quantity": 4}], OPEN_TOP)
    assert len(four.placements) == 3
    # The reason names the most frequent refusal; on the floor behind the opening, no way in.
    assert "no_way_in" in (four.unplaced[0].detail or "")


@pytest.mark.req("ST-05")
def test_a_side_door_van_loads_within_the_door_span() -> None:
    plan = build([{"article": box((60, 40, 40), 20, **CRATE), "quantity": 4}], SIDE_DOOR_VAN)
    assert errors(plan) == []
    for placement in plan.placements:
        assert 100 - 1e-6 <= placement.position.x_cm <= 250 - 60 + 1e-6
    assert all(ways for ways in ways_in(plan).values())


@pytest.mark.req("ST-03")
def test_a_rear_door_is_still_loaded_from_the_headboard_to_the_doors() -> None:
    plan = build([{"article": box((60, 40, 40), 20, **CRATE), "quantity": 20}], VAN)
    assert errors(plan) == []
    assert all("rear" in ways for ways in ways_in(plan).values())


VEHICLES = {"low portal": LOW_PORTAL, "open top": OPEN_TOP, "sides": SIDES,
            "side door van": SIDE_DOOR_VAN}  # fmt: skip


@pytest.mark.req("ST-03")
@pytest.mark.req("ST-05")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    vehicle=st.sampled_from(sorted(VEHICLES)),
    sizes=st.lists(
        st.tuples(st.integers(30, 120), st.integers(30, 100), st.integers(20, 120)),
        min_size=1,
        max_size=4,
    ),
    seed=st.integers(0, 5),
)
def test_every_engine_plan_has_a_way_in_for_each_unit_and_repeats(
    vehicle: str, sizes: list[tuple[int, int, int]], seed: int
) -> None:
    lines = [{"article": box(size, 30, **CRATE), "quantity": 3} for size in sizes]
    plan = build(lines, VEHICLES[vehicle], seed=seed)
    assert errors(plan) == []
    assert all(ways_in(plan)[p.unit_id] for p in plan.placements)
    assert build(lines, VEHICLES[vehicle], seed=seed).model_dump_json() == plan.model_dump_json()
