"""Tests for the engine's ergonomic criterion (plan step P2.34, ST-04, ADR-0060).

The engine never refuses a position for the placing height: it only prefers, among plans
otherwise equal, the one with the least mass-weighted hand height above the limits. The
validator reports the warnings on its own (``tlo_validator.ergonomics``).
"""

from __future__ import annotations

from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, SETS, TRUCK, VAN, box, build, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import Article
from tlo_domain.plan import Severity, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, build_plan, ergonomic_excess
from tlo_engine.geometry import Placed, placed_size
from tlo_validator import check_ergonomics


def placed(article: dict[str, Any], z: float, height: float) -> Placed:
    return Placed(unit_id="L0/1", article=Article.model_validate(article),
                  rotation=Rotation("+L+W+H"), low=(0.0, 0.0, z), size=(40.0, 30.0, height),
                  stop=None, rank=1)  # fmt: skip


@pytest.mark.req("ST-04")
def test_the_excess_weighs_the_height_above_the_limit_by_the_mass() -> None:
    # 8 kg with hands at 160 cm: 10 cm above 150 cm, 80 kg·cm.
    assert ergonomic_excess([placed(box((40, 30, 30), 8), 145, 30)], RULES) == 80
    assert ergonomic_excess([placed(box((40, 30, 30), 8), 135, 30)], RULES) == 0
    # 20 kg with hands at 120 cm: 10 cm above 110 cm.
    two = [placed(box((40, 30, 40), 20), 100, 40), placed(box((40, 30, 30), 8), 145, 30)]
    assert ergonomic_excess(two, RULES) == 200 + 80


@pytest.mark.req("ST-04")
def test_equipment_and_missing_limits_add_nothing() -> None:
    size = {"length_cm": 120, "width_cm": 80, "height_cm": 100}
    pallet = {**box((120, 80, 100), 300), "shape": {"kind": "pallet", "pallet_type": "eur",
                                                     "size": size}}  # fmt: skip
    assert ergonomic_excess([placed(pallet, 150, 100)], RULES) == 0
    assert ergonomic_excess([placed(box((40, 30, 30), 8), 200, 30)], SETS["EU-96-53"]) == 0
    assert ergonomic_excess([placed(box((40, 30, 30), 8), 135, 30)], RULES) == 0


@pytest.mark.req("ST-04")
def test_a_unit_above_the_manual_reference_should_go_lowest() -> None:
    # 30 kg with hands at 215 cm takes the heaviest band (110 cm): 30 x 105 kg·cm.
    assert ergonomic_excess([placed(box((40, 30, 30), 30), 200, 30)], RULES) == 3150
    # Above twice the reference it is moved with equipment.
    assert ergonomic_excess([placed(box((40, 30, 30), 51), 200, 30)], RULES) == 0


@pytest.mark.req("ST-04")
def test_stacking_high_costs_no_unit_and_gives_warnings_only() -> None:
    # Nine 8 kg crates, 240 x 160 x 80 cm: three per layer, so the third layer has hands at
    # 240 cm. Wide enough that the three-high stack stands (sideways 80 / 120 >= 0.6, AR-04).
    crate = box((240, 160, 80), 8, packaging={"type": "wooden_crate"},
                stacking={"max_levels": 4, "max_load_on_top_kg": 100})  # fmt: skip
    lines = [{"article": crate, "quantity": 9}]
    plan = build(lines)
    assert not plan.unplaced
    found = check_ergonomics(plan, RULES)
    assert found
    assert all(v.severity is Severity.WARNING for v in found)


@st.composite
def loads(draw: st.DrawFn) -> list[dict[str, Any]]:
    count = draw(st.integers(1, 4))
    return [{"article": box((draw(st.sampled_from([60, 120])), 80, draw(st.integers(30, 90))),
                            draw(st.floats(1, 25))),
             "quantity": draw(st.integers(1, 6))} for _ in range(count)]  # fmt: skip


@pytest.mark.req("ST-04")
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(lines=loads())
def test_the_engine_and_the_validator_agree_on_who_is_too_high(
    lines: list[dict[str, Any]],
) -> None:
    # N-version cross-check: a unit adds to the engine's excess exactly when the validator
    # warns about its height (the 25 kg reference warning aside).
    plan = build(lines, vehicle=TRUCK)
    warned = {u for v in check_ergonomics(plan, RULES)
              if v.code is ViolationCode.ERGONOMIC_HEIGHT and v.unit_of_measure == "cm"
              for u in v.unit_ids}  # fmt: skip
    by_id = {line.id: line.article for line in plan.load_list.lines}
    for p in plan.placements:
        article = by_id[p.unit_id.split("/")[0]]
        size = placed_size(article, p.rotation)
        unit = Placed(unit_id=p.unit_id, article=article, rotation=p.rotation,
                      low=(p.position.x_cm, p.position.y_cm, p.position.z_cm),
                      size=size, stop=None, rank=p.loading_rank)  # fmt: skip
        assert (ergonomic_excess([unit], RULES) > 0) is (p.unit_id in warned), p.unit_id


def searched(lines: list[dict[str, Any]], seed: int, iterations: int) -> Any:
    parameters = EngineParameters(starts=2, iterations=iterations)
    return build_plan(load_list(lines), Vehicle.model_validate(VAN), RULES, COMPAT, ADR,
                      seed=seed, parameters=parameters)  # fmt: skip


@pytest.mark.req("ST-04")
@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(lines=loads(), seed=st.integers(0, 2**31))
def test_the_search_with_the_criterion_stays_valid_and_never_loads_less(
    lines: list[dict[str, Any]], seed: int
) -> None:
    # The criterion is the search's last tie-break: the search keeps a plan only when the
    # loaded units and the objective are at least as good, so it never costs a unit.
    first = searched(lines, seed, iterations=0)
    improved = searched(lines, seed, iterations=4)
    assert errors(improved) == []
    assert len(improved.placements) >= len(first.placements)
    assert searched(lines, seed, iterations=4).model_dump_json() == improved.model_dump_json()
