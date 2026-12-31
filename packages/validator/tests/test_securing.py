"""Tests for tlo_validator.securing (plan step P1.15, ADR-0017).

Acceptance criteria: the tipping check matches reference cases for the VDI default
coefficients; every gap above the threshold produces a hint (property test); every result
carries the decision-support notice.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.load_list import LoadList
from tlo_domain.plan import DECISION_SUPPORT_NOTICE, LoadPlan, Severity, ViolationCode
from tlo_domain.rules import SourcedValue, load_default_rule_sets, strictest, with_overrides
from tlo_validator.securing import STANDARD_GRAVITY_M_S2 as G
from tlo_validator.securing import HintKind, check_securing

SETS = load_default_rule_sets()
RULES = strictest([SETS[k] for k in ("EN-12195-1", "VDI-2700", "TLO-DEFAULTS", "EN-12642",
                                     "ISO-1496")])  # fmt: skip

FLATBED: dict[str, Any] = {
    "name": "Flatbed", "kind": "rigid_truck", "body_type": "flatbed",
    "interior": {"length_cm": 600, "width_cm": 240, "height_cm": 300},
    "openings": [{"wall": "rear", "width_cm": 240, "height_cm": 300}],
    "weights": {"gross_vehicle_weight_kg": 18000, "tare_kg": 8000, "payload_kg": 10000},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -100, "max_load_kg": 7100,
                  "steering": True, "tare_load_kg": 4500},
                 {"label": "r", "kind": "axle_group", "x_cm": 400, "max_load_kg": 11500,
                  "driven": True, "tare_load_kg": 3500}],
}  # fmt: skip


def vehicle(body: str = "box", certification: str = "EN12642_L", **equipment: Any
            ) -> dict[str, Any]:  # fmt: skip
    data = copy.deepcopy(FLATBED)
    data["body_type"] = body
    data["equipment"] = {"body_certification": certification, **equipment}
    return data


BOX = vehicle()


def box(size: tuple[float, float, float], mass: float = 100, **extra: Any) -> dict[str, Any]:
    length, width, height = size
    return {"reference": "B", "designation": "Box", "gross_mass_kg": mass,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": width,
                                              "height_cm": height}},
            "contents": {"fragility": "low", "categories": ["general"]}, **extra}  # fmt: skip


def unit(article: dict[str, Any], x: float, y: float = 0.0, z: float = 0.0,
         rotation: str = "+L+W+H") -> dict[str, Any]:  # fmt: skip
    return {"article": article, "position": (x, y, z), "rotation": rotation}


def plan(units: list[dict[str, Any]], vehicle_data: dict[str, Any] = FLATBED) -> LoadPlan:
    lines = [{"id": f"L{i}", "article": u["article"]} for i, u in enumerate(units)]
    placements = [
        {
            "unit_id": f"L{i}/1",
            "loading_rank": i + 1,
            "rotation": u["rotation"],
            "position": {
                "x_cm": u["position"][0],
                "y_cm": u["position"][1],
                "z_cm": u["position"][2],
            },
        }
        for i, u in enumerate(units)
    ]
    estimated = [{"code": "estimated_data", "severity": "warning", "message": "estimated",
                  "unit_ids": [f"L{i}/1"]}
                 for i, u in enumerate(units)
                 if u["article"].get("mass_source") == "estimated"]  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": vehicle_data,
        "load_list": LoadList.model_validate({"name": "l", "lines": lines}),
        "placements": placements, "violations": estimated,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def check(units: list[dict[str, Any]], vehicle_data: dict[str, Any] = FLATBED,
          rules: Any = RULES) -> Any:  # fmt: skip
    return check_securing(plan(units, vehicle_data), rules)


def tipping(units: list[dict[str, Any]], vehicle_data: dict[str, Any] = FLATBED,
            rules: Any = RULES) -> list[str]:  # fmt: skip
    """The directions in which the first unit can tip."""
    found = check(units, vehicle_data, rules).violations
    return sorted(v.message.split(" can tip ")[1].split(":")[0] for v in found
                  if v.code is ViolationCode.TIPPING and v.unit_ids == ("L0/1",))  # fmt: skip


MIDDLE = 250.0  # far from every wall of the flatbed


def centred(width: float) -> float:
    return (240 - width) / 2


# --- AR-04: reference cases with the VDI / EN 12195-1 coefficients --------------------------


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-01")
@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((100, 100, 125), []),  # 50 / 62.5 = 0.8 = c_x: stable (boundary)
        ((100, 100, 126), ["forward"]),  # 0.794 < 0.8
        ((100, 75, 125), []),  # sideways 37.5 / 62.5 = 0.6 = c_tip
        ((100, 74.9, 125), ["left", "right"]),
        ((50, 100, 100), ["forward"]),  # rearward 25 / 50 = 0.5 = c_rear: stable
    ],
)  # fmt: skip
def test_tipping_reference_cases(size: tuple[float, float, float], expected: list[str]) -> None:
    assert tipping([unit(box(size), MIDDLE, centred(size[1]))]) == expected


@pytest.mark.req("AR-04")
def test_a_stack_of_stable_units_can_tip_as_a_whole() -> None:
    # Each 100 x 100 x 70 box alone: 50 / 35 = 1.43 >= 0.8. Stacked, the centre of gravity of
    # the pair is 70 cm above the floor: 50 / 70 = 0.71 < 0.8 forward (sideways 0.71 >= 0.6).
    crate = box((100, 100, 70))
    found = check([unit(crate, MIDDLE, 70), unit(crate, MIDDLE, 70, 70)]).violations
    tips = [v for v in found if v.code is ViolationCode.TIPPING]
    assert [(v.unit_ids, v.message.split(" can tip ")[1].split(":")[0]) for v in tips] == [
        (("L0/1", "L1/1"), "forward")
    ]
    assert tips[0].measured == pytest.approx(50 / 70)
    assert tips[0].severity is Severity.ERROR


@pytest.mark.req("AR-04")
def test_a_low_stack_of_the_same_units_stands() -> None:
    crate = box((100, 100, 60))  # stacked: 50 / 60 = 0.83 >= 0.8
    found = check([unit(crate, MIDDLE, 70), unit(crate, MIDDLE, 70, 60)]).violations
    assert [v for v in found if v.code is ViolationCode.TIPPING] == []


@pytest.mark.req("AR-04")
def test_a_heavy_top_unit_raises_the_centre_of_gravity_of_the_stack() -> None:
    # 120 cm stacked: equal masses put the centre at 60 (50 / 60 = 0.83, stable); a top unit
    # five times heavier puts it at 80 (50 / 80 = 0.63 < 0.8).
    light, heavy = box((100, 100, 60), 100), box((100, 100, 60), 500)
    assert [v for v in check([unit(light, MIDDLE, 70), unit(light, MIDDLE, 70, 60)]).violations
            if v.code is ViolationCode.TIPPING] == []  # fmt: skip
    found = check([unit(light, MIDDLE, 70), unit(heavy, MIDDLE, 70, 60)]).violations
    assert [v.unit_ids for v in found if v.code is ViolationCode.TIPPING] == [("L0/1", "L1/1")]


@pytest.mark.req("AR-04")
def test_a_stack_blocked_at_the_headboard_up_to_its_centre_of_gravity_stands() -> None:
    crate = box((100, 100, 70))
    # Against the headboard of a box body: held forward; rearward 50 / 70 = 0.71 >= 0.5.
    found = check([unit(crate, 0, 70), unit(crate, 0, 70, 70)], BOX).violations
    assert [v for v in found if v.code is ViolationCode.TIPPING] == []


def _tips_of(units: list[dict[str, Any]], vehicle_data: dict[str, Any] = FLATBED
             ) -> list[tuple[tuple[str, ...], str]]:  # fmt: skip
    found = check(units, vehicle_data).violations
    return [(v.unit_ids, v.message.split(" can tip ")[1].split(":")[0]) for v in found
            if v.code is ViolationCode.TIPPING]  # fmt: skip


def _slab_stack(rear: dict[str, Any]) -> list[dict[str, Any]]:
    base = box((200, 100, 50), 100)
    top = box((80, 100, 60), 500)  # alone on the base: 40 / 30 = 1.33
    return [unit(base, 200, 70), unit(top, 200, 70, 50), unit(rear, 340, 70, 50)]


@pytest.mark.req("AR-04")
@pytest.mark.req("DM-03")
def test_a_stack_takes_the_worst_end_of_each_mass_band() -> None:
    # Forward margins f = b - c h: base +80, front unit -24, rear slab +122. With the rear slab
    # at 10 kg the sum is 8000 - 12000 + 1220 < 0: the stack tips. Heavy on top everywhere
    # would count the slab at 200 kg (+24400) and pass it.
    estimated = box((60, 100, 20), 200, mass_low_kg=10, mass_source="estimated")
    assert _tips_of(_slab_stack(estimated)) == [(("L0/1", "L1/1", "L2/1"), "forward")]


@pytest.mark.req("AR-04")
def test_the_same_stack_with_a_known_heavy_slab_stands() -> None:
    assert _tips_of(_slab_stack(box((60, 100, 20), 200))) == []


@pytest.mark.req("AR-04")
def test_blocking_counts_only_up_to_the_stack_centre_of_gravity() -> None:
    # A heavy top crate stands 20 cm back from the headboard: the base touches the wall, but
    # the stack's centre of gravity (93 cm) lies above the base (70 cm). Flush with the base's
    # rear edge, the stack also tips rearward (b/h = 0.45 below 0.5).
    base, top = box((100, 240, 70), 100), box((80, 240, 70), 500)
    assert _tips_of([unit(base, 0), unit(top, 20, 0, 70)], BOX) == [
        (("L0/1", "L1/1"), "forward"),
        (("L0/1", "L1/1"), "rearward"),
    ]
    # Flush with the headboard, the top crate is blocked above the centre of gravity.
    assert _tips_of([unit(base, 0), unit(top, 0, 0, 70)], BOX) == []


@pytest.mark.req("AR-04")
def test_only_the_full_column_of_three_tips() -> None:
    # 100 x 100 x 45: alone 50 / 22.5, pairs 50 / 45, three high 50 / 67.5 = 0.74 < 0.8.
    crate = box((100, 100, 45))
    column = [unit(crate, MIDDLE, 70, z) for z in (0, 45, 90)]
    assert _tips_of(column) == [(("L0/1", "L1/1", "L2/1"), "forward")]


@st.composite
def columns(draw: st.DrawFn) -> list[tuple[float, float, float, float, float]]:
    """2 or 3 units stacked, each stable alone forward: (length, height, x, low kg, high kg)."""
    result = []
    # The span is carried as its own value: x1 - x0 recomputed from coordinates can round to
    # just below 20 and make the length range empty.
    x0, span = MIDDLE, 200.0
    for _ in range(draw(st.integers(2, 3))):
        length = draw(st.floats(20, span))
        height = draw(st.floats(10, 1.2 * length))  # alone: (length / 2) / (height / 2) >= 0.83
        x = draw(st.floats(x0, x0 + (span - length)))
        high = draw(st.floats(10, 500))
        low = draw(st.floats(1, high))
        result.append((length, height, x, low, high))
        x0, span = x, length
    return result


@pytest.mark.req("AR-04")
@pytest.mark.req("DM-03")
@given(column=columns())
def test_a_stack_error_matches_a_search_over_the_mass_bands(
    column: list[tuple[float, float, float, float, float]],
) -> None:
    c = 0.8  # forward, from the rule sets in RULES
    units, z = [], 0.0
    for length, height, x, low, high in column:
        extra = {"mass_low_kg": low, "mass_source": "estimated"} if low < high else {}
        units.append(unit(box((length, 100, height), high, **extra), x, 70, z))
        z += height
    # Brute force: the column on the bottom unit tips forward for some masses in the bands.
    x0 = column[0][2]
    tips = False
    for corner in range(2 ** len(column)):
        total, z = 0.0, 0.0
        for i, (length, height, x, low, high) in enumerate(column):
            mass = high if corner >> i & 1 else low
            total += mass * ((x + length / 2 - x0) - c * (z + height / 2))
            z += height
        tips = tips or total < -1e-6 * c * z * sum(col[4] for col in column)
    reported = (("L0/1", *(f"L{i}/1" for i in range(1, len(column)))), "forward")
    found = _tips_of(units)
    near = any(  # skip draws within rounding of the boundary
        abs(sum((high if corner >> i & 1 else low) * ((x + length / 2 - x0) - c * (
            sum(col[1] for col in column[:i]) + height / 2)) for i, (length, height, x, low, high)
            in enumerate(column))) < 1e-3 for corner in range(2 ** len(column)))  # fmt: skip
    if not near:
        assert (reported in found) == tips


@pytest.mark.req("AR-01")
def test_the_coefficient_set_is_chosen_as_a_whole() -> None:
    one_g = strictest([RULES, SETS["FORWARD-1G"]])
    # 50 / 55 = 0.91: stable against 0.8 g, not against 1.0 g.
    assert tipping([unit(box((100, 100, 110)), MIDDLE, 70)]) == []
    assert tipping([unit(box((100, 100, 110)), MIDDLE, 70)], rules=one_g) == ["forward"]


@pytest.mark.req("AR-04")
def test_a_pallet_tips_about_its_base() -> None:
    pallet = {"reference": "P", "designation": "Pallet", "gross_mass_kg": 500,
              "shape": {"kind": "pallet", "pallet_type": "eur",
                        "size": {"length_cm": 120, "width_cm": 80, "height_cm": 160}},
              "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    # Forward 60 / 80 = 0.75 < 0.8; sideways 40 / 80 = 0.5 < 0.6.
    assert tipping([unit(pallet, MIDDLE, 80)]) == ["forward", "left", "right"]
    turned = tipping([unit(pallet, MIDDLE, 60, rotation="-W+L+H")])
    assert turned == ["forward"]  # 40 / 80 = 0.5 forward; sideways 60 / 80 = 0.75 stable


@pytest.mark.req("AR-04")
def test_a_declared_centre_of_gravity_is_turned_with_the_unit() -> None:
    heavy_front = box((100, 100, 100), center_of_gravity={"x_cm": 20, "y_cm": 50, "z_cm": 50})
    assert tipping([unit(heavy_front, MIDDLE, 70)]) == ["forward"]  # 20 / 50 = 0.4
    assert tipping([unit(heavy_front, MIDDLE, 70, rotation="-L-W+H")]) == ["rearward"]


@pytest.mark.req("AR-04")
def test_the_lever_ends_at_the_edge_of_the_support() -> None:
    # The upper box overhangs by 30 cm: its centre at x = 80 is 20 cm from the support edge.
    units = [unit(box((100, 100, 100), 50), MIDDLE + 30, 70, 50),
             unit(box((100, 100, 50)), MIDDLE, 70)]  # fmt: skip
    assert tipping(units) == ["rearward"]  # 20 / 50 = 0.4 < 0.5


@pytest.mark.req("AR-04")
def test_a_lying_cylinder_rolls_unless_chocked() -> None:
    drum = {"reference": "D", "designation": "Drum", "gross_mass_kg": 200,
            "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 100,
                      "axis": "longitudinal"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    assert tipping([unit(drum, MIDDLE, 90)]) == ["left", "right"]
    chocked = [unit(drum, MIDDLE, 90), unit(box((100, 90, 30)), MIDDLE, 0),
               unit(box((100, 90, 30)), MIDDLE, 150)]  # fmt: skip
    assert tipping(chocked, BOX) == []
    messages = [v.message for v in check([unit(drum, MIDDLE, 90)]).violations
                if v.code is ViolationCode.TIPPING]  # fmt: skip
    assert messages
    assert all("rolls" in message for message in messages)


# --- blocking -------------------------------------------------------------------------------

TALL = box((120, 80, 200))  # forward 60 / 100 = 0.6 < 0.8


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-02")
def test_a_unit_against_the_headboard_is_blocked_only_on_contact() -> None:
    assert "forward" not in tipping([unit(TALL, 0, 80)], BOX)
    assert "forward" in tipping([unit(TALL, 0.5, 80)], BOX)
    assert "forward" in tipping([unit(TALL, 0, 80)], vehicle("flatbed", "none"))


SLIM = box((100, 60, 200))  # sideways 30 / 100 = 0.3 < 0.6


@pytest.mark.req("AR-04")
@pytest.mark.parametrize(
    ("neighbour_height", "neighbour_width", "blocked"),
    [(100, 180, True), (99, 180, False), (100, 170, False)],
)  # fmt: skip
def test_a_neighbour_blocks_up_to_the_centre_of_gravity_through_a_chain(
    neighbour_height: float, neighbour_width: float, blocked: bool
) -> None:
    units = [unit(SLIM, MIDDLE, 0), unit(box((100, neighbour_width, neighbour_height)), MIDDLE, 60)]
    assert ("right" not in tipping(units, BOX)) is blocked
    assert "left" not in tipping(units, BOX)  # against the left wall


@pytest.mark.req("AR-04")
def test_a_curtain_is_no_wall() -> None:
    units = [unit(SLIM, MIDDLE, 0), unit(box((100, 180, 100)), MIDDLE, 60)]
    sides = {"left", "right"}
    assert sides <= set(tipping(units, vehicle("curtainsider", "EN12642_L")))
    assert not sides & set(tipping(units, vehicle("curtainsider", "EN12642_XL")))


@pytest.mark.req("AR-01")
def test_missing_coefficients_make_tipping_impossible_to_check() -> None:
    vdi_only = strictest([SETS["VDI-2700"], SETS["TLO-DEFAULTS"]])
    found = check([unit(box((100, 100, 50)), MIDDLE, 70)], rules=vdi_only).violations
    assert any(v.code is ViolationCode.TIPPING and "cannot be checked" in v.message
               for v in found)  # fmt: skip


# --- AR-02: wall capacity -------------------------------------------------------------------


def _walls(found: Any) -> list[Any]:
    return [v for v in found.violations if v.code is ViolationCode.BLOCKING_CAPACITY]


HEAVY = box((100, 200, 50), 8000)


@pytest.mark.req("AR-02")
def test_the_headboard_capacity_follows_the_certification() -> None:
    # EN 12642 L, payload 10 t: 0.4 x 10 000 x g = 39 227 N; 8 t x g x 0.8 = 62 763 N.
    found = _walls(check([unit(HEAVY, 0, 20)], BOX))
    assert len(found) == 1
    assert found[0].limit == pytest.approx(0.4 * 10000 * G)
    assert found[0].measured == pytest.approx(8000 * G * 0.8)
    assert found[0].severity is Severity.WARNING
    assert "additional securing" in found[0].message


@pytest.mark.req("AR-02")
def test_friction_counts_only_when_known() -> None:
    grippy = copy.deepcopy(BOX)
    grippy["floor"] = {"friction_coefficient": 0.6}
    # mu x f_mu x c_z = 0.6 x 0.75 x 1.0 = 0.45: 8 t x g x 0.35 = 27 459 N < 39 227 N.
    assert _walls(check([unit(HEAVY, 0, 20)], grippy)) == []


@pytest.mark.req("AR-02")
def test_the_l_headboard_is_capped_at_5000_dan() -> None:
    big = copy.deepcopy(BOX)
    big["weights"] = {"gross_vehicle_weight_kg": 26000, "tare_kg": 11000, "payload_kg": 15000}
    big["supports"][0]["tare_load_kg"], big["supports"][1]["tare_load_kg"] = 6500, 4500
    found = _walls(check([unit(HEAVY, 0, 20)], big))
    assert found[0].limit == pytest.approx(50000)


@pytest.mark.req("AR-02")
def test_an_unknown_or_declared_capacity() -> None:
    unknown = _walls(check([unit(HEAVY, 0, 20)], vehicle("box", "unknown")))
    assert "capacity is unknown" in unknown[0].message
    declared = vehicle("box", "unknown", headboard_strength_n=80000)
    assert _walls(check([unit(HEAVY, 0, 20)], declared)) == []


@pytest.mark.req("AR-02")
def test_a_free_standing_unit_loads_no_wall() -> None:
    assert _walls(check([unit(HEAVY, MIDDLE, 20)], BOX)) == []


# --- AR-03, RP-04: voids and hints ----------------------------------------------------------


def _voids(found: Any) -> list[Any]:
    return [v for v in found.violations if v.code is ViolationCode.VOID]


def _row(gap: float, *, rails: bool = False) -> Any:
    """Two 240 cm wide units along x with ``gap`` between them, against the headboard."""
    van = vehicle("box", "EN12642_L", has_rails=rails)
    return check([unit(box((100, 240, 100)), 0), unit(box((100, 240, 100)), 100 + gap)], van)


@pytest.mark.req("AR-03")
@pytest.mark.parametrize(
    ("gap", "kind"),
    [(10, None), (10.01, HintKind.DUNNAGE_BAG_OR_WEDGES), (45, HintKind.BRACING_OR_FILL),
     (80, HintKind.REPOSITION_OR_FILL)],
)  # fmt: skip
def test_a_void_between_units_gets_a_hint_by_its_size(gap: float, kind: HintKind | None) -> None:
    hints = [h for h in _row(gap).hints if h.gap.towards == "L1/1"]
    assert [h.kind for h in hints] == ([] if kind is None else [kind])


@pytest.mark.req("AR-03")
def test_the_door_void_gets_a_locking_bar_or_timber_never_a_dunnage_bag() -> None:
    rear = [h.kind for h in _row(0, rails=True).hints if h.gap.towards == "rear wall"]
    assert rear == [HintKind.LOCKING_BAR]
    rear = [h.kind for h in _row(0).hints if h.gap.towards == "rear wall"]
    assert rear == [HintKind.TIMBER_BRACING]


@pytest.mark.req("AR-03")
def test_small_voids_that_add_up_are_reported() -> None:
    units = [unit(box((100, 240, 100)), 0), unit(box((100, 240, 100)), 109),
             unit(box((100, 240, 100)), 218), unit(box((273, 240, 100)), 327)]  # fmt: skip
    found = _voids(check(units, BOX))
    assert [v.measured for v in found] == [pytest.approx(27)]
    assert "add up to 27 cm" in found[0].message


@pytest.mark.req("RP-04")
def test_a_void_next_to_a_curtain_or_an_open_side_asks_for_lashing() -> None:
    curtain = vehicle("curtainsider", "EN12642_L")
    hints = check([unit(box((600, 220, 100)), 0, 0)], curtain).hints
    assert [h.kind for h in hints if h.gap.towards == "right wall"] == [HintKind.LASH_DIRECTLY]
    open_body = check([unit(box((100, 100, 100)), MIDDLE, 70)], vehicle("flatbed", "none"))
    assert {h.kind for h in open_body.hints} == {HintKind.LASH_DIRECTLY}


def _gap_oracle(cells: list[tuple[int, int]]) -> set[tuple[str, str]]:
    """Voids above 10 cm on a 12 x 4 grid of 50 cm cubes in a 600 x 240 body, by cell sweep."""
    labels = {cell: f"L{n}/1" for n, cell in enumerate(cells)}
    found = set()
    for (i, j), label in labels.items():
        for di, dj, wall, room in (
            (1, 0, "rear wall", 600),
            (-1, 0, "headboard", 0),
            (0, 1, "right wall", 240),
            (0, -1, "left wall", 0),
        ):
            step, other = 1, None
            while 0 <= i + di * step < 12 and 0 <= j + dj * step < 4:
                if (i + di * step, j + dj * step) in labels:
                    other = labels[(i + di * step, j + dj * step)]
                    break
                step += 1
            if other is not None:
                size = (step - 1) * 50
                key = (min(label, other), max(label, other))
            else:
                own = (i, j)[0 if di else 1]
                size = (room - (own + 1) * 50) if di + dj > 0 else own * 50
                key = (label, wall)
            if size > 10:
                found.add(key)
    return found


@pytest.mark.req("AR-03")
@pytest.mark.req("RP-04")
@given(cells=st.lists(st.tuples(st.integers(0, 11), st.integers(0, 3)), min_size=1,
                      max_size=12, unique=True))  # fmt: skip
def test_every_void_above_the_threshold_gets_exactly_one_hint(cells: list[tuple[int, int]]
                                                              ) -> None:  # fmt: skip
    p = plan([unit(box((50, 50, 50)), i * 50, j * 50) for i, j in cells], BOX)
    report = check_securing(p, RULES)
    keys = [(h.gap.unit_id, h.gap.towards) if "wall" in h.gap.towards or h.gap.towards ==
            "headboard" else tuple(sorted((h.gap.unit_id, h.gap.towards)))
            for h in report.hints]  # fmt: skip
    assert len(keys) == len(set(keys))
    assert set(keys) == _gap_oracle(cells)


# --- AR-07 and global properties ------------------------------------------------------------


@pytest.mark.req("AR-07")
def test_every_result_carries_the_decision_support_notice() -> None:
    empty = LoadPlan.model_validate({
        "name": "p", "vehicle": FLATBED,
        "load_list": {"name": "l", "lines": [{"id": "L0", "article": box((10, 10, 10)),
                                              "priority": "optional"}]},
        "unplaced": [{"unit_id": "L0/1", "reason": "no_space"}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip
    report = check_securing(empty, RULES)
    assert report.notice == DECISION_SUPPORT_NOTICE
    assert report.violations == ()
    assert check([unit(box((50, 50, 50)), 0)], BOX).notice == DECISION_SUPPORT_NOTICE
    assert empty.notice == DECISION_SUPPORT_NOTICE


@st.composite
def free_boxes(draw: st.DrawFn) -> list[dict[str, Any]]:
    count = draw(st.integers(1, 4))
    return [
        unit(
            box(
                (draw(st.integers(20, 120)), draw(st.integers(20, 120)), draw(st.integers(20, 250)))
            ),
            n * 150,
            60,
        )
        for n in range(count)
    ]


@pytest.mark.req("AR-04")
@given(units=free_boxes(), extra=st.floats(0.0, 0.5))
def test_stricter_coefficients_never_remove_a_tipping_error(units: list[dict[str, Any]],
                                                            extra: float) -> None:  # fmt: skip
    base = {v.message.split(":")[0] for v in check(units).violations
            if v.code is ViolationCode.TIPPING}  # fmt: skip
    stricter = with_overrides(RULES, {
        "accelerations.forward_g": SourcedValue(value=0.8 + extra, source="test"),
        "accelerations.sideways_tipping_g": SourcedValue(value=0.6 + extra, source="test"),
        "accelerations.rearward_g": SourcedValue(value=0.5 + extra, source="test"),
    })  # fmt: skip
    strict = {v.message.split(":")[0] for v in check(units, rules=stricter).violations
              if v.code is ViolationCode.TIPPING}  # fmt: skip
    assert base <= strict


@pytest.mark.req("AR-04")
@given(units=free_boxes())
def test_tipping_is_an_error_and_the_rest_are_warnings(units: list[dict[str, Any]]) -> None:
    report = check(units, BOX)
    for v in report.violations:
        expected = Severity.ERROR if v.code is ViolationCode.TIPPING else Severity.WARNING
        assert v.severity is expected
    assert [v.model_dump_json() for v in report.violations] == [
        v.model_dump_json() for v in check(units, BOX).violations
    ]


# --- review findings ------------------------------------------------------------------------


@pytest.mark.req("AR-02")
def test_the_friction_needed_includes_the_safety_factor() -> None:
    message = _walls(check([unit(HEAVY, 0, 20)], BOX))[0].message
    # c - cap / (g m) = 0.8 - 0.5 = 0.3; divided by f_mu x c_z = 0.75: 0.40.
    assert "friction coefficient of at least 0.40" in message
    no_factor = strictest([SETS["VDI-2700"], SETS["TLO-DEFAULTS"], SETS["EN-12642"]])
    found = _walls(check([unit(HEAVY, 0, 20)], BOX, no_factor))
    assert found
    assert "friction" not in found[0].message


@pytest.mark.req("AR-02")
def test_units_resting_on_a_held_unit_push_on_the_wall() -> None:
    base = box((100, 200, 50), 4000)
    top = box((80, 200, 50), 4000)
    found = _walls(check([unit(base, 0, 20), unit(top, 20, 20, 50)], BOX))
    assert found[0].unit_ids == ("L0/1", "L1/1")
    assert found[0].measured == pytest.approx(8000 * G * 0.8)


@pytest.mark.req("AR-02")
@pytest.mark.parametrize(
    ("certification", "body", "where", "expected"),
    [
        ("EN12642_L", "box", "rear", 0.25 * 10000 * G),
        ("EN12642_L", "box", "side", 0.3 * 10000 * G),
        ("EN12642_XL", "curtainsider", "front", 0.5 * 10000 * G),
        ("EN12642_XL", "curtainsider", "rear", 0.3 * 10000 * G),
        ("EN12642_XL", "curtainsider", "side", 0.4 * 10000 * G),
        ("ISO_1496", "box", "front", 0.4 * 10000 * G),
        ("ISO_1496", "box", "side", 0.6 * 10000 * G),
    ],
)  # fmt: skip
def test_wall_capacities_by_certification(certification: str, body: str, where: str,
                                          expected: float) -> None:  # fmt: skip
    placement = {"front": unit(box((100, 200, 50), 9000), 0, 20),
                 "rear": unit(box((100, 200, 50), 9000), 500, 20),
                 "side": unit(box((100, 100, 50), 13000), MIDDLE, 0)}[where]  # fmt: skip
    found = _walls(check([placement], vehicle(body, certification)))
    assert [v.limit for v in found] == [pytest.approx(expected)]


def _without(**fields: str) -> Any:
    data = RULES.model_dump()
    for name, section in fields.items():
        data[section][name] = None
    return type(RULES).model_validate(data)


@pytest.mark.req("AR-01")
def test_missing_coefficients_and_void_thresholds_are_reported() -> None:
    rules = _without(sideways_g="accelerations", max_total_gap_cm="stowage")
    report = check([unit(box((100, 100, 50), 9000), MIDDLE, 0)], BOX, rules)
    messages = [v.message for v in report.violations]
    assert any("left wall cannot be checked" in m for m in messages)
    assert any("voids cannot be checked" in m for m in messages)


@pytest.mark.req("AR-04")
def test_a_transverse_lying_cylinder_rolls_forwards_and_backwards() -> None:
    drum = {"reference": "D", "designation": "Drum", "gross_mass_kg": 200,
            "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 100,
                      "axis": "transverse"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    assert tipping([unit(drum, MIDDLE, 70, rotation="-W+L+H")]) == ["forward", "rearward"]


@pytest.mark.req("AR-02")
def test_a_headboard_gap_allowance_counts_as_contact() -> None:
    assert "forward" in tipping([unit(TALL, 1, 80)], BOX)
    data = RULES.model_dump()
    data["stowage"]["max_headboard_gap_cm"] = {"value": 2, "source": "test", "verified": False}
    two_cm = type(RULES).model_validate(data)
    assert "forward" not in tipping([unit(TALL, 1, 80)], BOX, two_cm)


@pytest.mark.req("AR-03")
def test_small_voids_across_the_width_add_up_too() -> None:
    units = [unit(box((100, 74, 100)), MIDDLE, 0), unit(box((100, 74, 100)), MIDDLE, 80),
             unit(box((100, 74, 100)), MIDDLE, 160)]  # fmt: skip
    found = [v for v in _voids(check(units, BOX)) if "along the width" in v.message]
    assert [v.measured for v in found] == [pytest.approx(18)]


@pytest.mark.req("AR-02")
def test_the_l_rear_wall_is_capped_at_3100_dan() -> None:
    big = copy.deepcopy(BOX)
    big["weights"] = {"gross_vehicle_weight_kg": 26000, "tare_kg": 11000, "payload_kg": 15000}
    big["supports"][0]["tare_load_kg"], big["supports"][1]["tare_load_kg"] = 6500, 4500
    found = _walls(check([unit(box((100, 200, 50), 9000), 500, 20)], big))
    assert [v.limit for v in found] == [pytest.approx(31000)]
