"""Tests of the top-over lashing mode in the validator (P2.86, P2.91; ADR-0079, ADR-0081).

Reference values (g = 9.80665 m/s², default rule sets: sideways tipping c 0.6, c_z 1, fs 1.25
forward / 1.1 otherwise, k 2, STF 2500 N, f_mu 0.75, planed wood on plywood mu 0.30, leg cap
60 degrees, clamp 2 x 5000 N per strap).

The reference crate is 200 x 60 x 200 cm, 300 kg, centred across a 240 cm flatbed: it stands
forward (b/h = 100 / 100) but tips sideways (30 / 100 below 0.6). Its stack count with the legs
at 60 degrees is 3 (forward sliding, reading B: (0.8 - 0.225) x 300 x g x 1.25 / (2 x 0.225 x
sin 60 x 2500) = 2.17 -> 3); its tipping count 1.
"""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from test_securing import FLATBED, RULES, box, unit
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rules import SourcedValue
from tlo_validator.edges import edge_purpose, required_edge_protectors
from tlo_validator.floor import check_floor
from tlo_validator.loads import check_loads, propagate_loads, strap_clamps
from tlo_validator.securing import check_securing
from tlo_validator.strapping import clamp_loads_n, strap_paths, strap_values

COMPAT = load_default_compatibility()
Y = 90.0  # the crate centred across the 240 cm width
CRATE = box((200, 60, 200), 300, underside_material="wood",
            packaging={"type": "wooden_crate"})  # fmt: skip
XS = (280.0, 350.0, 420.0)  # three straps over the crate at x 250..450, its centre at 350


def vehicle(capacity: float = 20_000.0, **weights: Any) -> dict[str, Any]:
    """The 18 t flatbed (no walls, plywood floor) with outer-rail points every 10 cm."""
    data = copy.deepcopy(FLATBED)
    data["floor"] = {"material": "plywood"}
    points = []
    for x in range(250, 460, 10):
        points += [{"position": {"x_cm": float(x), "y_cm": -5.0, "z_cm": 0.0},
                    "capacity_n": capacity},
                   {"position": {"x_cm": float(x), "y_cm": 245.0, "z_cm": 0.0},
                    "capacity_n": capacity}]  # fmt: skip
    data["equipment"] = {"lashing_points": points}
    data["weights"] = {**data["weights"], **weights}
    return data


def anchors(data: dict[str, Any], x: float) -> tuple[int, int]:
    """The indexes of the left and right outer-rail points at ``x``."""
    points = data["equipment"]["lashing_points"]
    found = [i for i, p in enumerate(points) if p["position"]["x_cm"] == x]
    left = next(i for i in found if points[i]["position"]["y_cm"] < 120)
    right = next(i for i in found if points[i]["position"]["y_cm"] > 120)
    return left, right


