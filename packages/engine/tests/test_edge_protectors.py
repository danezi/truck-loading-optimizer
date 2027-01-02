"""Tests of the edge protectors the engine lists in the lashing mode (plan step P2.93, ADR-0083).

Acceptance criteria: every edge a listed top-over strap bears on gets an edge protector, listed
once per unit with the strap numbers and the right purpose (property tests against the
validator's own derivation); a drum gets none; unknown packaging or undeclared fragility
protects the packaging.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, build, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from test_construct import instances
from test_strapping import MODE, STRONG, box, railed
from tlo_domain.load_list import LoadLine
from tlo_domain.plan import EquipmentItem, EquipmentKind, LoadPlan, ViolationCode
from tlo_domain.rotation import Rotation
from tlo_engine import strapping
from tlo_engine.fill import add_item, suggest_positions
from tlo_engine.geometry import Placed
from tlo_engine.recompute import recompute
from tlo_validator.edges import edge_purpose, required_edge_protectors
from tlo_validator.securing import check_securing
from tlo_validator.strapping import StrapPath, strap_paths, strap_values

#: A tall crate the straps hold sideways (the light reference crates do not tip).
TALL = {**STRONG, "gross_mass_kg": 200,
        "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80, "height_cm": 200}},
        "orientation": {"this_side_up": True, "allowed": ["LWH"]}}  # fmt: skip


def edges_of(plan: LoadPlan) -> tuple[EquipmentItem, ...]:
    """The plan's edge protectors."""
    return tuple(e for e in plan.equipment if e.kind is EquipmentKind.EDGE_PROTECTOR)


def required(plan: LoadPlan) -> dict[str, set[int]]:
    """The validator's required protectors of the plan."""
    values = strap_values(plan, RULES)
    assert not isinstance(values, str)
    return required_edge_protectors(plan, strap_paths(plan, values))


def paths_of(plan: LoadPlan) -> tuple[StrapPath, ...]:
    """The validator's strap paths of the plan."""
    values = strap_values(plan, RULES)
    assert not isinstance(values, str)
    return tuple(strap_paths(plan, values))


def without(plan: LoadPlan, unit_id: str, number: int) -> LoadPlan:
    """The plan with strap ``number`` taken off the protector of ``unit_id``."""
    data = plan.model_dump(mode="json")
    kept = []
    for e in data["equipment"]:
        if e["kind"] == "edge_protector" and e["unit_ids"] == [unit_id]:
            e = {**e, "straps": [n for n in e["straps"] if n != number]}
            if not e["straps"]:
                continue
        kept.append(e)
    data["equipment"] = kept
    return LoadPlan.model_validate(data)


def check_against_the_validator(plan: LoadPlan) -> None:
    """The engine's protectors cover the validator's, once each, with its purpose."""
    listed = edges_of(plan)
    units = [e.unit_ids[0] for e in listed]
    assert len(units) == len(set(units))
    articles = {u.id: u.article for u in plan.units()}
    for item in listed:
        assert item.purpose is edge_purpose(articles[item.unit_ids[0]])  # never a cylinder
        assert item.requirement == "AR-06"
    by_unit = {e.unit_ids[0]: set(e.straps) for e in listed}
    for unit_id, numbers in required(plan).items():
        assert numbers <= by_unit.get(unit_id, set())


@pytest.mark.req("AR-06")
def test_strapped_crates_get_a_protector_under_every_strap_and_pass() -> None:
    plan = build([{"article": TALL, "quantity": 2}], railed(TRUCK), securing=MODE)
    assert plan.straps
    assert errors(plan) == []
    credited = {s.credited_to for s in plan.straps}
    listed = {e.unit_ids[0]: e for e in edges_of(plan)}
    assert credited <= set(listed)
    for root, item in listed.items():
        own = {n for n, s in enumerate(plan.straps, start=1) if s.credited_to == root}
        assert own <= set(item.straps)
        assert item.purpose == "strap"  # wooden crate, low fragility
        assert item.reason.startswith("edge protectors where strap")
        assert "protect the straps from its sharp edges (AR-06)" in item.reason
    check_against_the_validator(plan)
    found = [
        v for v in errors_and_warnings(plan) if v.code is ViolationCode.EDGE_PROTECTOR_REQUIRED
    ]
    assert len(found) == 1


