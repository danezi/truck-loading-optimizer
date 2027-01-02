"""Tests of the validator's reading of edge protectors (plan step P2.93, ADR-0083 rules 2, 3, 5).

The validator derives on its own which units need an edge protector under which strap (every
unit a strap touches, except a cylinder), fails a plan that leaves one out or lists one under a
strap that does not cross its unit, and states the protectors as a condition of the plan.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_securing import RULES, box
from test_straps import CRATE, Y, findings, protected, strapped, unit
from tlo_domain.article import Article
from tlo_domain.plan import EdgePurpose, LoadPlan, ViolationCode
from tlo_validator.edges import check_edge_protectors, edge_purpose, required_edge_protectors
from tlo_validator.strapping import strap_paths, strap_values

DRUM = {"reference": "D", "designation": "Drum", "gross_mass_kg": 50,
        "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 90, "axis": "vertical"},
        "packaging": {"type": "drum"},
        "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip


def required(plan: LoadPlan) -> dict[str, set[int]]:
    """The validator's required protectors of the plan."""
    values = strap_values(plan, RULES)
    assert not isinstance(values, str)
    return required_edge_protectors(plan, strap_paths(plan, values))


def edited(plan: LoadPlan, edges: list[dict[str, Any]]) -> LoadPlan:
    """The plan with these edge protector records instead of its own."""
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps", None)
    data["equipment"] = [{"kind": "edge_protector", "reason": "edge protector",
                          "purpose": "strap", **e} for e in edges]  # fmt: skip
    return LoadPlan.model_validate(data)


def messages(plan: LoadPlan) -> list[str]:
    return [v.message for v in findings(plan, ViolationCode.EQUIPMENT)]


@pytest.mark.req("AR-06")
def test_a_strapped_crate_needs_a_protector_under_every_strap() -> None:
    plan = strapped([unit(CRATE, 250, Y)])
    assert required(plan) == {"L0/1": {1, 2, 3}}
    (error,) = messages(plan)
    assert error.startswith("no edge protector listed where straps 1, 2, 3 bear on L0/1")
    assert "its sharp edge may cut the strap, and the strap's credit is lost (AR-06)" in error
    done = protected(plan)
    assert messages(done) == []
    (warning,) = findings(done, ViolationCode.EDGE_PROTECTOR_REQUIRED)
    assert warning.unit_ids == ()
    assert warning.message.startswith("Valid only with edge protectors (edge angles)")
    assert "plus 5 cm on each side (the placement tolerance)" in warning.message


@pytest.mark.req("AR-06")
def test_a_protector_missing_under_one_strap_is_an_error_naming_it() -> None:
    plan = edited(strapped([unit(CRATE, 250, Y)]), [{"unit_ids": ["L0/1"], "straps": [1, 2]}])
    (error,) = messages(plan)
    assert error.startswith("no edge protector listed where strap 3 bears on L0/1")


@pytest.mark.req("AR-06")
@pytest.mark.parametrize(("extra", "purpose"), [
    ({"packaging": {"type": "wooden_crate"}}, EdgePurpose.STRAP),
    ({"packaging": {"type": "plastic_container"}}, EdgePurpose.STRAP),
    ({}, EdgePurpose.PACKAGING),  # unknown packaging
    ({"packaging": {"type": "none"}}, EdgePurpose.PACKAGING),
    ({"packaging": {"type": "film"}}, EdgePurpose.PACKAGING),
    ({"packaging": {"type": "other"}}, EdgePurpose.PACKAGING),
    ({"packaging": {"type": "double_wall_carton"}}, EdgePurpose.PACKAGING),
    ({"packaging": {"type": "drum"}}, EdgePurpose.STRAP),  # box-shaped: a protector still
    ({"packaging": {"type": "wooden_crate"}, "contents": {"fragility": "medium"}},
     EdgePurpose.PACKAGING),
    ({"packaging": {"type": "wooden_crate"}, "contents": {"fragility": "high"}},
     EdgePurpose.PACKAGING),
    ({"packaging": {"type": "wooden_crate"}, "contents": {}}, EdgePurpose.PACKAGING),
])  # fmt: skip
def test_the_purpose_follows_the_packaging_then_the_fragility(
        extra: dict[str, Any], purpose: EdgePurpose) -> None:  # fmt: skip
    article = Article.model_validate({**box((80, 60, 50), 80), **extra})
    assert edge_purpose(article) is purpose
    assert edge_purpose(Article.model_validate(DRUM)) is None