def strapped(units: list[dict[str, Any]], xs: tuple[float, ...] = XS,
             vehicle_data: dict[str, Any] | None = None, *, mode: bool = True,
             credited_to: str = "L0/1", after_rank: int | None = None,
             securing: dict[str, Any] | None = None,
             stops: list[str] | None = None) -> LoadPlan:  # fmt: skip
    """The units on the flatbed with straps at ``xs``, credited to ``credited_to``."""
    data = vehicle_data or vehicle()
    lines = []
    for i, u in enumerate(units):
        line: dict[str, Any] = {"id": f"L{i}", "article": u["article"]}
        if stops:
            line["stop_id"] = stops[i]
        lines.append(line)
    load_list: dict[str, Any] = {
        "name": "l",
        "lines": lines,
        "securing": {"top_over_lashing": mode, **(securing or {})},
    }
    if stops:
        load_list["stops"] = [
            {"id": s, "sequence": n, "name": s} for n, s in enumerate(sorted(set(stops)), start=1)
        ]
    straps = []
    for x in sorted(xs):
        left, right = anchors(data, x)
        straps.append({"left_anchor": left, "right_anchor": right, "x_cm": x,
                       "credited_to": credited_to,
                       "after_rank": after_rank or len(units)})  # fmt: skip
    return LoadPlan.model_validate({
        "name": "p", "vehicle": data, "load_list": load_list,
        "placements": [{"unit_id": f"L{i}/1", "loading_rank": i + 1, "rotation": u["rotation"],
                        "position": {"x_cm": u["position"][0], "y_cm": u["position"][1],
                                     "z_cm": u["position"][2]}}
                       for i, u in enumerate(units)],
        "straps": straps if mode else [],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


def protected(plan: LoadPlan) -> LoadPlan:
    """The plan with the edge protectors its straps need, as the engine lists them (ADR-0083)."""
    values = strap_values(plan, RULES)
    assert not isinstance(values, str)
    needed = required_edge_protectors(plan, strap_paths(plan, values))
    articles = {u.id: u.article for u in plan.units()}
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps", None)
    kept = [e for e in data.get("equipment", []) if e["kind"] != "edge_protector"]
    edges = [{"kind": "edge_protector", "unit_ids": [u], "straps": sorted(needed[u]),
              "purpose": edge_purpose(articles[u]), "reason": "edge protector"}
             for u in sorted(needed, key=lambda u: ranks[u])]  # fmt: skip
    data["equipment"] = kept + edges
    return LoadPlan.model_validate(data)


def findings(plan: LoadPlan, code: ViolationCode) -> list[Any]:
    return [v for v in check_securing(plan, RULES).violations if v.code is code]


def sideways(plan: LoadPlan) -> list[Any]:
    return [v for v in findings(plan, ViolationCode.TIPPING)
            if " can tip left" in v.message or " can tip right" in v.message]  # fmt: skip


# --- the credit -------------------------------------------------------------------------------


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_three_straps_hold_the_crate_and_say_so() -> None:
    held = strapped([unit(CRATE, 250, Y)])
    assert sideways(held) == []
    (required,) = findings(held, ViolationCode.LASHING_REQUIRED)
    assert required.severity is Severity.WARNING
    assert (required.measured, required.limit) == (3.0, 3.0)
    for words in ("valid only with these straps", "not verified against EN 12195-1",
                  "trained person", "not a certification", "legs at 60 degrees"):  # fmt: skip
        assert words in required.message
    # The indicative warning gives way to the required one.
    assert findings(held, ViolationCode.LASHING) == []
    assert held.valid_only_with_straps


@pytest.mark.req("AR-04")
def test_without_the_mode_the_crate_still_tips_sideways() -> None:
    off = strapped([unit(CRATE, 250, Y)], mode=False)
    assert len(sideways(off)) == 2
    assert findings(off, ViolationCode.LASHING_REQUIRED) == []
    assert "lashing mode" not in sideways(off)[0].message


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_one_strap_too_few_leaves_the_tipping_error_with_the_reason() -> None:
    short = strapped([unit(CRATE, 250, Y)], xs=(280.0, 420.0))
    errors = sideways(short)
    assert len(errors) == 2
    assert "needs 3 straps" in errors[0].message
    assert errors[0].severity is Severity.ERROR


GRID = tuple(float(x) for x in range(250, 460, 10))
LOW = box((200, 60, 50), 50, underside_material="wood", packaging={"type": "wooden_crate"})


def tipping_units(plan: LoadPlan) -> set[tuple[str, ...]]:
    return {v.unit_ids for v in sideways(plan)}


@pytest.mark.req("AR-04")
@settings(max_examples=60, deadline=None)
@given(xs=st.sets(st.sampled_from(GRID), min_size=1, max_size=4), data=st.data(),
       credited=st.sampled_from(["L0/1", "L1/1"]), rank=st.integers(1, 2))  # fmt: skip
def test_removing_a_strap_never_turns_a_tipping_error_into_a_credit(
    xs: set[float], data: st.DataObject, credited: str, rank: int
) -> None:
    # ADR-0079 Confirmation: within the practical limit (at most 4 straps over the 200 cm
    # crate) and with straps of the same legs, a plan with one strap less keeps every sideways
    # tipping error of the plan with it. A second stack (a low crate) lies under every strap.
    units = [unit(CRATE, 250, Y), unit(LOW, 250, 0)]
    drop = data.draw(st.sampled_from(sorted(xs)))
    full = strapped(units, xs=tuple(xs), credited_to=credited, after_rank=rank)
    fewer = strapped(units, xs=tuple(xs - {drop}), credited_to=credited, after_rank=rank)
    assert tipping_units(full) <= tipping_units(fewer)


@pytest.mark.req("AR-04")
def test_forward_tipping_is_never_credited() -> None:
    short = box((100, 60, 200), 150, underside_material="wood", packaging={"type": "wooden_crate"})
    plan = strapped([unit(short, 300, Y)], xs=(330.0, 370.0))
    forward = [v for v in findings(plan, ViolationCode.TIPPING) if "tip forward" in v.message]
    assert forward
    assert "lashing mode" not in forward[0].message


# --- rules of ADR-0079 section 2 ---------------------------------------------------------------


def refused(plan: LoadPlan) -> str:
    errors = sideways(plan)
    assert errors, "the straps were credited"
    return errors[0].message.split("does not hold it: ")[1]


@pytest.mark.req("AR-05")
def test_a_taller_neighbour_lifts_the_strap_off_the_crate() -> None:
    neighbour = box((200, 60, 250), 300, underside_material="wood",
                    packaging={"type": "wooden_crate"})  # fmt: skip
    plan = strapped([unit(CRATE, 250, Y), unit(neighbour, 250, Y + 70)])
    assert "a neighbour lifts it" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_neighbour_as_high_flattens_the_leg_below_the_minimum() -> None:
    neighbour = box((200, 60, 200), 300, underside_material="wood",
                    packaging={"type": "wooden_crate"})  # fmt: skip
    plan = strapped([unit(CRATE, 250, Y), unit(neighbour, 250, Y + 70)])
    assert "at 0 degrees, below 30" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_raised_anchor_gives_no_credit() -> None:
    # From (0, 150) to the top edge (90, 200): atan(50 / 90) = 29 degrees, below 30.
    data = vehicle()
    for point in data["equipment"]["lashing_points"]:
        if point["position"]["y_cm"] < 0:
            point["position"] = {**point["position"], "y_cm": 0.0, "z_cm": 150.0}
    reason = refused(strapped([unit(CRATE, 250, Y)], vehicle_data=data))
    assert "degrees, below 30" in reason
    # It fails where the crate stands: the reason does not blame the placement tolerance.
    assert "placement tolerance" not in reason


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("weights", [{"gross_vehicle_weight_kg": 3500, "tare_kg": 1500,
                                      "payload_kg": 2000}])  # fmt: skip
def test_a_van_gets_no_credit(weights: dict[str, float]) -> None:
    data = vehicle(**weights)
    data["supports"] = [
        {"label": "f", "kind": "axle_group", "x_cm": -100, "max_load_kg": 1800,
         "steering": True, "tare_load_kg": 900},
        {"label": "r", "kind": "axle_group", "x_cm": 400, "max_load_kg": 2000, "driven": True,
         "tare_load_kg": 600},
    ]  # fmt: skip
    assert "van" in refused(strapped([unit(CRATE, 250, Y)], vehicle_data=data))


@pytest.mark.req("AR-05")
def test_an_anchor_below_the_strap_lc_gives_no_credit() -> None:
    plan = strapped([unit(CRATE, 250, Y)], vehicle_data=vehicle(capacity=10_000.0))
    assert "below the strap LC" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_strap_across_two_stops_gives_no_credit() -> None:
    low = box((200, 60, 50), 50, packaging={"type": "wooden_crate"})
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 0)], stops=["A", "B"])
    assert "several stops" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_unit_loaded_after_the_strap_gives_no_credit() -> None:
    low = box((200, 60, 50), 50, packaging={"type": "wooden_crate"})
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 0)], after_rank=1)
    assert "loaded after the strap" in refused(plan)