@pytest.mark.req("AR-06")
def test_an_edge_protector_listed_twice_for_a_unit_is_refused() -> None:
    # One item per unit (ADR-0083 option C): the model refuses a repeat, so a split list cannot
    # hide which straps a unit's protector serves.
    plan = build([{"article": TALL, "quantity": 2}], railed(TRUCK), securing=MODE)
    data = plan.model_dump(mode="json")
    first = next(e for e in data["equipment"] if e["kind"] == "edge_protector")
    data["equipment"].insert(data["equipment"].index(first), first)
    with pytest.raises(ValidationError, match=f"edge_protector is listed twice for "
                                              f"{first['unit_ids'][0]}"):  # fmt: skip
        LoadPlan.model_validate(data)


@pytest.mark.req("AR-06")
def test_a_matted_column_lists_the_units_the_mat_may_lift_into_a_strap() -> None:
    # A mat lifts its column by up to its thickness (ADR-0082 §2): the engine also lists the
    # crossed units whose tops lie within that band below the strap, and the check accepts them.
    heavy = {**TALL, "gross_mass_kg": 400}
    lower = {**TALL, "gross_mass_kg": 400,
             "shape": {"kind": "box", "size": {"length_cm": 240, "width_cm": 80,
                                               "height_cm": 198}}}  # fmt: skip
    mats = {**MODE, "anti_slip_mats": True}
    plan = build([{"article": heavy, "quantity": 2}, {"article": lower, "quantity": 1}],
                 railed(TRUCK), securing=mats)  # fmt: skip
    assert any(e.kind is EquipmentKind.ANTI_SLIP_MAT for e in plan.equipment)
    assert errors(plan) == []
    check_against_the_validator(plan)
    crossed = {n: set(p.crossed) for n, p in enumerate(paths_of(plan), start=1)}
    for item in edges_of(plan):
        assert all(item.unit_ids[0] in crossed[n] for n in item.straps)


@pytest.mark.req("AR-06")
def test_the_mat_band_lists_a_crossed_unit_just_below_the_strap() -> None:
    # A strap over a 200 cm crate; its neighbour, 2 cm lower, is crossed but not touched. With a
    # 3 cm mat lifting the tall column's floor unit, the neighbour may touch: it is listed too.
    article = next(iter(build([{"article": TALL, "quantity": 1}], railed(TRUCK)).units())).article
    tall = Placed("A/1", article, Rotation.PL_PW_PH, (0.0, 0.0, 0.0), (240.0, 80.0, 200.0), None, 1)
    low = Placed("B/1", article, Rotation.PL_PW_PH, (0.0, 80.0, 0.0), (240.0, 80.0, 198.0), None, 2)
    hull = ((-5.0, 0.0), (0.0, 200.0), (160.0, 200.0), (165.0, 0.0))
    path = strapping._Path(0, 1, 120.0, 100.0, 140.0, (tall, low), (tall,), hull, frozenset(), 0.0)
    straps: list[dict[str, object]] = [{"left_anchor": 0, "right_anchor": 1}]
    bare = strapping._edge_records([tall, low], straps, [[path]])
    matted = strapping._edge_records([tall, low], straps, [[path]], 3.0)
    assert [r["unit_ids"] for r in bare] == [("A/1",)]
    assert [r["unit_ids"] for r in matted] == [("A/1",), ("B/1",)]
    # Beyond the band (10 cm below, a 3 cm mat) the neighbour stays unlisted.
    far = Placed("B/1", article, Rotation.PL_PW_PH, (0.0, 80.0, 0.0), (240.0, 80.0, 190.0), None, 2)
    away = strapping._Path(0, 1, 120.0, 100.0, 140.0, (tall, far), (tall,), hull, frozenset(), 0.0)
    assert [r["unit_ids"] for r in strapping._edge_records([tall, far], straps, [[away]], 3.0)] == [
        ("A/1",)
    ]


@pytest.mark.req("AR-06")
def test_unpacked_goods_protect_their_surface() -> None:
    # Undeclared fragility is never strapped (nothing on top, DM-03), so the engine example is an
    # unpacked unit; the validator's tests cover undeclared fragility and unknown packaging.
    crate = {**TALL, "packaging": {"type": "none"}}
    plan = build([{"article": crate, "quantity": 1}], railed(TRUCK), securing=MODE)
    assert plan.straps
    assert [e.purpose for e in edges_of(plan)] == ["packaging"]
    assert "protect the goods or their packaging from the straps" in edges_of(plan)[0].reason
    assert errors(plan) == []


@pytest.mark.req("AR-06")
def test_without_the_mode_or_straps_no_protector_is_listed() -> None:
    off = build([{"article": TALL, "quantity": 2}], railed(TRUCK))
    assert off.straps == ()
    assert edges_of(off) == ()
    assert "equipment" not in json.loads(off.to_json())


