"""Tests for tlo_domain.plan (plan step P1.05).

Acceptance criteria: serialising the same plan twice gives byte-identical JSON; every reason and
violation type maps to at least one requirement ID.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain import plan as pl
from tlo_domain.rotation import Rotation

REQUIREMENTS = Path(__file__).resolve().parents[3] / "docs" / "requirements" / "requirements.yaml"


def box(reference: str, length: float = 60) -> dict[str, Any]:
    return {"reference": reference, "designation": reference, "gross_mass_kg": 15,
            "shape": {"kind": "box", "size": {"length_cm": length, "width_cm": 40,
                                              "height_cm": 40}}}  # fmt: skip


VAN = {
    "name": "Van",
    "kind": "van",
    "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 155, "height_cm": 180}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [
        {"label": "front", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
         "steering": True, "driven": True},
        {"label": "rear", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2300},
    ],
}  # fmt: skip

LOAD_LIST = {
    "name": "Move",
    "lines": [
        {"id": "boxes", "article": box("MB"), "quantity": 3},
        {"id": "bed", "article": box("BED", 200), "priority": "optional",
         "dismantled_parts": [{"article": box("FRAME", 190), "quantity": 2}]},
    ],
}  # fmt: skip


def plan_data(**overrides: Any) -> dict[str, Any]:
    """A plan that places two boxes on the floor, one on top, and leaves the bed out."""
    data: dict[str, Any] = {
        "name": "Plan 1",
        "vehicle": VAN,
        "load_list": LOAD_LIST,
        "placements": [
            {"unit_id": "boxes/1", "position": {"x_cm": 0, "y_cm": 0, "z_cm": 0},
             "rotation": "+L+W+H", "loading_rank": 1},
            {"unit_id": "boxes/2", "position": {"x_cm": 60, "y_cm": 0, "z_cm": 0},
             "rotation": "-W+L+H", "loading_rank": 2},
            {"unit_id": "boxes/3", "position": {"x_cm": 0, "y_cm": 0, "z_cm": 40},
             "rotation": "+L+W+H", "loading_rank": 3, "supported_by": ["boxes/1"],
             "received_load_n": 0},
        ],
        "unplaced": [{"unit_id": "bed/1", "reason": "no_space", "detail": "200 cm too long"}],
        "violations": [
            {"code": "estimated_data", "severity": "warning", "message": "mass estimated",
             "unit_ids": ["boxes/2"]},
            {"code": "axle_underload", "severity": "error", "message": "steering axle too light",
             "measured": 640.5, "limit": 700, "unit_of_measure": "kg"},
        ],
        "provenance": {"engine_version": "0.1.0", "rule_set_id": "EU", "rule_set_version": "2026.1",
                       "seed": 42},
    }  # fmt: skip
    data.update(overrides)
    return data


@pytest.mark.req("OP-05", "QL-03")
def test_serialising_the_same_plan_twice_gives_identical_bytes() -> None:
    plan = pl.LoadPlan.model_validate(plan_data())
    first, second = plan.to_json(), plan.to_json()
    assert first == second
    again = pl.LoadPlan.model_validate_json(first)
    assert again == plan
    assert again.to_json() == first
    # An independent build from the same data gives the same bytes too.
    assert pl.LoadPlan.model_validate(plan_data()).to_json() == first


@pytest.mark.req("OP-05")
@given(seed=st.integers(min_value=0, max_value=2**63 - 1))
def test_json_is_stable_for_any_seed(seed: int) -> None:
    data = plan_data(provenance={"engine_version": "1.2.3", "seed": seed})
    assert pl.LoadPlan.model_validate(data).to_json() == pl.LoadPlan.model_validate(data).to_json()


def _known_requirements() -> set[str]:
    data = yaml.safe_load(REQUIREMENTS.read_text(encoding="utf-8"))
    return {r["id"] for r in data["requirements"]}


@pytest.mark.req("CA-06", "OP-06")
def test_every_reason_and_violation_maps_to_existing_requirements() -> None:
    known = _known_requirements()
    assert set(pl.REASON_REQUIREMENTS) == set(pl.UnplacedReason)
    assert set(pl.VIOLATION_REQUIREMENTS) == set(pl.ViolationCode)
    for ids in [*pl.REASON_REQUIREMENTS.values(), *pl.VIOLATION_REQUIREMENTS.values()]:
        assert ids
        assert set(ids) <= known


@pytest.mark.req("CA-06", "OP-06")
def test_unplaced_units_and_violations_carry_their_requirements() -> None:
    plan = pl.LoadPlan.model_validate(plan_data())
    assert plan.unplaced[0].requirement_ids == ("CA-01", "CA-06")
    assert plan.violations[1].requirement_ids == ("RE-01", "FL-03")
    assert plan.has_errors


@pytest.mark.req("OP-05")
def test_loading_sequence_and_placed_boxes() -> None:
    data = plan_data()
    data["placements"] = list(reversed(data["placements"]))
    plan = pl.LoadPlan.model_validate(data)
    assert [p.unit_id for p in plan.loading_sequence()] == ["boxes/1", "boxes/2", "boxes/3"]
    second = next(p for p in plan.placements if p.unit_id == "boxes/2")
    box2 = plan.placed_box(second)
    assert second.rotation is Rotation.MW_PL_PH
    assert box2.size.as_tuple() == (40, 60, 40)  # turned on the floor
    assert box2.max_corner_cm == (100, 60, 40)


@pytest.mark.req("CA-06")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"unplaced": []}, "neither placed nor unplaced: bed/1"),
        ({"unplaced": [{"unit_id": "bed/1", "reason": "no_space"},
                       {"unit_id": "boxes/1", "reason": "payload"}]}, "only once"),
        ({"unplaced": [{"unit_id": "bed/1", "reason": "no_space"},
                       {"unit_id": "sofa/1", "reason": "payload"}]}, "not in the load list"),
        ({"dismantled_lines": ["bed"]}, "neither placed nor unplaced"),
        ({"violations": [{"code": "crush", "severity": "error", "message": "x",
                          "unit_ids": ["sofa/1"]}]}, "unknown unit"),
        ({"tractor": {"name": "T", "tare_kg": 7500, "gross_vehicle_weight_kg": 18000,
                      "gross_combination_weight_kg": 40000, "fifth_wheel_x_cm": 300,
                      "fifth_wheel_max_load_kg": 20000,
                      "supports": [{"label": "f", "kind": "axle_group", "x_cm": 0,
                                    "max_load_kg": 7500, "steering": True},
                                   {"label": "r", "kind": "axle_group", "x_cm": 370,
                                    "max_load_kg": 11500, "driven": True}]}},
         "only with a semi-trailer"),
        ({"dismantled_lines": ["boxes", "boxes"]}, "must not repeat"),
        ({"dismantled_lines": ["boxes"]}, "no dismantled form"),
    ],
)  # fmt: skip
def test_bookkeeping_errors_are_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(plan_data(**change))


@pytest.mark.req("CA-06")
def test_dismantled_plan() -> None:
    data = plan_data(dismantled_lines=["bed"],
                     unplaced=[{"unit_id": "bed/1/1/1", "reason": "no_space"},
                               {"unit_id": "bed/1/1/2", "reason": "lower_priority"}])  # fmt: skip
    plan = pl.LoadPlan.model_validate(data)
    assert [u.reason for u in plan.unplaced] == [pl.UnplacedReason.NO_SPACE,
                                                 pl.UnplacedReason.LOWER_PRIORITY]  # fmt: skip


@pytest.mark.req("OP-05")
@pytest.mark.parametrize(
    ("ranks", "message"),
    [((1, 2, 2), "without gaps or repeats"), ((1, 2, 4), "without gaps"), ((0, 1, 2), "greater")],
)
def test_loading_ranks_run_from_one_without_gaps(ranks: tuple[int, ...], message: str) -> None:
    data = plan_data()
    for p, rank in zip(data["placements"], ranks, strict=True):
        p["loading_rank"] = rank
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(data)


@pytest.mark.req("ST-03")
@pytest.mark.parametrize(
    ("supported_by", "message"),
    [(["boxes/3"], "rest on itself"), (["boxes/2", "boxes/2"], "must not repeat"),
     (["bed/1"], "not placed")],
)  # fmt: skip
def test_supports_must_name_placed_units(supported_by: list[str], message: str) -> None:
    data = plan_data()
    data["placements"][2]["supported_by"] = supported_by
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(data)


@pytest.mark.req("ST-03")
def test_a_unit_loaded_before_its_support_reaches_the_validator() -> None:
    # The validator must be able to receive and report this (P1.10), so the model accepts it.
    data = plan_data()
    data["placements"][2]["supported_by"] = ["boxes/2"]
    data["placements"][1]["loading_rank"], data["placements"][2]["loading_rank"] = 3, 2
    assert pl.LoadPlan.model_validate(data).placements[2].supported_by == ("boxes/2",)


@pytest.mark.parametrize(
    ("violation", "message"),
    [
        ({"measured": 1.0}, "unit_of_measure"),
        ({"unit_ids": ["boxes/1", "boxes/1"]}, "must not repeat"),
        ({"code": "made_up"}, "code"),
        ({"severity": "info"}, "severity"),
        ({"message": ""}, "at least 1 character"),
    ],
)
def test_inconsistent_violations_are_rejected(violation: dict[str, Any], message: str) -> None:
    base = {"code": "crush", "severity": "error", "message": "carton crushed"}
    with pytest.raises(ValidationError, match=message):
        pl.Violation.model_validate({**base, **violation})


@pytest.mark.req("OP-05", "QL-03")
@pytest.mark.parametrize(
    ("provenance", "message"),
    [
        ({"engine_version": "1.0", "seed": 1}, "pattern"),
        ({"engine_version": "1.0.0", "seed": -1}, "greater than or equal to 0"),
        ({"engine_version": "1.0.0", "seed": 1, "rule_set_id": "EU"}, "go together"),
        (
            {"engine_version": "1.0.0", "seed": 1, "compatibility_id": "TLO-COMPATIBILITY"},
            "compatibility_id and compatibility_version go together",
        ),
        ({"engine_version": "1.0.0"}, "seed"),
        (
            {
                "engine_version": "1.0.0",
                "seed": 1,
                "parameters": [{"name": "b", "value": "1"}, {"name": "a", "value": "2"}],
            },
            "sorted",
        ),
        (
            {
                "engine_version": "1.0.0",
                "seed": 1,
                "parameters": [{"name": "a", "value": "1"}, {"name": "a", "value": "2"}],
            },
            "repeats",
        ),
    ],
)
def test_provenance_is_complete(provenance: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        pl.Provenance.model_validate(provenance)


def test_unknown_rotation_is_rejected() -> None:
    data = plan_data()
    data["placements"][0]["rotation"] = "-L+W+H"  # a mirror image does not exist as a value
    with pytest.raises(ValidationError, match="rotation"):
        pl.LoadPlan.model_validate(data)


@pytest.mark.req("QL-03")
def test_objective_and_parameters_are_recorded() -> None:
    parameters = [{"name": "min_support", "value": "0.75"}, {"name": "time_s", "value": "10"}]
    provenance = {"engine_version": "0.1.0", "seed": 7, "objective": "volume",
                  "parameters": parameters}  # fmt: skip
    data = plan_data(provenance=provenance)
    plan = pl.LoadPlan.model_validate(data)
    assert plan.provenance.objective == "volume"
    assert [p.name for p in plan.provenance.parameters] == ["min_support", "time_s"]


@pytest.mark.req("QL-02")
@pytest.mark.parametrize("code", sorted(pl.HARD_CONSTRAINT_CODES))
def test_hard_constraint_violations_are_always_errors(code: pl.ViolationCode) -> None:
    assert pl.Violation(code=code, severity=pl.Severity.ERROR, message="x")
    with pytest.raises(ValidationError, match="always an error"):
        pl.Violation(code=code, severity=pl.Severity.WARNING, message="x")


@pytest.mark.req("SA-06", "CA-06")
def test_an_unplaced_mandatory_unit_needs_an_error() -> None:
    data = plan_data()
    bed = {**LOAD_LIST["lines"][1], "priority": "mandatory"}
    data["load_list"] = {**LOAD_LIST, "lines": [LOAD_LIST["lines"][0], bed]}
    with pytest.raises(ValidationError, match="mandatory unit bed/1"):
        pl.LoadPlan.model_validate(data)
    data["violations"] = [*data["violations"], {"code": "mandatory_not_loaded", "severity":
                          "error", "message": "bed not loaded", "unit_ids": ["bed/1"]}]  # fmt: skip
    assert pl.LoadPlan.model_validate(data).has_errors


def test_a_plan_without_errors() -> None:
    data = plan_data(violations=[{"code": "estimated_data", "severity": "warning",
                                  "message": "mass estimated"}])  # fmt: skip
    assert not pl.LoadPlan.model_validate(data).has_errors


@pytest.mark.req("LI-05")
def test_placed_box_of_a_dismantled_unit_and_of_an_unknown_unit() -> None:
    data = plan_data(dismantled_lines=["bed"], unplaced=[])
    data["placements"].append({"unit_id": "bed/1/1/1", "position": {"x_cm": 100, "y_cm": 0,
                               "z_cm": 0}, "rotation": "+L+W+H", "loading_rank": 4})  # fmt: skip
    data["unplaced"] = [{"unit_id": "bed/1/1/2", "reason": "no_space"}]
    plan = pl.LoadPlan.model_validate(data)
    frame = next(p for p in plan.placements if p.unit_id == "bed/1/1/1")
    assert plan.placed_box(frame).size.length_cm == 190
    stranger = frame.model_copy(update={"unit_id": "sofa/1"})
    with pytest.raises(KeyError, match="not a unit of this plan"):
        plan.placed_box(stranger)


@pytest.mark.req("OP-05")
def test_json_is_identical_across_processes() -> None:
    import os
    import subprocess
    import sys

    here = str(Path(__file__).parent)
    script = (
        f"import sys; sys.path.insert(0, {here!r}); from test_plan import plan_data; "
        "from tlo_domain.plan import LoadPlan; "
        "print(LoadPlan.model_validate(plan_data()).to_json())"
    )
    outputs = set()
    for seed in ("1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                              env=env, check=True)  # fmt: skip
        outputs.add(done.stdout)
    assert len(outputs) == 1


@pytest.mark.req("DM-01", "CA-06")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"excluded_lines": [{"line_id": "boxes", "designation": "x", "quantity": 1,
                              "priority": "optional"}]}, "both excluded and in the load list"),
        ({"excluded_lines": [{"line_id": "sofa", "designation": "x", "quantity": 1,
                              "priority": "optional"}] * 2}, "must not repeat"),
        ({"violations": [{"code": "crush", "severity": "error", "message": "x",
                          "line_ids": ["sofa"]}]}, "unknown line sofa"),
    ],
)  # fmt: skip
def test_excluded_lines_are_consistent(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        pl.LoadPlan.model_validate(plan_data(**change))


@pytest.mark.req("AR-07")
def test_every_plan_carries_the_decision_support_notice_unchanged() -> None:
    plan = pl.LoadPlan.model_validate(plan_data())
    assert plan.notice == pl.DECISION_SUPPORT_NOTICE
    assert pl.DECISION_SUPPORT_NOTICE in plan.to_json()
    with pytest.raises(ValidationError, match="decision-support notice"):
        pl.LoadPlan.model_validate(plan_data(notice="Certified safe."))