@pytest.mark.req("AR-05")
def test_too_little_room_to_the_roof_gives_no_credit() -> None:
    tall = box((200, 60, 298), 300, underside_material="wood", packaging={"type": "wooden_crate"})
    assert "cannot be applied" in refused(strapped([unit(tall, 250, Y)]))


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("packaging", ["film", "unknown", "other"])
def test_a_packaging_that_may_give_way_gives_no_credit(packaging: str) -> None:
    soft = box((200, 60, 200), 300, underside_material="wood", packaging={"type": packaging})
    assert "may give way" in refused(strapped([unit(soft, 250, Y)]))


@pytest.mark.req("AR-05")
def test_cartons_get_the_edge_protector_and_re_tension_note() -> None:
    carton = box((200, 60, 200), 60, underside_material="wood",
                 packaging={"type": "double_wall_carton"})  # fmt: skip
    (required,) = findings(strapped([unit(carton, 250, Y)]), ViolationCode.LASHING_REQUIRED)
    assert "edge protectors on every edge" in required.message
    assert "re-tension" in required.message


@pytest.mark.req("AR-05")
def test_a_strap_off_the_end_of_the_crate_does_not_count() -> None:
    # At x 250 the swept range (245..255 with the 5 cm margin) leaves the crate: the two others
    # hold the block (one on each side of x 350) but the stack needs 3.
    plan = strapped([unit(CRATE, 250, Y)], xs=(250.0, 300.0, 420.0))
    assert "needs 3 straps" in refused(plan)
    assert "2 listed straps bear on it" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_long_block_needs_a_strap_on_each_side_of_its_centre() -> None:
    plan = strapped([unit(CRATE, 250, Y)], xs=(260.0, 280.0, 300.0))
    assert "each side of its centre of gravity" in refused(plan)


@pytest.mark.req("AR-05")
def test_more_straps_than_one_per_50_cm_is_impractical() -> None:
    plan = strapped([unit(CRATE, 250, Y)], xs=(270.0, 300.0, 330.0, 360.0, 390.0))
    assert "impractical" in refused(plan)


@pytest.mark.req("AR-05")
def test_a_weaker_declared_strap_needs_more_straps() -> None:
    # STF 1000 N: (0.8 - 0.225) x 300 x g x 1.25 / (2 x 0.225 x sin 60 x 1000) = 5.4 -> 6.
    plan = strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": 1000.0})
    assert "needs 6 straps" in refused(plan)
    # A stronger declared strap counts as the rule set's.
    stronger = strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": 9000.0})
    assert sideways(stronger) == []


