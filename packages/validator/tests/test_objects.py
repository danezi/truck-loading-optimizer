"""Tests for tlo_validator.objects: dismantled objects loaded in part (P2.40, LI-05)."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.compatibility import load_default_compatibility
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_validator.objects import check_objects

COMPAT = load_default_compatibility()

VAN: dict[str, Any] = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True, "tare_load_kg": 1300},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2000,
                  "tare_load_kg": 1000}],
}  # fmt: skip


def article(length: float) -> dict[str, Any]:
    return {"reference": "A", "designation": "A", "gross_mass_kg": 10,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": 20,
                                              "height_cm": 20}}}  # fmt: skip


def plan(beds: int, placed: set[str], whole: dict[str, Any] | None = None,
         part: dict[str, Any] | None = None) -> LoadPlan:  # fmt: skip
    """``beds`` beds of three parts (two frames, one slatted base), dismantled."""
    frame = part or article(20)
    lines = [{"id": "bed", "article": whole or article(200), "quantity": beds,
              "priority": "optional",
              "dismantled_parts": [{"article": frame, "quantity": 2},
                                   {"article": frame}]}]  # fmt: skip
    units = LoadList.model_validate({"name": "l", "lines": lines}).expand(frozenset({"bed"}))
    ids = [u.id for u in units if u.id in placed]
    return LoadPlan.model_validate({
        "name": "p", "vehicle": VAN, "load_list": {"name": "l", "lines": lines},
        "dismantled_lines": ["bed"],
        "placements": [{"unit_id": u, "loading_rank": i + 1, "rotation": "+L+W+H",
                        "position": {"x_cm": 20.0 * i, "y_cm": 0, "z_cm": 0}}
                       for i, u in enumerate(ids)],
        "unplaced": [{"unit_id": u.id, "reason": "no_space"} for u in units
                     if u.id not in placed],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip


@pytest.mark.req("LI-05")
def test_a_partly_loaded_object_is_a_warning_naming_the_missing_parts() -> None:
    (found,) = check_objects(plan(2, {"bed/1/1/1", "bed/1/1/2", "bed/2/1/1", "bed/2/1/2",
                                      "bed/2/2/1"}), COMPAT)  # fmt: skip
    assert (found.code, found.severity) == (ViolationCode.PARTIAL_OBJECT, Severity.WARNING)
    assert found.message.startswith("object bed/1 travels incomplete: bed/1/2/1 not loaded")
    assert found.unit_ids == ("bed/1/1/1", "bed/1/1/2", "bed/1/2/1")


@pytest.mark.req("LI-05")
def test_whole_objects_and_objects_left_out_are_fine() -> None:
    assert check_objects(plan(2, {"bed/1/1/1", "bed/1/1/2", "bed/1/2/1"}), COMPAT) == []
    assert check_objects(plan(1, set()), COMPAT) == []


PARTS = ["1/1", "1/2", "2/1"]


@pytest.mark.req("LI-05")
@given(st.lists(st.sets(st.sampled_from(PARTS)), min_size=1, max_size=3))
def test_exactly_the_partly_loaded_objects_are_reported(chosen: list[set[str]]) -> None:
    placed = {f"bed/{n}/{p}" for n, parts in enumerate(chosen, start=1) for p in parts}
    expected = [f"bed/{n}" for n, parts in enumerate(chosen, start=1)
                if 0 < len(parts) < len(PARTS)]  # fmt: skip
    found = check_objects(plan(len(chosen), placed), COMPAT)
    assert [v.message.split(" ")[1] for v in found] == expected


ALL = {"bed/1/1/1", "bed/1/1/2", "bed/1/2/1"}


def _parts_error(whole: dict[str, Any], part: dict[str, Any]) -> list[str]:
    found = check_objects(plan(1, ALL, whole, part), COMPAT)
    return [v.message for v in found if v.code is ViolationCode.DISMANTLED_PARTS
            and v.severity is Severity.ERROR]  # fmt: skip


@pytest.mark.req("LI-05", "SA-05")
def test_parts_lighter_than_the_object_are_refused() -> None:
    heavy = {**article(200), "gross_mass_kg": 40}  # three 10 kg parts: 30 kg < 40 - 1
    (message,) = _parts_error(heavy, article(20))
    assert "its parts weigh 30 kg, the object 40 kg (SA-05)" in message
    assert _parts_error({**article(200), "gross_mass_kg": 31}, article(20)) == []


@pytest.mark.req("LI-05", "DM-03", "TE-01")
@pytest.mark.parametrize(("contents", "lost"), [
    ({"temperature_min_c": 2, "temperature_max_c": 8}, "temperature range"),
    ({"categories": ["food"]}, "tags food"),
    ({"moisture_sensitive": True}, "moisture sensitivity"),
    ({"fragility": "high"}, "fragility"),
])  # fmt: skip
def test_parts_that_drop_a_rule_of_the_object_are_refused(contents: dict[str, Any],
                                                          lost: str) -> None:  # fmt: skip
    whole = {**article(200), "gross_mass_kg": 30, "contents": contents}
    part = {**article(20), "contents": {"fragility": "low"}}
    (message,) = _parts_error(whole, part)
    assert message.startswith("line bed must not travel taken apart: part A drops")
    assert lost in message
    # The same parts carrying the rule are fine.
    assert _parts_error(whole, {**article(20), "contents": contents}) == []


@pytest.mark.req("LI-05", "DM-03")
def test_this_way_up_of_the_assembled_shape_is_not_asked_of_the_parts() -> None:
    upright = {**article(200), "gross_mass_kg": 30, "orientation": {"this_side_up": True}}
    assert _parts_error(upright, article(20)) == []
    declared = {
        **upright,
        "orientation": {},
        "handling_overrides": {"this_side_up": True, "source": "oil reservoir"},
    }
    assert "handling this_side_up" in _parts_error(declared, article(20))[0]
