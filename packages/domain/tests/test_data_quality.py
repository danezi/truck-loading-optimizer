"""Tests for tlo_domain.data_quality (plan step P1.07, ADR-0011).

Acceptance criteria: a unit without dimensions is reported and never placed; an estimated
weight is flagged as estimated in the plan; missing fragility information leads to limited
stacking, never unlimited.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain import data_quality as dq
from tlo_domain.article import Article, BoxShape, ContentCategory, DataSource, Fragility, Stacking
from tlo_domain.geometry import Dimensions
from tlo_domain.load_list import DismantledPart, LoadLine, LoadList
from tlo_domain.plan import LoadPlan, Severity, UnplacedReason, ViolationCode
from tlo_domain.rules import load_default_rule_sets

RULES = load_default_rule_sets()["TLO-DEFAULTS"]

VAN = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 155, "height_cm": 180}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2300}],
}  # fmt: skip


def draft(**fields: Any) -> dq.DraftLine:
    data: dict[str, Any] = {"id": "L1", "designation": "Moving box", "length_cm": 60,
                            "width_cm": 40, "height_cm": 40, "gross_mass_kg": 15}  # fmt: skip
    data.update(fields)
    return dq.DraftLine.model_validate(data)


def article(**fields: Any) -> Article:
    data: dict[str, Any] = {"reference": "A", "designation": "Box", "gross_mass_kg": 15,
                            "shape": {"kind": "box", "size": {"length_cm": 60, "width_cm": 40,
                                                              "height_cm": 40}}}  # fmt: skip
    data.update(fields)
    return Article.model_validate(data)


def plan_for(completion: dq.DraftCompletion, **extra: Any) -> LoadPlan:
    """A plan that loads nothing, with the violations the completion requires."""
    load_list = LoadList(name="x", lines=completion.lines)
    units = load_list.expand()
    mandatory_units = [u.id for u in units if u.priority == "mandatory"]
    violations = [
        *dq.estimated_data_violations(units),
        *dq.excluded_line_violations(completion.excluded),
    ]
    if mandatory_units:
        violations.append({"code": "mandatory_not_loaded", "severity": "error", "message": "x",
                           "unit_ids": mandatory_units})  # fmt: skip
    data = {
        "name": "p",
        "vehicle": VAN,
        "load_list": load_list,
        "excluded_lines": completion.excluded,
        "unplaced": [{"unit_id": u.id, "reason": "no_space"} for u in units],
        "violations": violations,
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    }
    data.update(extra)
    return LoadPlan.model_validate(data)


# --- DM-01: missing dimensions -------------------------------------------------------------


@pytest.mark.req("DM-01", "SA-05", "CA-06")
@pytest.mark.parametrize("missing", ["length_cm", "width_cm", "height_cm"])
def test_a_unit_without_dimensions_is_reported_and_never_placed(missing: str) -> None:
    drafts = (draft(id="ok"), draft(id="broken", **{missing: None}), draft(id="ok2"))
    result = dq.complete_drafts(drafts, RULES)
    assert [line.id for line in result.lines] == ["ok", "ok2"]
    assert [(f.code, f.severity, f.line_id) for f in result.findings] == [
        (dq.FindingCode.MISSING_DIMENSIONS, dq.FindingSeverity.BLOCKING, "broken")
    ]
    assert [(e.line_id, e.reason) for e in result.excluded] == [
        ("broken", UnplacedReason.MISSING_DATA)
    ]
    plan = plan_for(result)
    assert all(u.line_id != "broken" for u in plan.units())
    assert plan.excluded_lines[0].requirement_ids == ("DM-01", "SA-05")
    assert plan.has_errors  # the mandatory excluded line is an error


@pytest.mark.req("DM-01", "SA-06")
def test_an_excluded_mandatory_line_cannot_be_hidden() -> None:
    result = dq.complete_drafts((draft(id="ok"), draft(id="broken", width_cm=None)), RULES)
    with pytest.raises(ValidationError, match="mandatory line broken is excluded"):
        plan_for(result, violations=[{"code": "mandatory_not_loaded", "severity": "error",
                                      "message": "x", "unit_ids": ["ok/1"]}])  # fmt: skip
    optional = dq.complete_drafts((draft(id="ok"), draft(id="broken", width_cm=None,
                                                         priority="optional")), RULES)  # fmt: skip
    assert dq.excluded_line_violations(optional.excluded) == ()
    assert plan_for(optional).excluded_lines[0].priority == "optional"


@pytest.mark.req("DM-01")
@given(flags=st.lists(st.booleans(), min_size=1, max_size=8))
def test_only_complete_lines_reach_the_list(flags: list[bool]) -> None:
    drafts = tuple(draft(id=f"L{i}", height_cm=40 if ok else None) for i, ok in enumerate(flags))
    result = dq.complete_drafts(drafts, RULES)
    assert [line.id for line in result.lines] == [f"L{i}" for i, ok in enumerate(flags) if ok]
    assert [e.line_id for e in result.excluded] == [f"L{i}" for i, ok in enumerate(flags)
                                                    if not ok]  # fmt: skip


# --- DM-02: estimated weight ---------------------------------------------------------------


@pytest.mark.req("DM-02")
def test_a_missing_weight_is_estimated_as_a_band() -> None:
    result = dq.complete_drafts((draft(gross_mass_kg=None, categories=["textile"]),), RULES)
    estimated = result.lines[0].article
    assert estimated.mass_source is DataSource.ESTIMATED
    # 60 x 40 x 40 cm = 0.096 m³; textile 50 to 400 kg/m³
    assert estimated.mass_band_kg == pytest.approx((4.8, 38.4))
    assert estimated.gross_mass_kg == pytest.approx(38.4)  # the high value
    assert [f.code for f in result.findings] == [dq.FindingCode.ESTIMATED_MASS]


@pytest.mark.req("DM-02")
def test_several_categories_span_all_bands_and_no_category_is_general() -> None:
    both = dq.complete_drafts((draft(gross_mass_kg=None, categories=["textile", "glass"]),), RULES)
    assert both.lines[0].article.mass_band_kg == pytest.approx((0.096 * 50, 0.096 * 2500))
    none = dq.complete_drafts((draft(gross_mass_kg=None),), RULES)
    assert none.lines[0].article.mass_band_kg == pytest.approx((0.096 * 100, 0.096 * 600))


@pytest.mark.req("DM-02")
def test_every_category_has_a_density_band() -> None:
    for category in ContentCategory:
        assert RULES.densities.band(category.value) is not None, category


@pytest.mark.req("DM-02")
def test_a_weight_that_cannot_be_estimated_blocks_the_line() -> None:
    no_bands = RULES.model_copy(update={"densities": type(RULES.densities)()})
    result = dq.complete_drafts((draft(gross_mass_kg=None),), no_bands)
    assert result.lines == ()
    assert result.findings[0].code is dq.FindingCode.MASS_NOT_ESTIMABLE
    huge = draft(gross_mass_kg=None, categories=["heavy_metal"], length_cm=10_000,
                 width_cm=10_000, height_cm=1000)  # fmt: skip
    assert dq.complete_drafts((huge,), RULES).findings[0].severity is dq.FindingSeverity.BLOCKING


@pytest.mark.req("DM-02", "CA-06")
def test_an_estimated_weight_is_flagged_as_estimated_in_the_plan() -> None:
    result = dq.complete_drafts((draft(id="est", gross_mass_kg=None, quantity=2),
                                 draft(id="ok")), RULES)  # fmt: skip
    plan = plan_for(result)
    warning = next(v for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA)
    assert (warning.severity, warning.unit_ids) == (Severity.WARNING, ("est/1", "est/2"))
    assert "weight estimated" in warning.message
    assert warning.requirement_ids == ("DM-02",)
    # The plan model refuses to hide it.
    without = [v for v in plan.violations if v.code is not ViolationCode.ESTIMATED_DATA]
    with pytest.raises(ValidationError, match="estimated data without an estimated_data"):
        plan_for(result, violations=[v.model_dump() for v in without])


@pytest.mark.req("DM-02")
@given(estimated=st.lists(st.booleans(), min_size=1, max_size=6))
def test_every_estimated_unit_is_flagged(estimated: list[bool]) -> None:
    drafts = tuple(draft(id=f"L{i}", gross_mass_kg=None if e else 15, quantity=2)
                   for i, e in enumerate(estimated))  # fmt: skip
    plan = plan_for(dq.complete_drafts(drafts, RULES))
    flagged = {u for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA
               for u in v.unit_ids}  # fmt: skip
    assert flagged == {f"L{i}/{n}" for i, e in enumerate(estimated) if e for n in (1, 2)}


@pytest.mark.req("DM-02", "LI-05")
def test_dismantled_parts_are_flagged_per_article() -> None:
    bed = article(contents={"fragility": "low"})
    frame = article(reference="F", designation="Frame", gross_mass_kg=10,
                    mass_source="estimated", mass_low_kg=5)  # fmt: skip
    slats = article(reference="S", designation="Slats", gross_mass_kg=5,
                    dimensions_source="estimated")  # fmt: skip
    line = LoadLine(
        id="bed",
        article=bed,
        dismantled_parts=(DismantledPart(article=frame), DismantledPart(article=slats)),
    )
    units = LoadList(name="x", lines=(line,)).expand(frozenset({"bed"}))
    messages = [v.message for v in dq.estimated_data_violations(units)]
    assert messages == ["Frame: weight estimated", "Slats: dimensions estimated"]


@pytest.mark.req("DM-02")
def test_draft_sources_pass_through() -> None:
    result = dq.complete_drafts((draft(dimensions_source="estimated", mass_source="measured"),),
                                RULES)  # fmt: skip
    item = result.lines[0].article
    assert (item.dimensions_source, item.mass_source) == (DataSource.ESTIMATED,
                                                          DataSource.MEASURED)  # fmt: skip


# --- SA-05: suspicious data ----------------------------------------------------------------


@pytest.mark.req("SA-05")
@pytest.mark.parametrize(
    ("size", "mass", "suspicious"),
    [
        ((200, 100, 100), 0.5, True),  # a carton of 2 m³ weighing 0.5 kg (specification example)
        ((60, 40, 40), 15, False),
        ((10, 10, 10), 13, True),  # 13 000 kg/m³: heavier than lead
        ((10, 10, 10), 12, False),  # 12 000 kg/m³ is the upper limit
        ((100, 100, 100), 10, False),  # 10 kg/m³ is the lower limit
    ],
)
def test_suspicious_densities_are_reported(
    size: tuple[float, float, float], mass: float, suspicious: bool
) -> None:
    sizes = dict(zip(("length_cm", "width_cm", "height_cm"), size, strict=True))
    item = article(gross_mass_kg=mass, shape={"kind": "box", "size": sizes},
                   contents={"fragility": "low"})  # fmt: skip
    findings = dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="a", article=item),)))
    assert (dq.FindingCode.SUSPICIOUS_DENSITY in [f.code for f in findings]) == suspicious


@pytest.mark.req("SA-05", "LI-05")
@pytest.mark.parametrize(("part_kg", "warned"), [(39.5, False), (39, True), (40, False)])
def test_dismantled_parts_must_weigh_about_as_much_as_the_object(
    part_kg: float, warned: bool
) -> None:
    # Object 80 kg: tolerance max(1 kg, 2 % = 1.6 kg) = 1.6 kg.
    bed = article(gross_mass_kg=80, contents={"fragility": "low"})
    part = article(reference="P", gross_mass_kg=part_kg, contents={"fragility": "low"})
    line = LoadLine(
        id="bed", article=bed, dismantled_parts=(DismantledPart(article=part, quantity=2),)
    )
    codes = [f.code for f in dq.check_load_list(LoadList(name="x", lines=(line,)))]
    assert (dq.FindingCode.DISMANTLED_PARTS_TOO_LIGHT in codes) == warned


@pytest.mark.req("SA-05", "DM-03")
def test_dismantled_parts_are_checked_too() -> None:
    bed = article(gross_mass_kg=20, contents={"fragility": "low"})
    part = article(reference="P", designation="Frame", gross_mass_kg=20)  # fragility unknown
    line = LoadLine(id="bed", article=bed, dismantled_parts=(DismantledPart(article=part),))
    findings = dq.check_load_list(LoadList(name="x", lines=(line,)))
    assert [f.code for f in findings] == [dq.FindingCode.UNKNOWN_FRAGILITY]
    assert "part Frame" in findings[0].message


@pytest.mark.req("DM-02", "DM-03")
def test_check_reports_estimated_data_and_unknown_fragility() -> None:
    item = article(mass_source="estimated", dimensions_source="estimated")
    findings = dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="a", article=item),)))
    assert [f.code for f in findings] == [dq.FindingCode.ESTIMATED_MASS,
                                          dq.FindingCode.ESTIMATED_DIMENSIONS,
                                          dq.FindingCode.UNKNOWN_FRAGILITY]  # fmt: skip
    assert all(f.severity is dq.FindingSeverity.WARNING for f in findings)
    assert findings[2].requirement_ids == ("DM-03",)
    quiet = article(stacking={"nothing_on_top": True})
    assert dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="a", article=quiet),))) == ()


def test_every_finding_traces_to_requirements() -> None:
    assert set(dq.FINDING_REQUIREMENTS) == set(dq.FindingCode)


# --- DM-03: conservative stacking ----------------------------------------------------------


@pytest.mark.req("DM-03", "MA-05")
@given(
    levels=st.one_of(st.none(), st.integers(min_value=1, max_value=100)),
    load=st.one_of(st.none(), st.floats(min_value=0, max_value=10_000)),
    mass=st.floats(min_value=0.1, max_value=2000),
    low_share=st.one_of(st.none(), st.floats(min_value=0.1, max_value=1)),
)
def test_unknown_fragility_never_allows_unlimited_stacking(
    levels: int | None, load: float | None, mass: float, low_share: float | None
) -> None:
    assume(not (levels == 1 and load))  # a contradictory declaration is rejected anyway
    stacking = Stacking(max_levels=levels, max_load_on_top_kg=load)
    extra = {} if low_share is None else {"mass_source": "estimated",
                                          "mass_low_kg": mass * low_share}  # fmt: skip
    item = article(gross_mass_kg=mass, stacking=stacking.model_dump(), **extra)
    result = dq.conservative_stacking(item)
    assert result.defaulted or result.nothing_on_top  # a declared zero load is kept as is
    assert result.max_levels is not None
    assert result.max_levels <= 2
    assert result.max_load_on_top_kg is not None
    assert result.max_load_on_top_kg <= item.mass_band_kg[0]  # never more than the low mass
    if load is not None:
        assert result.max_load_on_top_kg <= load  # a stricter declaration is kept


@pytest.mark.req("DM-03")
@given(levels=st.one_of(st.none(), st.integers(min_value=1, max_value=100)),
       load=st.one_of(st.none(), st.floats(min_value=0, max_value=10_000)))  # fmt: skip
def test_high_fragility_always_takes_nothing_on_top(levels: int | None, load: float | None) -> None:
    assume(not (levels == 1 and load))
    item = article(contents={"fragility": "high"},
                   stacking={"max_levels": levels, "max_load_on_top_kg": load})  # fmt: skip
    result = dq.conservative_stacking(item)
    assert (result.nothing_on_top, result.max_levels, result.max_load_on_top_kg) == (True, 1, 0)


@pytest.mark.req("DM-03")
@pytest.mark.parametrize("fragility", [Fragility.NONE, Fragility.LOW, Fragility.MEDIUM])
def test_known_fragility_keeps_the_declaration(fragility: Fragility) -> None:
    item = article(contents={"fragility": fragility}, stacking={"max_levels": 5})
    result = dq.conservative_stacking(item)
    assert (result.max_levels, result.max_load_on_top_kg, result.defaulted) == (5, None, False)


@pytest.mark.req("DM-03", "MA-05")
def test_declarations_of_nothing_on_top_and_one_level() -> None:
    declared = dq.conservative_stacking(article(stacking={"nothing_on_top": True}))
    assert (declared.nothing_on_top, declared.defaulted) == (True, False)
    one = dq.conservative_stacking(article(stacking={"max_levels": 1}))
    assert (one.max_levels, one.max_load_on_top_kg, one.nothing_on_top) == (1, 0, True)


def test_draft_lines_carry_their_line_data() -> None:
    result = dq.complete_drafts((draft(reference=None, stop_id="S1", group="kitchen",
                                       remarks="fragile", priority="optional", quantity=3),),
                                RULES)  # fmt: skip
    line = result.lines[0]
    assert line.article.reference == "L1"
    assert (line.stop_id, line.group, line.remarks, line.priority, line.quantity) == (
        "S1",
        "kitchen",
        "fragile",
        "optional",
        3,
    )
    assert line.article.shape == BoxShape(size=Dimensions(length_cm=60, width_cm=40, height_cm=40))


def test_mass_band_is_only_for_estimates() -> None:
    with pytest.raises(ValidationError, match="only given for an estimated mass"):
        article(mass_low_kg=10)
    with pytest.raises(ValidationError, match="above gross_mass_kg"):
        article(mass_source="estimated", mass_low_kg=20)
    assert article().mass_band_kg == (15, 15)


@pytest.mark.req("MA-05")
def test_shape_defaults_for_stacking() -> None:
    cage = article(shape={"kind": "roll_cage", "size": {"length_cm": 80, "width_cm": 70,
                                                        "height_cm": 160}},
                   stacking={"nothing_on_top": False, "may_rest_on_others": True},
                   contents={"fragility": "low"})  # fmt: skip
    limits = dq.conservative_stacking(cage)
    assert (limits.nothing_on_top, limits.may_rest_on_others) == (True, False)
    assert limits.defaulted
    declared = cage.model_copy(update={"stacking": Stacking(nothing_on_top=True,
                                                            may_rest_on_others=False)})  # fmt: skip
    assert not dq.conservative_stacking(declared).defaulted
    machine = article(shape={"kind": "machine", "size": {"length_cm": 80, "width_cm": 70,
                                                         "height_cm": 100}},
                      contents={"fragility": "low"})  # fmt: skip
    assert dq.conservative_stacking(machine).nothing_on_top
    ibc = article(shape={"kind": "ibc", "size": {"length_cm": 120, "width_cm": 100,
                                                 "height_cm": 116}},
                  contents={"fragility": "low"})  # fmt: skip
    assert dq.conservative_stacking(ibc).may_rest_on_others is False


@pytest.mark.req("MA-05", "DM-03")
@pytest.mark.parametrize(("packaging", "limited"), [("wooden_crate", True), ("single_wall_carton",
                                                    False), ("unknown", False)])  # fmt: skip
def test_known_fragility_without_limits_is_limited_unless_a_strength_model_applies(
    packaging: str, limited: bool
) -> None:
    item = article(contents={"fragility": "low"}, packaging={"type": packaging})
    limits = dq.conservative_stacking(item)
    assert (limits.max_levels == 2) == limited


@pytest.mark.req("MA-04", "SA-05")
def test_a_lying_cylinder_that_must_stay_upright_is_reported() -> None:
    drum = article(shape={"kind": "cylinder", "diameter_cm": 60, "length_cm": 90,
                          "axis": "longitudinal"},
                   orientation={"this_side_up": True}, contents={"fragility": "low"})  # fmt: skip
    findings = dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="d", article=drum),)))
    assert [f.code for f in findings] == [dq.FindingCode.LYING_BUT_UPRIGHT]


@pytest.mark.req("EM-01", "DM-03")
@pytest.mark.parametrize(
    ("shape", "packaging", "expected"),
    [
        ({"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40}},
         "single_wall_carton", True),
        ({"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40}},
         "unknown", True),
        ({"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40}},
         "wooden_crate", False),
        ({"kind": "pallet", "pallet_type": "eur",
          "size": {"length_cm": 120, "width_cm": 80, "height_cm": 100}},
         "double_wall_carton", False),
        ({"kind": "bag", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 20}},
         "unknown", False),
    ],
)  # fmt: skip
def test_only_boxes_in_cartons_have_a_strength_model(
    shape: dict[str, Any], packaging: str, expected: bool
) -> None:
    article = Article.model_validate(
        {"reference": "A", "designation": "A", "gross_mass_kg": 10, "shape": shape,
         "packaging": {"type": packaging}}
    )  # fmt: skip
    assert dq.has_strength_model(article) is expected
    if not expected:
        limits = dq.conservative_stacking(article)
        assert limits.nothing_on_top or limits.max_levels is not None