# --- clamp force (rules 13 and 14) -------------------------------------------------------------


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_each_strap_presses_its_full_clamp_force_on_every_unit_it_touches() -> None:
    plan = strapped([unit(CRATE, 250, Y)])
    clamp, errors = strap_clamps(plan, RULES, COMPAT)
    assert errors == []
    assert clamp == {"L0/1": 3 * 2 * 5000.0}
    loads = propagate_loads(plan, clamp)
    assert loads.on_top_n["L0/1"] == pytest.approx(30_000.0)
    assert loads.floor_n == pytest.approx(30_000.0 + 300 * 9.80665)


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_the_clamp_force_passes_down_a_stack_and_loads_the_floor() -> None:
    base = box((200, 60, 100), 200, underside_material="wood", packaging={"type": "wooden_crate"})
    top = box((200, 60, 100), 100, underside_material="wood", packaging={"type": "wooden_crate"})
    plan = strapped([unit(base, 250, Y), unit(top, 250, Y, 100)])
    clamp, _ = strap_clamps(plan, RULES, COMPAT)
    assert clamp == {"L1/1": 30_000.0}
    loads = propagate_loads(plan, clamp)
    assert loads.on_top_n["L0/1"] == pytest.approx(30_000.0 + 100 * 9.80665)
    rated = copy.deepcopy(plan.model_dump(mode="json"))
    rated["vehicle"]["floor"]["max_load_kg_per_m2"] = 2000.0
    rated.pop("valid_only_with_straps")
    with_floor = LoadPlan.model_validate(rated)
    pressure = [v for v in check_floor(with_floor, RULES) if v.code is ViolationCode.FLOOR_LOAD]
    # (300 kg + 30 000 N / g) on 1.2 m² is about 2799 kg/m², above 2000.
    assert pressure
    assert pressure[0].measured == pytest.approx((300 + 30_000 / 9.80665) / 1.2)


@pytest.mark.req("AR-05")
def test_the_floor_check_needs_the_rule_set_for_a_plan_with_straps() -> None:
    with pytest.raises(ValueError, match="needs the rule set"):
        check_floor(strapped([unit(CRATE, 250, Y)]))


@pytest.mark.req("AR-05")
@pytest.mark.req("MA-05")
def test_a_strap_on_a_unit_that_takes_nothing_on_top_is_an_error() -> None:
    fragile = box((200, 60, 200), 300, underside_material="wood",
                  packaging={"type": "wooden_crate"},
                  stacking={"nothing_on_top": True})  # fmt: skip
    found = check_loads(strapped([unit(fragile, 250, Y)]), RULES, COMPAT)
    placement = [v for v in found if v.code is ViolationCode.STRAP_PLACEMENT]
    assert placement
    assert placement[0].severity is Severity.ERROR
    assert placement[0].unit_ids == ("L0/1",)


# --- bookkeeping (domain) ----------------------------------------------------------------------


def _data(**change: Any) -> dict[str, Any]:
    data = strapped([unit(CRATE, 250, Y)]).model_dump(mode="json")
    data.pop("valid_only_with_straps")
    for key, value in change.items():
        data[key] = value
    return data


@pytest.mark.req("AR-05")
def test_the_plan_round_trips_with_its_straps_and_derived_flag() -> None:
    plan = strapped([unit(CRATE, 250, Y)])
    again = LoadPlan.model_validate_json(plan.to_json())
    assert again == plan
    assert again.to_json() == plan.to_json()


def _bookkeeping(name: str) -> dict[str, Any]:
    data = _data()
    straps = data["straps"]
    first = straps[0]
    return {
        "mode off": {**data, "load_list": {**data["load_list"], "securing": None}},
        "same side": {**data, "straps": [{**first, "right_anchor": first["left_anchor"] + 2},
                                         *straps[1:]]},
        "x off": {**data, "straps": [{**first, "x_cm": first["x_cm"] + 1}, *straps[1:]]},
        "anchor reused": {**data, "straps": [first, {**straps[1],
                                                     "left_anchor": first["left_anchor"]},
                                             straps[2]]},
        "unsorted": {**data, "straps": list(reversed(straps))},
        "unknown anchor": {**data, "straps": [{**first, "left_anchor": 9999}, *straps[1:]]},
        "not placed": {**data, "straps": [{**s, "credited_to": "L9/1"} for s in straps]},
        "bad rank": {**data, "straps": [{**first, "after_rank": 5}, *straps[1:]]},
        "flag": {**data, "valid_only_with_straps": False},
    }[name]  # fmt: skip


