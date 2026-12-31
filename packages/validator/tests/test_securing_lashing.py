"""Tests of the indicative strap count in plans (plan step P2.29, AR-05, AR-07, ADR-0078).

Reference values are computed by hand in the comments (g = 9.80665 m/s²; EN 12195-1 values of
the default rule sets: forward 0.8, rearward 0.5, f_mu 0.75, fs 1.25 / 1.1, k 2, STF 2500 N,
angle cap 60 degrees; planed wood on plywood mu 0.30).
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_securing import FLATBED, RULES, box, check, unit, vehicle
from tlo_domain.plan import Severity, ViolationCode
from tlo_domain.rules import RuleSet

CRATE = box((120, 80, 100), 1000, underside_material="wood")

#: An ISO 27956 body marks a van of 3.5 t or less (EN 12195-1 does not cover it).
VAN = {**copy.deepcopy(vehicle(body="flatbed", certification="ISO_27956")),
       "floor": {"material": "plywood"}}  # fmt: skip


def floored(data: dict[str, Any], material: str = "plywood", **weights: Any) -> dict[str, Any]:
    result = copy.deepcopy(data)
    result["floor"] = {"material": material}
    result["weights"] = {**result["weights"], **weights}
    return result


def lashing(units: list[dict[str, Any]], vehicle_data: dict[str, Any],
            rules: RuleSet = RULES) -> list[Any]:  # fmt: skip
    return [v for v in check(units, vehicle_data, rules).violations
            if v.code is ViolationCode.LASHING]  # fmt: skip


def straps(found: list[Any]) -> list[int]:
    return [int(v.measured) for v in found if v.measured is not None]


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_a_free_crate_on_a_flatbed_gets_the_hand_computed_count() -> None:
    # Centred on a 240 cm floor: 80 cm to each side, 100 cm high: alpha = atan(100/80) = 51.3
    # degrees (below the 60 degree cap). Forward, reading B: mu 0.3 x 0.75 = 0.225;
    # (0.8 - 0.225) x 1000 x 9.80665 x 1.25 / (2 x 0.225 x sin 51.34 x 2500) = 8.02 -> 9.
    found = lashing([unit(CRATE, 250, 80)], floored(FLATBED))
    assert straps(found) == [9]
    message = found[0].message
    assert found[0].severity is Severity.WARNING
    assert "sliding forward on the floor" in message
    assert "legs at 51 degrees" in message
    assert "trained person" in message
    assert "not a certification" in message
    # Nine straps over 120 cm: more than one per 50 cm.
    assert "impractical" in message


@pytest.mark.req("AR-05")
def test_a_wall_that_holds_the_load_takes_its_direction_off_the_count() -> None:
    # At the headboard of a box body with an EN 12642 L headboard that holds 1000 kg: forward
    # needs no strap. Rearward (fs 1.1, c 0.5) then governs:
    # (0.5 - 0.225) x 9806.65 x 1.1 / (2 x 0.225 x sin 51.34 x 2500) = 3.38 -> 4.
    free = straps(lashing([unit(CRATE, 250, 80)], floored(vehicle(body="box"))))
    blocked = lashing([unit(CRATE, 0, 80)], floored(vehicle(body="box")))
    assert free == [9]
    assert straps(blocked) == [4]
    assert "forward" not in blocked[0].message.split("governed by")[1].split(";")[0]


@pytest.mark.req("AR-05")
def test_a_stack_is_counted_once_with_every_unit_named() -> None:
    top = box((120, 80, 60), 200, underside_material="wood")
    found = lashing([unit(CRATE, 250, 80), unit(top, 250, 80, 100)], floored(FLATBED))
    assert len(found) == 1
    assert found[0].unit_ids == ("L0/1", "L1/1")
    # The floor interface carries 1200 kg: more than the crate alone.
    assert straps(found)[0] >= straps(lashing([unit(CRATE, 250, 80)], floored(FLATBED)))[0]


@pytest.mark.req("AR-05")
def test_an_unknown_underside_takes_the_lowest_factor_and_says_so() -> None:
    carton = box((120, 80, 100), 300)
    found = lashing([unit(carton, 250, 80)], floored(FLATBED))
    assert "Friction factor assumed" in found[0].message


@pytest.mark.req("AR-05")
def test_a_van_is_flagged_outside_the_standard_and_never_gets_fewer_straps() -> None:
    heavy = straps(lashing([unit(CRATE, 250, 80)], floored(FLATBED)))
    van = lashing([unit(CRATE, 250, 80)], VAN)
    assert "3.5 t or lighter" in van[0].message
    assert straps(van)[0] >= heavy[0]


@pytest.mark.req("AR-05")
def test_missing_values_say_what_is_missing() -> None:
    bare = RuleSet.model_validate({**RULES.model_dump(), "lashing": {}})
    found = lashing([unit(CRATE, 250, 80)], floored(FLATBED), bare)
    assert len(found) == 1
    assert "cannot be given" in found[0].message
    assert "lashing.strap_stf_n" in found[0].message


@pytest.mark.req("AR-05")
@settings(max_examples=40, deadline=None)
@given(mass=st.floats(10, 3000), height=st.floats(20, 200), y=st.floats(0, 160),
       extra=st.floats(1.0, 3.0))  # fmt: skip
def test_the_count_never_falls_with_more_mass_and_a_van_never_gets_fewer(
    mass: float, height: float, y: float, extra: float
) -> None:
    def count(kg: float, data: dict[str, Any]) -> int:
        crate = box((120, 80, height), kg, underside_material="wood")
        found = straps(lashing([unit(crate, 250, y)], data))
        return found[0] if found else 0

    heavy = floored(FLATBED)
    base = count(mass, heavy)
    assert count(min(3000.0, mass * extra), heavy) >= base
    assert count(mass, VAN) >= base


@pytest.mark.req("AR-05")
def test_every_count_reads_as_a_whole_number_of_straps() -> None:
    found = lashing([unit(CRATE, 250, 80)], floored(FLATBED))
    match = re.search(r"indicative: (\d+) top-over strap", found[0].message)
    assert match is not None
    assert int(match.group(1)) == straps(found)[0]
    assert math.isclose(found[0].measured, float(straps(found)[0]))


# --- domain review follow-up (M1-M3, L1, L3, L4, L7) ----------------------------------------


def narrow(certification: str, **equipment: Any) -> dict[str, Any]:
    """A 60 cm wide box body on an anti-slip floor: a 60 cm unit touches both side walls."""
    data = floored(vehicle(body="box", certification=certification, **equipment), "anti_slip")
    data["interior"] = {**data["interior"], "width_cm": 60}
    data["openings"] = [{"wall": "rear", "width_cm": 60, "height_cm": 300}]
    return data


def light(**equipment: Any) -> dict[str, Any]:
    """A 3.5 t box van without an ISO 27956 body: a van by its weight alone."""
    data = floored(vehicle(body="box", certification="none", **equipment))
    data["weights"] = {"gross_vehicle_weight_kg": 3500, "tare_kg": 1500, "payload_kg": 2000}
    data["supports"] = [
        {"label": "f", "kind": "axle_group", "x_cm": -100, "max_load_kg": 1800,
         "steering": True, "tare_load_kg": 900},
        {"label": "r", "kind": "axle_group", "x_cm": 400, "max_load_kg": 2000, "driven": True,
         "tare_load_kg": 600},
    ]  # fmt: skip
    return data


@pytest.mark.req("AR-05")
@pytest.mark.req("DM-03")
def test_an_undeclared_floor_material_is_flagged_as_assumed() -> None:
    # Wood underside, no floor material: the lowest value of the wood row (0.20 on steel sheet).
    found = lashing([unit(CRATE, 250, 80)], FLATBED)
    assert "Friction factor assumed" in found[0].message
    assert "mu 0.20 assumed" in found[0].message


@pytest.mark.req("AR-05")
def test_an_anti_slip_floor_with_an_unknown_underside_is_not_called_assumed() -> None:
    carton = box((120, 80, 100), 300)
    found = lashing([unit(carton, 250, 80)], floored(FLATBED, "anti_slip"))
    assert "Friction factor assumed" not in found[0].message


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-02")
def test_side_walls_of_unknown_capacity_give_no_tipping_credit() -> None:
    # 1000 kg, 100 x 60 x 250 cm between both side walls: legs at the 60 degree cap (sin 0.866),
    # b 30, h 125: 2 x (0.6 x 125 - 30) x 9806.65 x 1.1 / (2 x 2500 x 0.866 x 60) = 3.74 -> 4.
    # With walls that hold, sideways is blocked and forward sliding on the anti-slip floor
    # governs: (0.8 - 0.45) x 9806.65 x 1.25 / (2 x 0.45 x 0.866 x 2500) = 2.20 -> 3.
    tall = box((100, 60, 250), 1000, underside_material="wood")
    weak = lashing([unit(tall, 250, 0)], narrow("none"))
    strong = lashing([unit(tall, 250, 0)], narrow("none", side_wall_strength_n=1e6))
    assert straps(weak) == [4]
    assert "governed by tipping" in weak[0].message
    assert straps(strong) == [3]
    assert "governed by sliding forward" in strong[0].message


@pytest.mark.req("AR-05")
@pytest.mark.req("DM-03")
def test_tipping_takes_the_worst_end_of_each_mass_band() -> None:
    from test_securing import plan as build
    from tlo_validator.axles import unit_centre_of_gravity
    from tlo_validator.geometry import extents
    from tlo_validator.securing import (
        Direction,
        _lashing_values,
        _Placed,
        _shared,
        _stacks,
        _tipping_masses,
    )
    from tlo_validator.stacking import _below_map, _Unit

    # Base A (estimated 100-300 kg) stabilises (0.6 x 25 - 30 < 0): its low mass counts. The
    # top unit overturns: its high mass. Slab S bridges A and B: its stabilising share is
    # unknown, so it counts as nothing in A's stack.
    base = box((100, 60, 50), 300, mass_low_kg=100, mass_source="estimated")
    slab = box((100, 120, 10), 400, mass_low_kg=50, mass_source="estimated")
    top = box((100, 20, 200), 500)
    built = build([unit(base, 250, 0), unit(box((100, 60, 50), 300), 250, 60),
                   unit(slab, 250, 0, 50), unit(top, 250, 20, 60)])  # fmt: skip
    values = _lashing_values(built, RULES)
    assert not isinstance(values, str)
    by_label = {p.unit_id: p for p in built.placements}
    units = [_Unit(b, by_label[b.label], built.unit(b.label).article) for b in extents(built)]
    placed = [_Placed(u, unit_centre_of_gravity(built, u.placement)) for u in units]
    below_of = _below_map([p.unit for p in placed])
    stacks = _stacks(placed, below_of)
    shared = _shared(stacks, below_of, placed)
    item = next(p for p in placed if p.label == "L0/1")
    masses = {
        p.label: m
        for m, p in _tipping_masses(
            item, stacks["L0/1"], shared["L0/1"], item.unit.bearing_base(), Direction.LEFT, values
        )
    }
    assert masses == {"L0/1": 100.0, "L2/1": 0.0, "L3/1": 500.0}


@pytest.mark.req("AR-05")
def test_a_van_by_weight_alone_is_flagged_with_the_raised_coefficient() -> None:
    found = lashing([unit(CRATE, 250, 80)], light())
    assert "Van (3.5 t or lighter, or ISO 27956 body)" in found[0].message
    assert "sideways counted at 0.8 g" in found[0].message
    heavy = straps(
        lashing([unit(CRATE, 250, 80)], floored(vehicle(body="box", certification="none")))
    )
    assert straps(found)[0] >= heavy[0]


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-02")
def test_a_van_side_wall_must_hold_the_raised_sideways_load() -> None:
    # 1000 kg filling a 60 cm wide van from the headboard to the doors, credit 0: sideways
    # 0.5 g needs 4903 N, the van's 0.8 g 7845 N. Side walls of 6000 N hold the first only: no
    # sideways credit; walls of 1e6 N block every direction and no strap is needed.
    def van(side_n: float) -> dict[str, Any]:
        data = light(side_wall_strength_n=side_n, headboard_strength_n=1e6,
                     rear_wall_strength_n=1e6)  # fmt: skip
        data["interior"] = {**data["interior"], "width_cm": 60}
        data["openings"] = [{"wall": "rear", "width_cm": 60, "height_cm": 300}]
        return data

    long = box((600, 60, 100), 1000, underside_material="wood")
    weak = lashing([unit(long, 0, 0)], van(6000))
    assert straps(weak)[0] >= 1
    assert "sliding left" in weak[0].message or "sliding right" in weak[0].message
    assert straps(lashing([unit(long, 0, 0)], van(1e6))) == []


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_a_stack_friction_cannot_hold_says_so_for_a_trained_person(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tlo_validator.securing as securing

    monkeypatch.setattr(securing, "friction_lashing_count", lambda *_: None)
    found = lashing([unit(CRATE, 250, 80)], floored(FLATBED))
    assert len(found) == 1
    message = found[0].message
    assert "cannot be held by friction lashing" in message
    assert "trained person" in message
    assert "not a certification" in message
    assert found[0].measured is None


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-02")
def test_a_side_wall_must_hold_the_tipping_load_to_take_tipping_off() -> None:
    # The same unit, walls of 5400 N: above 1000 kg x 0.5 g (4903 N, sliding) but below
    # 1000 kg x 0.6 g (5884 N, tipping, no friction credit): sideways tipping still counts.
    tall = box((100, 60, 250), 1000, underside_material="wood")
    found = lashing([unit(tall, 250, 0)], narrow("none", side_wall_strength_n=5400))
    assert straps(found) == [4]
    assert "governed by tipping" in found[0].message