@pytest.mark.req("AR-06")
def test_unknown_packaging_is_told_to_protect_the_packaging() -> None:
    plan = strapped([unit(box((200, 60, 200), 300, underside_material="wood"), 250, Y)])
    (error,) = messages(plan)
    assert "the strap may cut into its packaging and lose its pretension" in error


@pytest.mark.req("AR-06")
def test_a_drum_a_strap_bears_on_gets_no_protector() -> None:
    plan = strapped([unit(CRATE, 250, Y), unit(DRUM, 300, 0)])
    assert "L1/1" in {t for p in strap_paths(plan, _values(plan)) for t in p.touched}
    assert "L1/1" not in required(plan)
    assert not any("L1/1" in m for m in messages(protected(plan)))


@pytest.mark.req("AR-06")
def test_a_wider_lower_unit_beside_a_narrower_top_needs_one_too() -> None:
    lower = box((200, 220, 100), 300, underside_material="wood",
                packaging={"type": "wooden_crate"})  # fmt: skip
    upper = box((200, 60, 30), 50, underside_material="wood", packaging={"type": "wooden_crate"})
    plan = strapped([unit(lower, 250, 10), unit(upper, 250, 90, 100)])
    assert required(plan) == {"L0/1": {1, 2, 3}, "L1/1": {1, 2, 3}}


@pytest.mark.req("AR-06")
def test_a_protector_on_a_crossed_untouched_unit_is_accepted() -> None:
    low = box((200, 40, 20), 10, packaging={"type": "wooden_crate"})
    plan = strapped([unit(CRATE, 250, Y), unit(low, 250, 40)])
    paths = strap_paths(plan, _values(plan))
    assert all("L1/1" in p.crossed and "L1/1" not in p.touched for p in paths)
    extra = edited(plan, [{"unit_ids": ["L0/1"], "straps": [1, 2, 3]},
                          {"unit_ids": ["L1/1"], "straps": [1, 2, 3]}])  # fmt: skip
    assert messages(extra) == []


@pytest.mark.req("AR-06")
def test_a_protector_under_a_strap_that_does_not_cross_the_unit_is_an_error() -> None:
    far = box((60, 60, 60), 20, packaging={"type": "wooden_crate"})
    plan = edited(strapped([unit(CRATE, 250, Y), unit(far, 0, 0)]),
                  [{"unit_ids": ["L0/1"], "straps": [1, 2, 3]},
                   {"unit_ids": ["L1/1"], "straps": [2]}])  # fmt: skip
    (error,) = messages(plan)
    assert error.startswith("an edge protector is listed on L1/1 under strap 2, which does not "
                            "cross it")  # fmt: skip


@pytest.mark.req("AR-06")
def test_nothing_without_straps_or_without_the_strap_values() -> None:
    assert check_edge_protectors(strapped([unit(CRATE, 250, Y)], xs=()), RULES) == []
    lashing = RULES.lashing.model_copy(update={"strap_edge_margin_cm": None})
    rules = RULES.model_copy(update={"lashing": lashing})
    assert check_edge_protectors(strapped([unit(CRATE, 250, Y)]), rules) == []


def _values(plan: LoadPlan) -> Any:
    values = strap_values(plan, RULES)
    assert not isinstance(values, str)
    return values