@pytest.mark.req("AR-05")
@pytest.mark.parametrize(("name", "message"), [
    ("mode off", "the top-over lashing mode is off"),
    ("same side", "left anchor on the left half"),
    ("x off", "mean of its anchors"),
    ("anchor reused", "holds more than one strap"),
    ("unsorted", "sorted by x_cm"),
    ("unknown anchor", "is not a lashing point"),
    ("not placed", "which is not placed"),
    ("bad rank", "after rank 5"),
    ("flag", "valid_only_with_straps"),
], ids=lambda v: v if " " not in v or len(v) < 16 else "")  # fmt: skip
def test_the_model_rejects_wrong_strap_bookkeeping(name: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        LoadPlan.model_validate(_bookkeeping(name))


@pytest.mark.req("AR-05")
def test_the_declared_tension_cannot_exceed_the_declared_capacity() -> None:
    with pytest.raises(ValidationError, match="must not exceed strap_lc_n"):
        strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": 6000.0, "strap_lc_n": 5000.0})


@pytest.mark.req("AR-05")
def test_strap_combinations_of_the_reference_crate() -> None:
    # Every subset of the three straps: only all three hold it.
    for size in range(4):
        for xs in itertools.combinations(XS, size):
            plan = strapped([unit(CRATE, 250, Y)], xs=xs, mode=bool(xs))
            assert (sideways(plan) == []) is (size == 3)


# --- review findings and ADR-0079 Confirmation cases -------------------------------------------


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_strap_with_uneven_legs_does_not_hold_the_crate_it_pushes_over() -> None:
    # At the left rail: the left leg drops almost straight (88.6 degrees), the right one runs
    # at 47 degrees. Tipping right, the push T x (cos 47 - cos 88.6) = 0.66 T at 200 cm
    # outweighs sin 47 x 60 cm (ADR-0079 rule 5a).
    plan = strapped([unit(CRATE, 250, 0)])
    assert "uneven legs" in refused(plan)


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_block_bridging_two_floor_stacks_gets_no_credit() -> None:
    half = box((100, 60, 100), 100, underside_material="wood", packaging={"type": "wooden_crate"})
    bridge = box((200, 60, 100), 100, underside_material="wood",
                 packaging={"type": "wooden_crate"})  # fmt: skip
    units = [unit(half, 250, Y), unit(half, 350, Y), unit(bridge, 250, Y, 100)]
    plan = strapped(units, xs=(420.0,))
    errors = [v for v in sideways(plan) if v.unit_ids[0] == "L0/1"]
    assert errors
    assert "several stacks" in errors[0].message


@pytest.mark.req("AR-05")
def test_a_long_block_needs_straps_around_its_centre_even_under_a_short_top() -> None:
    base = box((200, 60, 150), 300, underside_material="wood", packaging={"type": "wooden_crate"})
    top = box((60, 60, 100), 50, underside_material="wood", packaging={"type": "wooden_crate"})
    plan = strapped([unit(base, 250, Y), unit(top, 250, Y, 150)], xs=(260.0, 280.0, 300.0),
                    credited_to="L0/1")  # fmt: skip
    messages = " ".join(v.message for v in sideways(plan))
    assert "each side of its centre of gravity" in messages


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("shape", [
    {"kind": "cylinder", "diameter_cm": 60, "length_cm": 200, "axis": "vertical"},
    {"kind": "bag", "size": {"length_cm": 200, "width_cm": 60, "height_cm": 200}},
], ids=["standing drum", "bag"])  # fmt: skip
def test_shapes_without_straight_top_edges_get_no_credit(shape: dict[str, Any]) -> None:
    article = {**CRATE, "shape": shape}
    assert "not box-like" in refused(strapped([unit(article, 250, Y)]))


@pytest.mark.req("AR-05")
@pytest.mark.req("MA-05")
def test_a_strap_on_a_lying_cylinder_is_an_error() -> None:
    roll = {**CRATE, "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 200,
                               "axis": "longitudinal"}}  # fmt: skip
    found = check_loads(strapped([unit(roll, 250, Y)]), RULES, COMPAT)
    assert [v.unit_ids for v in found if v.code is ViolationCode.STRAP_PLACEMENT] == [("L0/1",)] * 3


@pytest.mark.req("AR-05")
def test_a_listed_strap_that_cannot_be_used_is_an_error_even_without_credit() -> None:
    low = box((200, 60, 50), 50, packaging={"type": "wooden_crate"})
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 0)], after_rank=1)
    placement = [v for v in check_loads(plan, RULES, COMPAT)
                 if v.code is ViolationCode.STRAP_PLACEMENT]  # fmt: skip
    assert len(placement) == 3
    assert all("loaded after the strap" in v.message for v in placement)
    assert all(v.severity is Severity.ERROR for v in placement)


@pytest.mark.req("AR-05")
def test_anchors_too_far_apart_along_the_length_give_no_credit() -> None:
    data = _data()
    first = data["straps"][0]
    right = anchors(data["vehicle"], 300.0)[1]
    data["straps"][0] = {**first, "right_anchor": right, "x_cm": 290.0}
    plan = LoadPlan.model_validate(data)
    assert sideways(plan)
    placement = [v for v in check_loads(plan, RULES, COMPAT)
                 if v.code is ViolationCode.STRAP_PLACEMENT]  # fmt: skip
    assert len(placement) == 1
    assert "apart along the length" in placement[0].message


@pytest.mark.req("AR-05")
def test_a_unit_outside_the_anchors_gives_no_credit() -> None:
    data = vehicle()
    for point in data["equipment"]["lashing_points"]:
        if point["position"]["y_cm"] < 0:
            point["position"] = {**point["position"], "y_cm": 100.0}
    assert "outside its anchors" in refused(strapped([unit(CRATE, 250, Y)], vehicle_data=data))


@pytest.mark.req("AR-05")
def test_an_iso_27956_body_counts_as_a_van() -> None:
    data = vehicle()
    data["equipment"]["body_certification"] = "ISO_27956"
    assert "van" in refused(strapped([unit(CRATE, 250, Y)], vehicle_data=data))


