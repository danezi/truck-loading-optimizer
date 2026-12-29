"""Validator tests for the air-flow clearances of a reefer (plan step P2.37, TE-03, ADR-0063).

The validator derives the air gaps itself from the vehicle and the rule set and reports every
unit that enters one; a reefer without declared gaps gets the flagged defaults.
"""

from __future__ import annotations

from typing import Any

import pytest
import test_securing as securing
from hypothesis import given
from hypothesis import strategies as st
from test_cargo import BOX_VAN, DEFAULTS, box, of, plan, unit
from tlo_domain.plan import Severity, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_validator import check_airflow
from tlo_validator.airflow import airflow_gaps

T = 1e-4
CUBE = box((100, 100, 100))


def reefer(**airflow: float) -> dict[str, Any]:
    """The 600 x 240 x 240 cm box truck as a reefer, with these gaps (none: defaults)."""
    data = {**BOX_VAN, "name": "Reefer", "body_type": "reefer"}
    if airflow:
        data["airflow"] = airflow
    return data


def errors(found: Any) -> list[str]:
    return [v.message for v in of(found, ViolationCode.AIRFLOW)]


@pytest.mark.req("TE-03")
def test_a_reefer_without_data_gets_the_flagged_defaults() -> None:
    found = check_airflow(plan([unit(CUBE, 10)], reefer()), DEFAULTS)
    assert [(v.code, v.severity) for v in found] == [
        (ViolationCode.ESTIMATED_DATA, Severity.WARNING)
    ]
    assert "ceiling 22.5 cm, front 10 cm, rear 10 cm" in found[0].message
    assert "no wall gap" in found[0].message


@pytest.mark.req("TE-03")
@pytest.mark.parametrize(
    ("position", "gap"),
    [((0, 0, 0), "front"), ((495, 0, 0), "rear"), ((10, 0, 117.5 + 0.01), "ceiling")],
)  # fmt: skip
def test_a_unit_in_a_default_gap_is_an_error(position: tuple[float, float, float],
                                             gap: str) -> None:  # fmt: skip
    found = check_airflow(plan([unit(CUBE, *position)], reefer()), DEFAULTS)
    assert errors(found) == [
        f"L0/1 block the {gap} air gap of "
        f"{ {'front': 10, 'rear': 10, 'ceiling': 22.5}[gap]:g} cm (TE-03)"
    ]
    assert of(found, ViolationCode.AIRFLOW)[0].unit_ids == ("L0/1",)


@pytest.mark.req("TE-03")
def test_touching_a_gap_passes_and_entering_it_fails() -> None:
    gaps = {"ceiling_cm": 40, "front_cm": 20, "rear_cm": 10, "walls_cm": 3}
    touching = [unit(CUBE, 20, 3, 0), unit(box((100, 100, 100)), 490, 137, 100)]
    assert check_airflow(plan(touching, reefer(**gaps)), DEFAULTS) == ()
    entering = [unit(CUBE, 20 - 0.01, 3, 0), unit(CUBE, 200, 3 - 0.01, 0),
                unit(CUBE, 400, 137 + 0.01, 0)]  # fmt: skip
    found = errors(check_airflow(plan(entering, reefer(**gaps)), DEFAULTS))
    assert found == ["L0/1 block the front air gap of 20 cm (TE-03)",
                     "L1/1 block the left wall air gap of 3 cm (TE-03)",
                     "L2/1 block the right wall air gap of 3 cm (TE-03)"]  # fmt: skip


@pytest.mark.req("TE-03")
def test_declared_zero_gaps_keep_no_gap_but_are_flagged() -> None:
    zero = reefer(ceiling_cm=0, front_cm=0, rear_cm=0, walls_cm=0)
    found = check_airflow(plan([unit(CUBE, 0)], zero), DEFAULTS)
    assert errors(found) == []
    assert [v.message for v in found] == [
        f"declared {name} air gap 0 cm is below the default {size:g} cm: check the body, or "
        "that the unit is off (TE-03)" for name, size in (("ceiling", 22.5), ("front", 10),
                                                         ("rear", 10))
    ]  # fmt: skip
    assert check_airflow(plan([unit(CUBE, 0)], BOX_VAN), DEFAULTS) == ()


