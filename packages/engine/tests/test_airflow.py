"""Engine tests for the air-flow clearances of a reefer (plan step P2.37, TE-03, ADR-0063).

Acceptance criteria: property tests and a validator counterpart. The engine keeps the air gaps
free; every plan it returns passes the validator, which derives the gaps on its own
(ADR-0004).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, box, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.vehicle import Vehicle
from tlo_engine.airflow import Clearances, clearances, with_airflow
from tlo_engine.free_space import analyse_free_space
from tlo_validator import check_airflow


def reefer(airflow: dict[str, float] | None = None) -> dict[str, Any]:
    """A rear-loaded reefer truck 720 x 245 x 260 cm."""
    data = copy.deepcopy(TRUCK)
    data.update({"name": "Reefer", "body_type": "reefer", "atp_class": "FRC",
                 "body_temperature_min_c": -20, "body_temperature_max_c": 12,
                 "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 260}]})  # fmt: skip
    if airflow is not None:
        data["airflow"] = airflow
    return data


def inside(plan: Any, gaps: Clearances) -> bool:
    """True if every placed unit lies in the box the air gaps leave."""
    length, width, height = plan.vehicle.interior.as_tuple()
    for placement in plan.placements:
        b = plan.placed_box(placement)
        low, high = b.origin.as_tuple(), b.max_corner_cm
        if (low[0] < gaps.front_cm - 1e-4 or high[0] > length - gaps.rear_cm + 1e-4
                or low[1] < gaps.walls_cm - 1e-4 or high[1] > width - gaps.walls_cm + 1e-4
                or high[2] > height - gaps.ceiling_cm + 1e-4):  # fmt: skip
            return False
    return True


CRATE = box((120, 80, 100), 150, packaging={"type": "wooden_crate"},
            orientation={"this_side_up": True})  # fmt: skip


@pytest.mark.req("TE-03")
def test_a_reefer_without_data_keeps_the_default_gaps_free() -> None:
    plan = build([{"article": CRATE, "quantity": 12}], reefer())
    gaps = clearances(plan.vehicle, RULES)
    assert gaps == Clearances(22.5, 10, 10, 0)
    assert plan.placements
    assert inside(plan, gaps)
    # Two crates of 100 cm no longer stack under a 260 cm ceiling less 22.5 cm.
    assert all(p.position.z_cm == 0 for p in plan.placements)
    assert errors(plan) == []
    assert min(p.position.x_cm for p in plan.placements) == pytest.approx(10)


@pytest.mark.req("TE-03")
def test_declared_wall_gaps_shift_the_rows_off_the_walls() -> None:
    gaps = {"ceiling_cm": 20, "front_cm": 0, "rear_cm": 0, "walls_cm": 2.5}
    plan = build([{"article": CRATE, "quantity": 6}], reefer(gaps))
    assert len(plan.placements) == 6
    assert inside(plan, Clearances(20, 0, 0, 2.5))
    assert min(p.position.y_cm for p in plan.placements) == pytest.approx(2.5)
    assert errors(plan) == []


@pytest.mark.req("TE-03")
def test_other_bodies_keep_no_air_gaps() -> None:
    truck = Vehicle.model_validate(TRUCK)
    assert clearances(truck, RULES) is None
    assert with_airflow(truck, RULES) is truck
    zero = Vehicle.model_validate(reefer({"ceiling_cm": 0}))
    assert with_airflow(zero, RULES) is zero


@pytest.mark.req("TE-03", "CF-04")
def test_the_free_spaces_leave_the_air_gaps_out() -> None:
    plan = build([{"article": CRATE, "quantity": 2}], reefer())
    report = analyse_free_space(plan, RULES, COMPAT, ADR)
    assert report.spaces
    for space in report.spaces:
        assert space.box.max_corner_cm[2] <= 260 - 22.5 + 1e-4
        assert space.box.origin.x_cm >= 10 - 1e-4
        assert space.box.max_corner_cm[0] <= 710 + 1e-4


@pytest.mark.req("TE-03")
@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    ceiling=st.sampled_from([0, 10, 22.5, 40]), front=st.sampled_from([0, 10, 25]),
    rear=st.sampled_from([0, 10]), walls=st.sampled_from([0, 2.5, 5]),
    size=st.tuples(st.integers(30, 130), st.integers(30, 120), st.integers(20, 120)),
    count=st.integers(1, 12), declared=st.booleans(), seed=st.integers(0, 3),
)  # fmt: skip
def test_every_reefer_plan_keeps_its_air_gaps_free(
    ceiling: float, front: float, rear: float, walls: float, size: tuple[int, int, int],
    count: int, declared: bool, seed: int,
) -> None:  # fmt: skip
    airflow = ({"ceiling_cm": ceiling, "front_cm": front, "rear_cm": rear, "walls_cm": walls}
               if declared else None)  # fmt: skip
    vehicle = reefer(airflow)
    plan = build([{"article": box(size, 20), "quantity": count}], vehicle, seed=seed)
    gaps = clearances(plan.vehicle, RULES)
    assert gaps is not None
    assert inside(plan, gaps)
    assert errors(plan) == []
    assert [v for v in check_airflow(plan, RULES) if v.code == "airflow"] == []
    assert build([{"article": box(size, 20), "quantity": count}], vehicle,
                 seed=seed).to_json() == plan.to_json()  # fmt: skip