@pytest.mark.req("AR-05")
def test_declared_straps_never_lower_the_clamp_or_the_anchor_bar() -> None:
    weak = strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": 1000.0, "strap_lc_n": 2000.0})
    clamp, _ = strap_clamps(weak, RULES, COMPAT)
    assert clamp == {"L0/1": 30_000.0}  # 3 x 2 x max(5000, rule STF): not the declared 1000
    assert "the declared straps have an LC of 200 daN" in refused(weak)


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_a_touched_neighbour_takes_the_clamp_too_and_the_forces_add_up() -> None:
    plan = strapped([unit(CRATE, 250, Y), unit(LOW, 250, 0)])
    clamp, _ = strap_clamps(plan, RULES, COMPAT)
    assert clamp == {"L0/1": 30_000.0, "L1/1": 30_000.0}
    loads = propagate_loads(plan, clamp)
    assert loads.floor_n == pytest.approx(60_000.0 + 350 * 9.80665)


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_the_clamp_alone_can_crush_a_carton() -> None:
    carton = box((200, 60, 200), 60, underside_material="wood",
                 packaging={"type": "double_wall_carton"})  # fmt: skip
    codes = {v.code for v in check_loads(strapped([unit(carton, 250, Y)]), RULES, COMPAT)}
    plain = {v.code for v in check_loads(strapped([unit(carton, 250, Y)], mode=False), RULES,
                                         COMPAT)}  # fmt: skip
    assert ViolationCode.CRUSH in codes
    assert ViolationCode.CRUSH not in plain


@pytest.mark.req("AR-05")
def test_a_missing_rule_set_value_refuses_the_credit_and_the_clamp_checks() -> None:
    lashing = RULES.lashing.model_copy(update={"strap_anchor_offset_cm": None})
    rules = RULES.model_copy(update={"lashing": lashing})
    plan = strapped([unit(CRATE, 250, Y)])
    errors = [v for v in check_securing(plan, rules).violations if v.code is ViolationCode.TIPPING]
    assert "the rule set lacks lashing.strap_anchor_offset_cm" in errors[0].message
    load_codes = {v.code for v in check_loads(plan, rules, COMPAT)}
    assert ViolationCode.LOAD_ON_TOP in load_codes
    assert ViolationCode.FLOOR_LOAD in {v.code for v in check_floor(plan, rules)}


@pytest.mark.req("AR-04")
def test_the_mode_off_report_equals_the_report_without_securing() -> None:
    off = strapped([unit(CRATE, 250, Y)], mode=False)
    data = off.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    data["load_list"]["securing"] = None
    plain = LoadPlan.model_validate(data)
    assert check_securing(off, RULES) == check_securing(plain, RULES)


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-07")
def test_the_disclaimer_survives_a_long_label() -> None:
    plan = strapped([unit(CRATE, 250, Y)], xs=(260.0, 300.0, 350.0, 420.0))
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    long_id = "X" * 64
    data["load_list"]["lines"][0]["id"] = long_id
    data["placements"][0]["unit_id"] = f"{long_id}/1"
    data["straps"] = [{**s, "credited_to": f"{long_id}/1"} for s in data["straps"]]
    (required,) = findings(LoadPlan.model_validate(data), ViolationCode.LASHING_REQUIRED)
    assert len(required.message) <= 1000
    assert "not a certification" in required.message
    assert required.message.startswith("Valid only with 4 listed top-over straps")


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_the_count_crosses_an_integer_boundary_with_the_tension() -> None:
    # Reading B above: 2.17 straps at STF 2500 N. 2.17 x 2500 / 3 = 1808 N is the STF at which
    # exactly 3 hold it; a little less needs 4.
    exact = (0.8 - 0.225) * 300 * 9.80665 * 1.25 / (2 * 0.225 * math.sin(math.radians(60)) * 3)
    at = strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": exact * 1.001})
    below = strapped([unit(CRATE, 250, Y)], securing={"strap_stf_n": exact * 0.999})
    assert sideways(at) == []
    assert "needs 4 straps" in refused(below)


@pytest.mark.req("AR-05")
def test_an_overhang_across_gives_no_credit() -> None:
    narrow = box((200, 40, 100), 200, underside_material="wood", packaging={"type": "wooden_crate"})
    wide = box((200, 60, 100), 50, underside_material="wood", packaging={"type": "wooden_crate"})
    plan = strapped([unit(narrow, 250, 100), unit(wide, 250, Y, 100)])
    messages = " ".join(v.message for v in sideways(plan))
    assert "overhangs its support across" in messages


@pytest.mark.req("AR-05")
def test_a_turned_crate_is_read_with_its_turned_box() -> None:
    turned = box((60, 200, 200), 300, underside_material="wood",
                 packaging={"type": "wooden_crate"})  # fmt: skip
    plan = strapped([unit(turned, 250, Y, rotation="-W+L+H")])
    assert sideways(plan) == []
    assert findings(plan, ViolationCode.LASHING_REQUIRED)