@pytest.mark.req("TE-03")
def test_a_gap_left_out_takes_the_default() -> None:
    partial = reefer(ceiling_cm=30)
    found = check_airflow(plan([unit(CUBE, 0)], partial), DEFAULTS)
    assert errors(found) == ["L0/1 block the front air gap of 10 cm (TE-03)"]
    assert of(found, ViolationCode.ESTIMATED_DATA)[0].message == (
        "air-flow clearances partly declared: rule-set defaults used (front 10 cm, rear 10 cm); "
        "side walls assumed ribbed, no wall gap (TE-03)"
    )


@pytest.mark.req("TE-03")
def test_a_reefer_container_is_cooled_too() -> None:
    container = {**BOX_VAN, "body_temperature_min_c": -25, "body_temperature_max_c": 12}
    found = check_airflow(plan([unit(CUBE, 0)], container), DEFAULTS)
    assert errors(found) == ["L0/1 block the front air gap of 10 cm (TE-03)"]


@pytest.mark.req("TE-03")
def test_a_rule_set_without_defaults_is_reported_not_guessed() -> None:
    bare = DEFAULTS.model_copy(update={"airflow": type(DEFAULTS.airflow)()})
    found = check_airflow(plan([unit(CUBE, 0)], reefer()), bare)
    assert [v.code for v in found] == [ViolationCode.ESTIMATED_DATA] * 2
    assert "not checked: the rule set gives no ceiling, front, rear gap" in found[1].message


@pytest.mark.req("TE-03")
def test_a_message_names_at_most_five_units() -> None:
    row = [unit(box((50, 40, 50)), 0, 40 * i, 0) for i in range(6)]
    found = errors(check_airflow(plan(row, reefer()), DEFAULTS))
    assert found == ["L0/1, L1/1, L2/1, L3/1, L4/1 and 1 more block the front air gap of 10 cm "
                     "(TE-03)"]  # fmt: skip


@pytest.mark.req("TE-03", "AR-02")
def test_a_front_gap_leaves_no_headboard_blocking() -> None:
    # A tall unit against the headboard is blocked forwards; behind the air gap it is not.
    box_truck = {**securing.BOX, "body_type": "box"}
    assert "forward" not in securing.tipping([securing.unit(securing.TALL, 0, 80)], box_truck)
    no_gap = {**box_truck, "body_type": "reefer", "airflow": {"front_cm": 0}}
    assert "forward" not in securing.tipping([securing.unit(securing.TALL, 0, 80)], no_gap)
    gap = {**box_truck, "body_type": "reefer", "airflow": {"front_cm": 10}}
    assert "forward" in securing.tipping([securing.unit(securing.TALL, 10, 80)], gap)


@pytest.mark.req("TE-03")
@given(
    ceiling=st.floats(0, 100), front=st.floats(0, 200), rear=st.floats(0, 200),
    walls=st.floats(0, 100), declared=st.booleans(),
)  # fmt: skip
def test_the_gaps_lie_in_the_body_and_have_the_declared_sizes(
    ceiling: float, front: float, rear: float, walls: float, declared: bool
) -> None:
    rules: RuleSet = DEFAULTS
    gaps = {"ceiling_cm": ceiling, "front_cm": front, "rear_cm": rear, "walls_cm": walls}
    vehicle = plan([unit(box((10, 10, 10)), 290, 115, 0)],
                   reefer(**gaps) if declared else reefer()).vehicle  # fmt: skip
    found = dict(airflow_gaps(vehicle, rules))
    for low, high in found.values():
        assert all(0 <= low[i] <= high[i] for i in range(3))
        assert high <= (600, 240, 240)
    expected = gaps if declared else {"ceiling_cm": 22.5, "front_cm": 10, "rear_cm": 10,
                                      "walls_cm": 0}  # fmt: skip
    assert ("ceiling" in found) == (expected["ceiling_cm"] > 0)
    assert ("left wall" in found) == (expected["walls_cm"] > 0)
    if "front" in found:
        assert found["front"][1][0] == pytest.approx(expected["front_cm"])