@pytest.mark.req("AR-06")
def test_protectors_are_deterministic_and_kept_by_recompute_and_a_fill() -> None:
    first = build([{"article": TALL, "quantity": 2}], railed(TRUCK), securing=MODE, seed=5)
    again = build([{"article": TALL, "quantity": 2}], railed(TRUCK), securing=MODE, seed=5)
    assert first.to_json() == again.to_json()
    moved = recompute(first, first.load_list, RULES, COMPAT, ADR)
    assert edges_of(moved) == edges_of(first)
    assert errors(moved) == []
    article = box((60, 60, 60), 40, underside_material="wood")
    item = LoadLine.model_validate({"id": "N", "quantity": 1, "article": article})
    found = suggest_positions(first, item, RULES, COMPAT, ADR, limit=5)
    assert isinstance(found, tuple)
    assert found
    after = add_item(first, item, found[0], RULES, COMPAT, ADR)
    assert [(e.unit_ids, e.straps) for e in edges_of(after)] == [
        (e.unit_ids, e.straps) for e in edges_of(first)
    ]
    assert errors(after) == []


@pytest.mark.req("AR-06")
def test_removing_a_listed_protector_fails_the_plan() -> None:
    plan = build([{"article": TALL, "quantity": 2}], railed(TRUCK), securing=MODE)
    unit_id = edges_of(plan)[0].unit_ids[0]
    number = edges_of(plan)[0].straps[0]
    found = errors(without(plan, unit_id, number))
    assert any(e.startswith(f"equipment: no edge protector listed where strap {number} ")
               for e in found)  # fmt: skip


def errors_and_warnings(plan: LoadPlan) -> list[Any]:
    """Every finding of the validator's securing check."""
    return list(check_securing(plan, RULES).violations)


DRUM = {"reference": "D", "designation": "Drum", "gross_mass_kg": 60,
        "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 90, "axis": "vertical"},
        "packaging": {"type": "drum"}, "stacking": {"max_levels": 1},
        "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


@pytest.mark.req("AR-06")
def test_random_general_instances_stay_valid_in_the_lashing_mode() -> None:
    @settings(max_examples=100, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])  # fmt: skip
    @given(instance=instances(), seed=st.integers(0, 2**31), step=st.sampled_from([10, 20, 40]))
    def check(instance: tuple[list[dict[str, Any]], dict[str, Any], int, dict[str, Any] | None],
              seed: int, step: int) -> None:  # fmt: skip
        lines, data, stops, tractor = instance
        plan = build(lines, railed(data, step), stops, seed, tractor, securing=MODE)
        assert errors(plan) == []
        if plan.straps:
            check_against_the_validator(plan)
        else:
            assert edges_of(plan) == ()

    check()


@pytest.mark.req("AR-06")
def test_removing_any_required_protector_fails_random_strapped_plans() -> None:
    seen: list[int] = []

    @settings(max_examples=80, deadline=None, derandomize=True, database=None,
              suppress_health_check=[HealthCheck.too_slow])  # fmt: skip
    @given(quantity=st.integers(1, 4), mass=st.integers(80, 300),
           fragility=st.sampled_from(["none", "low", "medium", "high", None]),
           packaging=st.sampled_from(["wooden_crate", "plastic_container", "none", "film",
                                      "double_wall_carton", "unknown"]),
           drums=st.integers(0, 3), step=st.sampled_from([10, 20]),
           seed=st.integers(0, 2**31))  # fmt: skip
    def check(quantity: int, mass: int, fragility: str | None, packaging: str, drums: int,
              step: int, seed: int) -> None:  # fmt: skip
        contents: dict[str, Any] = {"categories": ["general"]}
        if fragility is not None:
            contents["fragility"] = fragility
        crate = {**TALL, "gross_mass_kg": mass, "contents": contents,
                 "packaging": {"type": packaging}}  # fmt: skip
        lines = [{"article": crate, "quantity": quantity}]
        if drums:
            lines.append({"article": DRUM, "quantity": drums})
        plan = build(lines, railed(TRUCK, step), seed=seed, securing=MODE)
        assert errors(plan) == []
        if not plan.straps:
            return
        check_against_the_validator(plan)
        needed = required(plan)
        seen.append(len(needed))
        for unit_id, numbers in sorted(needed.items()):
            number = min(numbers)
            assert any(e.startswith("equipment: no edge protector listed where ")
                       for e in errors(without(plan, unit_id, number)))  # fmt: skip

    check()
    assert len(seen) > 10