@pytest.mark.req("AR-05")
@pytest.mark.req("MA-05")
@settings(max_examples=30, deadline=None)
@given(xs=st.sets(st.sampled_from(GRID), min_size=1, max_size=4), fragile=st.booleans())
def test_a_strap_placement_error_names_exactly_the_touched_fragile_units(
    xs: set[float], fragile: bool
) -> None:
    low = box((200, 60, 50), 50, underside_material="wood", packaging={"type": "wooden_crate"},
              stacking={"nothing_on_top": fragile})  # fmt: skip
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 0)], xs=tuple(xs))
    placement = [v for v in check_loads(plan, RULES, COMPAT)
                 if v.code is ViolationCode.STRAP_PLACEMENT]  # fmt: skip
    assert [v.unit_ids for v in placement] == ([("L1/1",)] * len(xs) if fragile else [])


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
@pytest.mark.parametrize("credited", ["L0/1", "L1/1", "L2/1"])
def test_a_row_under_one_strap_is_never_credited_as_one_block(credited: str) -> None:
    # Guard against row blocks (ADR-0080, option B rejected): three crates side by side
    # under one strap path. A straight strap presses only the outer top corners, so the
    # inner crate gets no hold, and an outer one has one flat leg. Each crate keeps its
    # sideways tipping error, yet every one of them takes the clamp force.
    row = [unit(CRATE, 250, y) for y in (30.0, 90.0, 150.0)]
    plan = strapped(row, credited_to=credited)
    clamp, _ = strap_clamps(plan, RULES, COMPAT)
    assert set(clamp) == {"L0/1", "L1/1", "L2/1"}
    tipping = {uid for v in sideways(plan) for uid in v.unit_ids}
    assert tipping == {"L0/1", "L1/1", "L2/1"}


# --- the placement tolerance (plan step P2.91, ADR-0081) ---------------------------------------


def tolerance(t: float | None) -> Any:
    """The rule set with ``lashing.placement_tolerance_cm`` at ``t`` cm, or without it."""
    value = None if t is None else SourcedValue(value=t, source="test", verified=False)
    return RULES.model_copy(update={
        "lashing": RULES.lashing.model_copy(update={"placement_tolerance_cm": value})})  # fmt: skip


def tipping_left(plan: LoadPlan, rules: Any) -> list[str]:
    """The sideways tipping errors the validator reports with ``rules``."""
    return [v.message for v in check_securing(plan, rules).violations
            if v.code is ViolationCode.TIPPING
            and (" can tip left" in v.message or " can tip right" in v.message)]  # fmt: skip


@pytest.mark.req("AR-05")
def test_the_default_rule_set_gives_a_5_cm_placement_tolerance_marked_unverified() -> None:
    value = RULES.lashing.placement_tolerance_cm
    assert value is not None
    assert value.value == 5.0
    assert value.verified is False
    assert "ADR-0081" in value.source


@pytest.mark.req("AR-05")
def test_a_rule_set_without_the_placement_tolerance_credits_no_strap() -> None:
    plan = strapped([unit(CRATE, 250, Y)])
    assert sideways(plan) == []  # credited with the tolerance
    found = tipping_left(plan, tolerance(None))
    assert found
    assert all("the rule set lacks lashing.placement_tolerance_cm" in m for m in found)


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_the_reference_crate_stays_credited_with_the_tolerance_and_keeps_its_count() -> None:
    plan = strapped([unit(CRATE, 250, Y)])
    for t in (0.0, 5.0, 10.0):
        assert tipping_left(plan, tolerance(t)) == []
        required = [v for v in check_securing(plan, tolerance(t)).violations
                    if v.code is ViolationCode.LASHING_REQUIRED]  # fmt: skip
        assert [v.limit for v in required] == [3.0]
    message = next(v.message for v in check_securing(plan, tolerance(5.0)).violations
                   if v.code is ViolationCode.LASHING_REQUIRED)  # fmt: skip
    assert (
        "allows for the floor unit standing up to 5 cm off its position across and along, units "
        "above it placed on it as shown; place the units as the loading steps say, exactly "
        "where they give no tolerance (placement tolerance, project assumption, verify)"
    ) in message


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_strap_near_the_end_of_the_block_does_not_count_within_the_tolerance() -> None:
    # The crate spans x 251..451; the strap at x 260 sweeps from 255 (margin 5). It lies within
    # the crate at its position, but not once the crate stands 5 cm further back. The straps at
    # x 350 and 440 are left, and 350 lies within 5 cm of the centre of gravity (x 351).
    plan = strapped([unit(CRATE, 251, Y)], xs=(260.0, 350.0, 440.0))
    assert tipping_left(plan, tolerance(0.0)) == []
    found = tipping_left(plan, tolerance(5.0))
    assert found
    assert all(
        "each side of its centre of gravity, more than 5 cm from it (placement tolerance)" in m
        for m in found
    )


