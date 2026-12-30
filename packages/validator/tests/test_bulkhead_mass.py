"""Validator tests for the mass of movable bulkheads (plan step P2.82, ADR-0069 section 3).

Acceptance criteria: a bulkhead in the tare shifts load between the axles as a pure moment from
where it was weighed to where it is set; an unknown weighing position takes the worse end of the
range; a bulkhead outside the tare is payload; during loading a bulkhead counts from the unit it
is set before. Hand-calculated with the lever rule (spec §5.2).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_axles import RULES, plan, unit
from test_axles import box as heavy
from test_cargo import BOX_VAN
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_validator.axles import check_axles, load_states, loading_progress, support_loads
from tlo_validator.distribution import LoadDistribution
from tlo_validator.geometry import check_geometry

T = 1e-6


def reefer(**extra: Any) -> dict[str, Any]:
    """The box van as a reefer: frozen in front, chilled behind, one bulkhead 200 to 400 cm.

    Defined here, not imported: the engine's tests have a module of the same name.
    """
    data = copy.deepcopy(BOX_VAN)
    data.update({"body_type": "reefer", "atp_class": "FRC", "body_temperature_min_c": -25,
                 "body_temperature_max_c": 12})  # fmt: skip
    data["multi_temperature"] = {
        "bulkheads": [{"label": "B1", "min_x_cm": 200, "max_x_cm": 400, "step_cm": 50,
                       "thickness_cm": 6}],
        "bands": [{"label": "frozen", "temperature_min_c": -20, "temperature_max_c": -18},
                  {"label": "chilled", "temperature_min_c": 2, "temperature_max_c": 6}],
    }  # fmt: skip
    data.update(extra)
    return data


#: The reefer's axles: front at -100 cm (tare 3500 kg), rear at 400 cm (tare 2500 kg).
SPAN = 500.0


def vehicle(mass: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
    data = reefer(**extra)
    if mass is not None:
        data["multi_temperature"]["bulkheads"][0]["mass"] = mass
    return data


def mplan(units: list[dict[str, Any]], mass: dict[str, Any] | None, at: float = 300,
          **extra: Any) -> LoadPlan:  # fmt: skip
    """The units in the reefer with bulkhead B1 at ``at`` (6 cm thick) of the given mass."""
    data = plan(units, BOX_VAN).model_dump(mode="json")
    data["vehicle"] = vehicle(mass, **extra)
    data["bulkhead_positions_cm"] = [at]
    return LoadPlan.model_validate(data)


def rear_share(x: float) -> float:
    return (x + 100) / SPAN


#: One 1000 kg unit in front of the bulkhead, its centre at 50 cm: 300 kg rear, 700 kg front.
FRONT_UNIT = [unit(heavy(1000), 0, 70)]
BASE = {"f": 3500 + 700, "r": 2500 + 300}


def axle_loads(p: LoadPlan) -> dict[str, float]:
    return {s.label: s.load_kg for s in support_loads(p, RULES)}


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_in_the_tare_moves_load_as_a_pure_moment() -> None:
    # Set at 300 cm (centre 303), weighed with its centre at 203 cm: 100 kg moved 100 cm back.
    p = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True, "tare_cog_x_cm": 203})
    moved = 100 * (rear_share(303) - rear_share(203))
    assert moved == pytest.approx(20.0)
    assert axle_loads(p) == pytest.approx({"f": BASE["f"] - moved, "r": BASE["r"] + moved})
    state = load_states(p)[0]
    assert dict(state.support_loads_kg) == pytest.approx(
        {"vehicle f": BASE["f"] - moved, "vehicle r": BASE["r"] + moved})  # fmt: skip
    # The load state stays the goods: mass and centre of gravity without the bulkhead.
    assert state.mass_kg == pytest.approx(1000.0)
    assert state.centre_of_gravity_cm[0] == pytest.approx(50.0)


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_in_the_tare_where_it_was_weighed_changes_nothing() -> None:
    p = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True, "tare_cog_x_cm": 303})
    assert axle_loads(p) == pytest.approx(BASE)


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_outside_the_tare_is_payload() -> None:
    p = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": False})
    rear = 100 * rear_share(303)
    assert axle_loads(p) == pytest.approx({"f": BASE["f"] + 100 - rear, "r": BASE["r"] + rear})
    # 5950 kg of goods and the 100 kg bulkhead exceed the 6000 kg payload.
    over = mplan([unit(heavy(5950, (100, 100, 100)), 0, 70)],
                 {"mass_kg": 100, "in_tare": False})  # fmt: skip
    found = [v.message for v in check_axles(over, RULES) if v.code is ViolationCode.PAYLOAD]
    assert any("the load weighs up to 6050 kg, above the payload of 6000 kg" in m for m in found)
    inside = mplan([unit(heavy(5950, (100, 100, 100)), 0, 70)],
                   {"mass_kg": 100, "in_tare": True, "tare_cog_x_cm": 303})  # fmt: skip
    assert not [v for v in check_axles(inside, RULES) if v.code is ViolationCode.PAYLOAD]


@pytest.mark.req("RE-03", "TE-02")
def test_a_bulkhead_outside_the_tare_counts_in_the_load_curve() -> None:
    curve = [{"x_cm": 0, "max_payload_kg": 1050}, {"x_cm": 600, "max_payload_kg": 1050}]
    outside = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": False}, load_curve=curve)
    found = [v.message for v in check_axles(outside, RULES)
             if v.code is ViolationCode.LOAD_CURVE]  # fmt: skip
    assert len(found) == 1
    assert "the load weighs up to 1100 kg" in found[0]
    inside = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True, "tare_cog_x_cm": 203},
                   load_curve=curve)  # fmt: skip
    assert not [v for v in check_axles(inside, RULES) if v.code is ViolationCode.LOAD_CURVE]


@pytest.mark.req("RE-01", "TE-02")
def test_an_unknown_tare_position_takes_the_worse_end_of_the_range() -> None:
    # Weighed anywhere in the 600 cm cargo space (ADR-0071), not only on its rail.
    unknown = axle_loads(mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True}))
    ends = [axle_loads(mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True,
                                          "tare_cog_x_cm": x})) for x in (0, 600)]  # fmt: skip
    for label in ("f", "r"):
        assert unknown[label] == pytest.approx(max(end[label] for end in ends))


@given(at=st.sampled_from([200, 250, 300, 350, 400]), weighed=st.floats(0, 600),
       mass=st.floats(1, 500), x=st.floats(0, 500))  # fmt: skip
@settings(max_examples=60, deadline=None)
@pytest.mark.req("RE-01", "TE-02")
def test_an_unknown_tare_position_is_never_less_strict_than_any_known_one(
    at: float, weighed: float, mass: float, x: float
) -> None:
    units = [unit(heavy(800), x, 70)]
    unknown = mplan(units, {"mass_kg": mass, "in_tare": True}, at)
    known = mplan(units, {"mass_kg": mass, "in_tare": True, "tare_cog_x_cm": weighed}, at)
    worst, one = axle_loads(unknown), axle_loads(known)
    for label in ("f", "r"):
        assert worst[label] >= one[label] - T

    # Every violation found with the known position is found with the unknown one too.
    def kinds(p: LoadPlan) -> set[ViolationCode]:
        return {v.code for v in check_axles(p, RULES)}

    assert kinds(known) <= kinds(unknown)


@pytest.mark.req("RE-01", "TE-02")
def test_the_bulkhead_stays_in_every_state_after_a_stop() -> None:
    units = [unit(heavy(600), 0, 70, stop=2), unit(heavy(400), 400, 70, stop=1)]
    p = mplan(units, {"mass_kg": 100, "in_tare": False})
    states = load_states(p)
    assert [s.label for s in states] == ["full load", "after stop S1"]
    left = dict(states[1].support_loads_kg)
    rear = 100 * rear_share(303) + 600 * rear_share(50)
    assert left["vehicle r"] == pytest.approx(2500 + rear)
    assert states[1].mass_kg == pytest.approx(600.0)


@pytest.mark.req("RE-01", "SI-05", "TE-02")
def test_during_loading_a_bulkhead_counts_from_the_unit_it_is_set_before() -> None:
    # Step 1 loads the front unit; the bulkhead is set before step 2, the unit behind it.
    units = [unit(heavy(1000), 0, 70), unit(heavy(500), 400, 70)]
    p = mplan(units, {"mass_kg": 100, "in_tare": False})
    steps = loading_progress(p, RULES)
    first = {s.label: s.load_kg for s in steps[0].supports}
    assert first == pytest.approx(BASE)
    last = {s.label: s.load_kg for s in steps[1].supports}
    assert last == pytest.approx(axle_loads(p))
    assert steps[1].mass_kg == pytest.approx(1500.0)


@pytest.mark.req("RE-01", "SI-05", "TE-02")
def test_a_bulkhead_set_after_loading_is_in_no_loading_step() -> None:
    p = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": False})
    steps = loading_progress(p, RULES)
    assert {s.label: s.load_kg for s in steps[0].supports} == pytest.approx(BASE)
    assert axle_loads(p) != pytest.approx(BASE)


@pytest.mark.req("RE-01", "TE-02")
def test_a_bulkhead_without_a_declared_mass_is_flagged_and_not_modelled() -> None:
    p = mplan(FRONT_UNIT, None)
    assert axle_loads(p) == pytest.approx(BASE)
    messages = [v.message for v in check_geometry(p)]
    assert any(m.startswith("mass of bulkhead B1 not declared") for m in messages)
    assert not any("tare position" in m for m in messages)


@pytest.mark.req("RE-01", "TE-02")
def test_an_unknown_tare_position_is_flagged() -> None:
    unknown = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True})
    messages = [v.message for v in check_geometry(unknown)]
    expected = "tare position of bulkhead B1 unknown: the worse end of the cargo space (0 to 600"
    assert any(m.startswith(expected) for m in messages)
    assert not any("not declared" in m for m in messages)
    known = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": True, "tare_cog_x_cm": 203})
    assert not any("tare position" in v.message or "not declared" in v.message
                   for v in check_geometry(known))  # fmt: skip


def test_the_reefer_helper_is_not_changed_by_the_mass() -> None:
    before = copy.deepcopy(reefer())
    vehicle({"mass_kg": 1, "in_tare": False})
    assert reefer() == before


@pytest.mark.req("RE-01", "TE-02")
def test_an_unknown_tare_inclusion_counts_the_bulkhead_in_the_payload() -> None:
    goods = [unit(heavy(5950, (100, 100, 100)), 0, 70)]
    found = check_axles(mplan(goods, {"mass_kg": 100, "tare_cog_x_cm": 303}), RULES)
    assert any("the load weighs up to 6050 kg" in v.message for v in found
               if v.code is ViolationCode.PAYLOAD)  # fmt: skip
    messages = [v.message for v in check_geometry(mplan(FRONT_UNIT, {"mass_kg": 100}))]
    assert any(m.startswith("whether the registered tare includes bulkhead B1 is unknown: both "
                            "cases are checked") for m in messages)  # fmt: skip


@given(at=st.sampled_from([200, 250, 300, 350, 400]), weighed=st.floats(0, 600),
       mass=st.floats(1, 2000), x=st.floats(0, 500), goods_kg=st.floats(1, 6000))  # fmt: skip
@settings(max_examples=60, deadline=None)
@pytest.mark.req("RE-01", "TE-02")
def test_an_unknown_tare_inclusion_is_never_less_strict_than_either_case(
    at: float, weighed: float, mass: float, x: float, goods_kg: float
) -> None:
    units = [unit(heavy(goods_kg), x, 70)]

    def codes(declared: dict[str, Any]) -> set[ViolationCode]:
        return {v.code for v in check_axles(mplan(units, declared, at), RULES)
                if v.severity is Severity.ERROR}  # fmt: skip

    unknown = codes({"mass_kg": mass})
    assert codes({"mass_kg": mass, "in_tare": False}) <= unknown
    assert codes({"mass_kg": mass, "in_tare": True, "tare_cog_x_cm": weighed}) <= unknown
    assert codes({"mass_kg": mass, "in_tare": True}) <= unknown


@pytest.mark.req("RE-01", "TE-02")
def test_a_heavy_bulkhead_moved_back_unloads_the_steering_axle() -> None:
    # Weighed at the headboard, set at 400 cm: 4000 kg x 403 / 500 off the front axle.
    light = mplan(FRONT_UNIT, {"mass_kg": 1, "in_tare": True, "tare_cog_x_cm": 0}, at=400)
    heavy_ = mplan(FRONT_UNIT, {"mass_kg": 4000, "in_tare": True, "tare_cog_x_cm": 0}, at=400)
    assert not [v for v in check_axles(light, RULES) if v.code is ViolationCode.AXLE_UNDERLOAD]
    assert [v for v in check_axles(heavy_, RULES) if v.code is ViolationCode.AXLE_UNDERLOAD]
    # The gross mass does not change: the support loads add up to the same total.
    assert sum(axle_loads(heavy_).values()) == pytest.approx(sum(axle_loads(light).values()))


@pytest.mark.req("RE-01", "TE-02")
def test_a_container_counts_a_bulkhead_outside_the_tare_in_its_payload() -> None:
    goods = [unit(heavy(5950, (100, 100, 100)), 0, 70)]
    found = check_axles(mplan(goods, {"mass_kg": 100, "in_tare": False}, kind="container",
                             body_type="container", supports=[]), RULES)  # fmt: skip
    assert any("the load weighs up to 6050 kg" in v.message for v in found
               if v.code is ViolationCode.PAYLOAD)  # fmt: skip


@pytest.mark.req("DO-02", "RE-01", "TE-02")
def test_the_load_distribution_plan_holds_for_the_bulkhead_layout() -> None:
    # 1000 kg of goods fit a 1050 kg payload; with the 100 kg bulkhead outside the tare not.
    tight = {"gross_vehicle_weight_kg": 12000, "tare_kg": 6000, "payload_kg": 1050}
    p = mplan(FRONT_UNIT, {"mass_kg": 100, "in_tare": False}, weights=tight)
    state = load_states(p)[0]
    x = state.centre_of_gravity_cm[0]
    plain = LoadDistribution(p.vehicle, None, RULES)
    layout = LoadDistribution(p.vehicle, None, RULES, p.bulkhead_positions_cm)
    assert plain.admits(x, state.mass_kg)
    assert not layout.admits(x, state.mass_kg)
    assert [v for v in check_axles(p, RULES) if v.severity is Severity.ERROR]
