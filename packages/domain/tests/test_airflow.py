"""Tests of the air-flow clearances of a reefer and their rule-set defaults (TE-03, ADR-0063)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from test_vehicle import reefer_data, van_data
from tlo_domain import vehicle as v
from tlo_domain.plan import HARD_CONSTRAINT_CODES, VIOLATION_REQUIREMENTS, ViolationCode
from tlo_domain.rules import load_default_rule_sets


@pytest.mark.req("TE-03")
def test_a_reefer_declares_its_air_gaps() -> None:
    data = reefer_data(airflow={"ceiling_cm": 22.5, "front_cm": 10, "walls_cm": 3})
    gaps = v.Vehicle.model_validate(data).airflow
    # A gap left out stays undeclared: the rule set's default applies to it (ADR-0063).
    assert gaps == v.AirflowClearances(ceiling_cm=22.5, front_cm=10, rear_cm=None, walls_cm=3)


@pytest.mark.req("TE-03")
@pytest.mark.parametrize(
    ("airflow", "message"),
    [
        ({"ceiling_cm": 240}, "no height"),
        ({"front_cm": 400, "rear_cm": 300}, "no length"),
        ({"walls_cm": 122.5}, "no width"),
        ({"ceiling_cm": -1}, "greater than or equal to 0"),
    ],
)  # fmt: skip
def test_air_gaps_must_leave_room_for_the_load(airflow: dict[str, float], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        v.Vehicle.model_validate(reefer_data(airflow=airflow))


@pytest.mark.req("TE-03")
def test_only_a_cooled_body_has_air_gaps() -> None:
    with pytest.raises(ValidationError, match="belong to a cooled body"):
        v.Vehicle.model_validate(van_data(airflow={"ceiling_cm": 20}))
    # A box body with temperature limits (a reefer container, for example) is cooled.
    cooled = van_data(body_temperature_min_c=-25, body_temperature_max_c=12,
                      airflow={"ceiling_cm": 20})  # fmt: skip
    assert v.Vehicle.model_validate(cooled).cooled


@pytest.mark.req("TE-03")
def test_the_default_rule_set_gives_flagged_air_gaps() -> None:
    defaults = load_default_rule_sets()["TLO-DEFAULTS"].airflow
    values = {name: getattr(defaults, name) for name in ("ceiling_cm", "front_cm", "rear_cm")}
    assert {name: s.value for name, s in values.items() if s} == {
        "ceiling_cm": 22.5,
        "front_cm": 10,
        "rear_cm": 10,
    }
    assert not any(s.verified for s in values.values() if s)


@pytest.mark.req("TE-03")
def test_blocking_the_air_flow_is_a_hard_constraint() -> None:
    assert ViolationCode.AIRFLOW in HARD_CONSTRAINT_CODES
    assert VIOLATION_REQUIREMENTS[ViolationCode.AIRFLOW] == ("TE-03",)