@pytest.mark.req("AR-05")
@pytest.mark.req("EM-03")
def test_a_neighbour_the_strap_reaches_only_off_position_takes_the_clamp_force() -> None:
    # The crate at y 90..150 under rails at y -5 and 245 (z 0). The left leg runs 136.8 cm over
    # y 60 with the crate in place, 130.0 cm with the crate 5 cm further right: a 133 cm box at
    # y 60..70 is touched only off position, and still takes the strap's clamp force.
    low = box((200, 10, 133), 50, underside_material="wood",
              packaging={"type": "wooden_crate"},
              stacking={"max_levels": 3, "max_load_on_top_kg": 6000})  # fmt: skip
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 60)])
    exact = strap_values(plan, tolerance(0.0))
    off = strap_values(plan, tolerance(5.0))
    assert not isinstance(exact, str)
    assert not isinstance(off, str)
    assert all("L1/1" not in p.touched for p in strap_paths(plan, exact))
    assert all("L1/1" in p.touched for p in strap_paths(plan, off))
    assert clamp_loads_n(strap_paths(plan, off), off)["L1/1"] == off.clamp_n * 3


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_a_refusal_off_position_names_the_placement_tolerance() -> None:
    # Off centre towards the right rail: the legs hold where the crate stands, but the right
    # leg steepens and the left one flattens when it stands 5 cm further right.
    for y in range(90, 150):
        plan = strapped([unit(CRATE, 250, float(y))])
        if tipping_left(plan, tolerance(0.0)) == [] and tipping_left(plan, tolerance(5.0)):
            break
    else:
        pytest.fail("no position is credited exactly but refused within the tolerance")
    assert all("placement tolerance)" in m for m in tipping_left(plan, tolerance(5.0)))


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
@settings(max_examples=60, deadline=None, derandomize=True, database=None)
@given(y=st.floats(60.0, 150.0), t=st.floats(0.5, 12.0), smaller=st.floats(0.0, 1.0))
def test_a_credit_at_a_tolerance_holds_at_every_smaller_one(y: float, t: float,
                                                            smaller: float) -> None:  # fmt: skip
    plan = strapped([unit(CRATE, 250, round(y, 1))])
    if tipping_left(plan, tolerance(t)) == []:
        assert tipping_left(plan, tolerance(t * smaller)) == []


@pytest.mark.req("AR-04")
@pytest.mark.req("AR-05")
def test_the_shifted_position_is_named_in_the_refusal() -> None:
    # 30 cm right of centre: the count fails where the crate stands; with the tolerance the
    # legs at 5 cm further right push it over before any count.
    plan = strapped([unit(CRATE, 250, 120.0)])
    found = tipping_left(plan, tolerance(5.0))
    assert found
    assert all("with L0/1 placed 5 cm further right (placement tolerance), strap " in m
               and "has uneven legs" in m for m in found)  # fmt: skip


@pytest.mark.req("AR-05")
def test_a_unit_that_would_leave_its_lashing_points_off_position_is_not_credited() -> None:
    # Rails at y 3 and 237, the crate at y 5..65: inside them where it stands, outside the
    # left rail 5 cm further left.
    data = vehicle()
    for point in data["equipment"]["lashing_points"]:
        y = point["position"]["y_cm"]
        point["position"] = {**point["position"], "y_cm": 3.0 if y < 0 else 237.0}
    plan = strapped([unit(CRATE, 250, 5.0)], vehicle_data=data)
    found = tipping_left(plan, tolerance(5.0))
    assert found
    assert all("L0/1 would stand outside its lashing points if placed 5 cm further left "
               "(placement tolerance)" in m for m in found)  # fmt: skip


@pytest.mark.req("AR-05")
@pytest.mark.req("MA-05")
def test_a_strap_reaching_a_fragile_top_only_off_position_is_an_error_that_says_so() -> None:
    # The 133 cm box of the clamp test, now taking nothing on top: the strap reaches it only
    # with the crate 5 cm further right, and the error says so.
    low = box((200, 10, 133), 50, underside_material="wood",
              packaging={"type": "wooden_crate"}, stacking={"nothing_on_top": True})  # fmt: skip
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 60)])
    _, exact = strap_clamps(plan, tolerance(0.0), COMPAT)
    _, off = strap_clamps(plan, tolerance(5.0), COMPAT)
    assert not [v for v in exact if v.code is ViolationCode.STRAP_PLACEMENT]
    placement = [v for v in off if v.code is ViolationCode.STRAP_PLACEMENT]
    assert placement
    expected = (
        "presses on L1/1, which takes nothing on top or is a lying cylinder, when L0/1 "
        "stands up to 5 cm off its position (placement tolerance): move the strap"
    )
    assert all(expected in v.message for v in placement)


@pytest.mark.req("AR-05")
def test_the_placement_tolerance_is_bounded_to_30_cm() -> None:
    fields = RULES.lashing.model_dump(mode="json")
    model = type(RULES.lashing)
    fields["placement_tolerance_cm"] = {"value": 30.0, "source": "test", "verified": False}
    assert model.model_validate(fields).placement_tolerance_cm is not None
    fields["placement_tolerance_cm"] = {"value": 30.5, "source": "test", "verified": False}
    with pytest.raises(ValidationError):
        model.model_validate(fields)
