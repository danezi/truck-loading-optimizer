"""Tests for the extreme-point constructive heuristic (plan step P1.16, ADR-0018).

Acceptance criteria: the same input and seed give a byte-identical plan; every plan produced on
random instances passes the validator with zero errors (property test). The validator is the
independent second implementation (ADR-0004): the engine never imports it, the tests do.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import (
    ADR,
    COMPAT,
    REEFER,
    RULES,
    SIDE_DOOR_VAN,
    TRACTOR,
    TRAILER,
    TRUCK,
    VAN,
    ZONED,
    box,
    build,
    errors,
    load_list,
    reasons,
)
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.plan import UnplacedReason
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, build_plan
from tlo_engine import hold as hold_module

# --- OP-05: determinism ---------------------------------------------------------------------


@pytest.mark.req("OP-05")
def test_the_same_input_and_seed_give_the_same_bytes() -> None:
    lines = [{"article": box((60, 40, 40)), "quantity": 20},
             {"article": box((120, 80, 100), 200)}]  # fmt: skip
    assert build(lines).to_json() == build(lines).to_json()
    shuffled = [build_plan(load_list(lines), _vehicle(TRUCK), RULES, COMPAT, ADR, seed=3,
                           parameters=EngineParameters(shuffle_ties=True)).to_json()
                for _ in range(2)]  # fmt: skip
    assert shuffled[0] == shuffled[1]


def _vehicle(data: dict[str, Any]) -> Vehicle:
    return Vehicle.model_validate(data)


@pytest.mark.req("OP-05")
def test_the_provenance_records_engine_rules_and_seed() -> None:
    plan = build([{"article": box((60, 40, 40))}], seed=42)
    provenance = plan.provenance
    assert (provenance.seed, provenance.rule_set_id, provenance.engine_version) == (
        42,
        RULES.id,
        "0.5.0",
    )
    assert provenance.compatibility_id == COMPAT.id


# --- CA-01: placement -----------------------------------------------------------------------


@pytest.mark.req("CA-01")
def test_boxes_fill_the_floor_from_the_headboard() -> None:
    plan = build([{"article": box((100, 80, 80)), "quantity": 6}])
    assert len(plan.placements) == 6
    first = plan.loading_sequence()[0]
    assert (first.position.x_cm, first.position.y_cm, first.position.z_cm) == (0, 0, 0)
    assert errors(plan) == []


@pytest.mark.req("CA-01")
def test_boxes_are_stacked_only_where_everything_holds() -> None:
    # 90 kg: moved with equipment. Two people cannot carry a crate as wide as the body: no
    # lane is left beside it (ADR-0068).
    stackable = box(
        (100, 245, 60),
        90,
        stacking={"max_levels": 3, "max_load_on_top_kg": 200},
        packaging={"type": "wooden_crate"},
    )
    plan = build([{"article": stackable, "quantity": 20}], vehicle=TRUCK)
    assert any(p.position.z_cm > 0 for p in plan.placements)
    assert errors(plan) == []


STACKED_CRATE = box((100, 100, 70), 90, orientation={"this_side_up": True},
                    stacking={"max_levels": 3, "max_load_on_top_kg": 200},
                    packaging={"type": "wooden_crate"})  # fmt: skip


@pytest.mark.req("AR-04")
def test_units_stable_alone_are_not_stacked_into_a_column_that_tips() -> None:
    # 100 x 100 x 70 crates: alone 50 / 35 = 1.43; two stacked 50 / 70 = 0.71 < 0.8 forward.
    # Curtains without certification block nothing: the floor holds 14 of them, the others
    # must stay unplaced rather than tip as a stack.
    open_truck = {**TRUCK, "equipment": {"body_certification": "none"}}
    plan = build([{"article": STACKED_CRATE, "quantity": 20}], vehicle=open_truck)
    assert all(p.position.z_cm == 0 for p in plan.placements)
    assert set(reasons(plan).values()) <= {UnplacedReason.TIPPING, UnplacedReason.NO_SPACE}
    assert errors(plan) == []


@pytest.mark.req("AR-04")
def test_a_column_held_by_rigid_walls_and_neighbours_is_stacked() -> None:
    # In a box body the same crates stand in rows against the headboard and both side walls:
    # each stack is held up to its centre of gravity by a chain of contacts to a wall.
    box_truck = {**TRUCK, "body_type": "box", "openings": [TRUCK["openings"][0]]}
    plan = build([{"article": STACKED_CRATE, "quantity": 20}], vehicle=box_truck)
    assert any(p.position.z_cm > 0 for p in plan.placements)
    assert errors(plan) == []


@pytest.mark.req("AR-04")
def test_units_low_enough_are_still_stacked() -> None:
    crate = box((100, 100, 60), 90, orientation={"this_side_up": True},
                stacking={"max_levels": 3, "max_load_on_top_kg": 200},
                packaging={"type": "wooden_crate"})  # fmt: skip
    plan = build([{"article": crate, "quantity": 20}], vehicle=TRUCK)
    assert any(p.position.z_cm > 0 for p in plan.placements)
    assert errors(plan) == []


@pytest.mark.req("OP-07")
def test_a_tall_narrow_unit_is_left_out_for_tipping() -> None:
    plan = build([{"article": box((40, 40, 200), 30, orientation={"this_side_up": True})}])
    assert reasons(plan) == {"L0/1": UnplacedReason.TIPPING}


@pytest.mark.req("OP-07")
def test_units_that_do_not_fit_get_their_reason() -> None:
    plan = build([{"article": box((800, 300, 300))}, {"article": box((50, 50, 50), 20000)}])
    found = reasons(plan)
    assert found["L0/1"] is UnplacedReason.DOES_NOT_FIT_VEHICLE
    assert found["L1/1"] is UnplacedReason.PAYLOAD


@pytest.mark.req("OP-07")
def test_without_a_tare_split_nothing_is_loaded() -> None:
    unknown = copy.deepcopy(TRUCK)
    for support in unknown["supports"]:
        del support["tare_load_kg"]
    plan = build([{"article": box((60, 40, 40))}], vehicle=unknown)
    assert plan.placements == ()
    assert reasons(plan) == {"L0/1": UnplacedReason.MISSING_DATA}
    assert "tare" in (plan.unplaced[0].detail or "")


@pytest.mark.req("OP-07")
def test_incompatible_dangerous_goods_are_not_loaded_together() -> None:
    def goods(un: str, adr_class: str, labels: list[str], code: str | None = None) -> Any:
        data: dict[str, Any] = {"un_number": un, "adr_class": adr_class, "labels": labels}
        if code:
            data["classification_code"] = code
        return box((60, 40, 40), 20, categories=(), dangerous_goods=data)

    plan = build([{"article": goods("1203", "3", ["3"])},
                  {"article": goods("0081", "1", ["1"], "1.1D")}])  # fmt: skip
    assert len(plan.placements) == 1
    assert list(reasons(plan).values()) == [UnplacedReason.INCOMPATIBLE_GOODS]
    assert errors(plan) == []


@pytest.mark.req("OP-07")
def test_later_stops_go_deep_and_earlier_stops_near_the_doors() -> None:
    lines = [{"article": box((100, 245, 100), 50), "stop_id": "S1", "quantity": 2},
             {"article": box((100, 245, 100), 50), "stop_id": "S2", "quantity": 2}]  # fmt: skip
    plan = build(lines, stops=2)
    xs = {p.unit_id[:2]: p.position.x_cm for p in plan.placements}
    assert xs["L1"] < xs["L0"]
    assert errors(plan) == []


@pytest.mark.req("OP-07")
def test_mandatory_units_left_out_are_reported() -> None:
    plan = build([{"article": box((800, 300, 300)), "priority": "mandatory"}])
    assert plan.has_errors


@pytest.mark.req("LI-04")
def test_a_unit_without_a_way_out_is_refused_when_later_stops_exist() -> None:
    lines = [
        {"article": box((60, 40, 40)), "stop_id": "S1"},
        {"article": box((60, 40, 40)), "stop_id": "S2"},
    ]
    plan = build(lines, SIDE_DOOR_VAN, stops=2)
    assert errors(plan) == []
    # The last stop may sit without a way out; stop 1 must lie within the side door's span.
    first_stop = [p for p in plan.placements if p.unit_id.startswith("L0")]
    assert all(p.position.x_cm >= 100 for p in first_stop)


@pytest.mark.req("RE-01")
def test_a_semi_trailer_is_loaded_with_its_tractor() -> None:
    plan = build(
        [
            {
                "article": box((120, 100, 100), 500, packaging={"type": "wooden_crate"}),
                "quantity": 10,
            }
        ],
        TRAILER,
        tractor=TRACTOR,
    )
    assert len(plan.placements) == 10
    assert errors(plan) == []
    with pytest.raises(ValueError, match="semi-trailer"):
        build([{"article": box((60, 40, 40))}], TRUCK, tractor=TRACTOR)


# --- OP-07: every plan passes the validator -------------------------------------------------


DANGEROUS = (
    {"un_number": "1203", "adr_class": "3", "labels": ["3"]},
    {"un_number": "1830", "adr_class": "8", "labels": ["8"]},
    {"un_number": "2810", "adr_class": "6.1", "labels": ["6.1"]},
    {"un_number": "3480", "adr_class": "9", "labels": ["9A"]},
    {"un_number": "1263", "adr_class": "3", "labels": [], "limited_quantity": True},
    {"un_number": "0081", "adr_class": "1", "labels": ["1"], "classification_code": "1.1D"},
    {"un_number": "0012", "adr_class": "1", "labels": ["1.4"], "classification_code": "1.4S"},
)


@st.composite
def articles(draw: st.DrawFn) -> dict[str, Any]:
    size = (draw(st.integers(20, 160)), draw(st.integers(20, 120)), draw(st.integers(10, 120)))
    mass = draw(st.integers(1, 400))
    category = draw(
        st.sampled_from(
            [
                "general",
                "food",
                "chemical",
                "textile",
                "glass",
                "furniture",
                "liquid",
                "pharmaceutical",
            ]
        )
    )
    extra: dict[str, Any] = {}
    packaging = draw(
        st.sampled_from(
            ["none", "single_wall_carton", "double_wall_carton", "wooden_crate", "unknown"]
        )
    )
    extra["packaging"] = {"type": packaging}
    if draw(st.booleans()):
        extra["stacking"] = {"max_levels": draw(st.integers(1, 4))}
        if extra["stacking"]["max_levels"] > 1 and draw(st.booleans()):
            extra["stacking"]["max_load_on_top_kg"] = draw(st.integers(1, 800))
    if draw(st.integers(0, 4)) == 0:
        extra["mass_source"] = "estimated"
        extra["mass_low_kg"] = max(1, mass // 2)
    article = box(size, mass, (category,), **extra)
    if draw(st.integers(0, 4)) == 0:
        article["center_of_gravity"] = {
            "x_cm": size[0] * draw(st.floats(0.2, 0.8)),
            "y_cm": size[1] / 2,
            "z_cm": size[2] / 2,
        }
    if draw(st.integers(0, 5)) == 0:
        low, high = draw(st.sampled_from([(-25, -15), (0, 8), (2, 8), (2, 25), (-25, 8)]))
        article["contents"] = {
            "fragility": "low",
            "categories": ["food"],
            "temperature_min_c": low,
            "temperature_max_c": high,
        }
    if draw(st.integers(0, 5)) == 0:
        article["dangerous_goods"] = dict(draw(st.sampled_from(DANGEROUS)))
        article["contents"] = {"fragility": "low", "categories": []}
    kind = draw(
        st.sampled_from(
            [
                "box",
                "box",
                "box",
                "pallet",
                "cylinder",
                "lying",
                "bag",
                "ibc",
                "machine",
                "roll_cage",
                "long_goods",
            ]
        )
    )
    dims = {"length_cm": size[0], "width_cm": size[1], "height_cm": size[2]}
    if kind == "pallet":
        article["shape"] = {
            "kind": "pallet",
            "pallet_type": "eur",
            "size": {"length_cm": 120, "width_cm": 80, "height_cm": draw(st.integers(20, 100))},
        }
        article["packaging"] = {"type": "none"}
        article.pop("center_of_gravity", None)
    elif kind in ("cylinder", "lying"):
        article["shape"] = {
            "kind": "cylinder",
            "diameter_cm": draw(st.integers(30, 80)),
            "length_cm": draw(st.integers(30, 100)),
            "axis": "vertical" if kind == "cylinder" else "longitudinal",
        }
        article["packaging"] = {"type": "drum"}
        article.pop("center_of_gravity", None)
    elif kind in ("bag", "ibc", "machine", "roll_cage"):
        article["shape"] = {"kind": kind, "size": dims}
        article["packaging"] = {"type": "none"}
    elif kind == "long_goods":
        article["shape"] = {
            "kind": "long_goods",
            "size": {
                "length_cm": max(size) + 100,
                "width_cm": min(size[:2]),
                "height_cm": min(size[2], min(size[:2])),
            },
        }
        article["packaging"] = {"type": "none"}
        article.pop("center_of_gravity", None)
    return article


VARIANTS = (
    (VAN, None),
    (TRUCK, None),
    (SIDE_DOOR_VAN, None),
    (ZONED, None),
    (REEFER, None),
    (TRAILER, TRACTOR),
)


@st.composite
def instances(
    draw: st.DrawFn,
) -> tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None]:
    stops = draw(st.integers(0, 3))
    lines = []
    for _ in range(draw(st.integers(1, 8))):
        line: dict[str, Any] = {
            "article": draw(articles()),
            "quantity": draw(st.integers(1, 6)),
            "priority": draw(st.sampled_from(["mandatory", "desired", "optional"])),
        }
        if stops:
            line["stop_id"] = f"S{draw(st.integers(1, stops))}"
        lines.append(line)
    vehicle, tractor = draw(st.sampled_from(VARIANTS))
    return lines, vehicle, stops, tractor


@pytest.mark.req("OP-07")
def _assert_valid_plan(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None], seed: int
) -> int:
    """Build the plan of a random instance, check it has no validator error; its unit count."""
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, seed, tractor)
    assert errors(plan) == []
    assert len(plan.placements) + len(plan.unplaced) == len(plan.units())
    return len(plan.units())


@pytest.mark.req("CA-01")
@pytest.mark.req("LI-04")
@pytest.mark.req("AR-04")
@pytest.mark.req("ST-01")
@pytest.mark.req("MA-04")
@pytest.mark.req("MA-05")
@pytest.mark.req("EM-03")
@pytest.mark.req("LO-04")
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), seed=st.integers(0, 2**31))
def test_every_plan_passes_the_validator_without_errors(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None], seed: int
) -> None:
    _assert_valid_plan(instance, seed)


@pytest.mark.req("OP-01")
@pytest.mark.req("AR-04")
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), seed=st.integers(0, 2**31))
def test_the_refusal_memo_never_changes_a_plan(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None], seed: int
) -> None:
    # The memo only saves time: the plan is the same, byte for byte, without it (ADR-0005).
    lines, vehicle, stops, tractor = instance
    remembered = build(lines, vehicle, stops, seed, tractor).model_dump_json()
    hold_module.REFUSAL_MEMO = False  # type: ignore[misc]
    try:
        computed = build(lines, vehicle, stops, seed, tractor).model_dump_json()
    finally:
        hold_module.REFUSAL_MEMO = True  # type: ignore[misc]
    assert remembered == computed


# The Phase 1 gate (P1.49) asks for zero validator errors on 1 000 random instances (up to 48
# units each; warnings such as gaps are allowed). The same 1 000 instances every run
# (derandomize, for the Hypothesis version locked in uv.lock), so that the gate is reproducible;
# about 30 s. The count is checked, so that a run cannot pass with fewer instances.
GATE_INSTANCES = 1000


@pytest.mark.req("QL-02")
@pytest.mark.req("OP-07")
def test_a_thousand_random_instances_pass_the_validator_without_errors() -> None:
    units: list[int] = []

    @settings(max_examples=GATE_INSTANCES, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])  # fmt: skip
    @given(instance=instances(), seed=st.integers(0, 2**31))
    def check(
        instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
        seed: int,
    ) -> None:
        units.append(_assert_valid_plan(instance, seed))

    check()
    assert len(units) == GATE_INSTANCES
    assert sum(units) > 10 * GATE_INSTANCES


@pytest.mark.req("CA-06")
@pytest.mark.req("OP-06")
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), seed=st.integers(0, 2**31))
def test_every_unplaced_unit_has_a_typed_reason_and_its_detail(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None], seed: int
) -> None:
    lines, vehicle, stops, tractor = instance
    plan = build(lines, vehicle, stops, seed, tractor)
    for item in plan.unplaced:
        assert isinstance(item.reason, UnplacedReason)
        assert item.detail
        assert item.requirement_ids


@pytest.mark.req("SA-06")
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=instances(), seed=st.integers(0, 2**31))
def test_optional_units_never_take_the_place_of_mandatory_ones(
    instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None], seed: int
) -> None:
    lines, vehicle, stops, tractor = instance
    mandatory_only = [ln for ln in lines if ln["priority"] == "mandatory"]
    if not mandatory_only:
        return
    with_all = build(lines, vehicle, stops, seed, tractor)
    alone = build(mandatory_only, vehicle, stops, seed, tractor)

    # Lines keep their identifiers only by position, so compare by line content.
    def loaded(plan: Any, source: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        # Mandatory units go first: same rotation and position in both runs, in the same order.
        # A later unit may be inserted before them in the loading order (ADR-0068), so the
        # order among themselves is compared, not the ranks.
        index = {f"L{i}": source[i] for i in range(len(source))}
        mandatory = sorted((p for p in plan.placements
                            if index[p.unit_id.split("/")[0]]["priority"] == "mandatory"),
                           key=lambda p: p.loading_rank)  # fmt: skip
        return [(repr(index[p.unit_id.split("/")[0]]), int(p.unit_id.split("/")[1]),
                 p.rotation.value, p.position.as_tuple()) for p in mandatory]  # fmt: skip

    assert loaded(with_all, lines) == loaded(alone, mandatory_only)
