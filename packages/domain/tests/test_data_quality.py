"""Tests for tlo_domain.data_quality (plan step P1.07).

Acceptance criteria: a unit without dimensions is reported and never placed; an estimated
weight is flagged as estimated in the plan; missing fragility information leads to limited
stacking, never unlimited.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from tlo_domain import data_quality as dq
from tlo_domain.article import Article, BoxShape, ContentCategory, DataSource, Fragility, Stacking
from tlo_domain.geometry import Dimensions
from tlo_domain.load_list import LoadLine, LoadList
from tlo_domain.plan import LoadPlan, Severity, ViolationCode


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


# --- DM-01: missing dimensions -------------------------------------------------------------


@pytest.mark.req("DM-01", "SA-05")
@pytest.mark.parametrize("missing", ["length_cm", "width_cm", "height_cm"])
def test_a_unit_without_dimensions_is_reported_and_never_placed(missing: str) -> None:
    drafts = (draft(id="ok"), draft(id="broken", **{missing: None}), draft(id="ok2"))
    lines, findings = dq.complete_drafts(drafts)
    assert [line.id for line in lines] == ["ok", "ok2"]
    assert [(f.code, f.severity, f.line_id) for f in findings] == [
        (dq.FindingCode.MISSING_DIMENSIONS, dq.FindingSeverity.BLOCKING, "broken")
    ]
    assert "measure" in findings[0].message
    units = LoadList(name="x", lines=lines).expand()
    assert all(u.line_id != "broken" for u in units)


@pytest.mark.req("DM-01")
@given(flags=st.lists(st.booleans(), min_size=1, max_size=8))
def test_only_complete_lines_reach_the_list(flags: list[bool]) -> None:
    drafts = tuple(draft(id=f"L{i}", height_cm=40 if ok else None) for i, ok in enumerate(flags))
    lines, findings = dq.complete_drafts(drafts)
    assert [line.id for line in lines] == [f"L{i}" for i, ok in enumerate(flags) if ok]
    assert {f.line_id for f in findings} == {f"L{i}" for i, ok in enumerate(flags) if not ok}


# --- DM-02: estimated weight ---------------------------------------------------------------


@pytest.mark.req("DM-02")
def test_a_missing_weight_is_estimated_from_density_and_volume() -> None:
    lines, findings = dq.complete_drafts((draft(gross_mass_kg=None, categories=["textile"]),))
    estimated = lines[0].article
    assert estimated.mass_source is DataSource.ESTIMATED
    # 60 x 40 x 40 cm = 0.096 m³ x 150 kg/m³
    assert estimated.gross_mass_kg == pytest.approx(14.4)
    assert [f.code for f in findings] == [dq.FindingCode.ESTIMATED_MASS]


@pytest.mark.req("DM-02")
def test_several_categories_use_the_densest_one() -> None:
    lines, _ = dq.complete_drafts((draft(gross_mass_kg=None, categories=["textile", "glass"]),))
    assert lines[0].article.gross_mass_kg == pytest.approx(0.096 * 600)


def test_every_category_has_a_density() -> None:
    assert set(dq.DENSITY_KG_PER_M3) == set(ContentCategory)


@pytest.mark.req("DM-02", "CA-06")
def test_an_estimated_weight_is_flagged_as_estimated_in_the_plan() -> None:
    lines, _ = dq.complete_drafts((draft(id="est", gross_mass_kg=None, quantity=2), draft(id="ok")))
    load_list = LoadList(name="x", lines=lines)
    units = load_list.expand()
    violations = dq.estimated_data_violations(units)
    assert len(violations) == 1
    warning = violations[0]
    assert (warning.code, warning.severity) == (ViolationCode.ESTIMATED_DATA, Severity.WARNING)
    assert warning.unit_ids == ("est/1", "est/2")
    assert "weight estimated" in warning.message
    plan = LoadPlan.model_validate({
        "name": "p", "vehicle": VAN, "load_list": load_list.model_dump(),
        "unplaced": [{"unit_id": u.id, "reason": "no_space"} for u in units],
        "violations": [warning.model_dump(),
                       {"code": "mandatory_not_loaded", "severity": "error", "message": "x",
                        "unit_ids": [u.id for u in units]}],
        "provenance": {"engine_version": "0.1.0", "seed": 1},
    })  # fmt: skip
    assert plan.violations[0].requirement_ids == ("DM-02",)


VAN = {
    "name": "Van", "kind": "van", "body_type": "box",
    "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    "openings": [{"wall": "rear", "width_cm": 155, "height_cm": 180}],
    "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    "supports": [{"label": "f", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
                  "steering": True, "driven": True},
                 {"label": "r", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2300}],
}  # fmt: skip


# --- SA-05: suspicious data ----------------------------------------------------------------


@pytest.mark.req("SA-05")
@pytest.mark.parametrize(
    ("size", "mass", "suspicious"),
    [
        ((200, 100, 100), 0.5, True),  # a carton of 2 m³ weighing 0.5 kg (specification example)
        ((60, 40, 40), 15, False),
        ((10, 10, 10), 9, True),  # 9 000 kg/m³: heavier than steel
        ((100, 100, 100), 10, False),  # 10 kg/m³ is the lower limit
    ],
)
def test_suspicious_densities_are_reported(
    size: tuple[float, float, float], mass: float, suspicious: bool
) -> None:
    item = article(gross_mass_kg=mass, shape={"kind": "box", "size": dict(
        zip(("length_cm", "width_cm", "height_cm"), size, strict=True))},
        contents={"fragility": "low"})  # fmt: skip
    findings = dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="a", article=item),)))
    codes = [f.code for f in findings]
    assert (dq.FindingCode.SUSPICIOUS_DENSITY in codes) == suspicious


@pytest.mark.req("SA-05", "LI-05")
def test_dismantled_parts_that_weigh_too_little_are_reported() -> None:
    bed = article(gross_mass_kg=80, contents={"fragility": "low"})
    light = article(reference="P", gross_mass_kg=10, contents={"fragility": "low"})
    line = LoadLine(id="bed", article=bed, dismantled_parts=({"article": light, "quantity": 2},))  # type: ignore[arg-type]
    codes = [f.code for f in dq.check_load_list(LoadList(name="x", lines=(line,)))]
    assert codes == [dq.FindingCode.DISMANTLED_PARTS_TOO_LIGHT]
    heavy = article(reference="P", gross_mass_kg=40, contents={"fragility": "low"})
    line = LoadLine(id="bed", article=bed, dismantled_parts=({"article": heavy, "quantity": 2},))  # type: ignore[arg-type]
    assert dq.check_load_list(LoadList(name="x", lines=(line,))) == ()


@pytest.mark.req("DM-02", "DM-03")
def test_check_reports_estimated_data_and_unknown_fragility() -> None:
    item = article(mass_source="estimated", dimensions_source="estimated")
    findings = dq.check_load_list(LoadList(name="x", lines=(LoadLine(id="a", article=item),)))
    assert [f.code for f in findings] == [dq.FindingCode.ESTIMATED_MASS,
                                          dq.FindingCode.ESTIMATED_DIMENSIONS,
                                          dq.FindingCode.UNKNOWN_FRAGILITY]  # fmt: skip
    assert all(f.severity is dq.FindingSeverity.WARNING for f in findings)
    assert findings[2].requirement_ids == ("DM-03",)


# --- DM-03: conservative stacking ----------------------------------------------------------


@pytest.mark.req("DM-03", "MA-05")
@given(
    levels=st.one_of(st.none(), st.integers(min_value=1, max_value=100)),
    load=st.one_of(st.none(), st.floats(min_value=0, max_value=10_000)),
    mass=st.floats(min_value=0.1, max_value=2000),
)
def test_unknown_fragility_never_allows_unlimited_stacking(
    levels: int | None, load: float | None, mass: float
) -> None:
    assume(not (levels == 1 and load))  # a contradictory declaration is rejected anyway
    stacking = Stacking(max_levels=levels, max_load_on_top_kg=load)
    item = article(gross_mass_kg=mass, stacking=stacking.model_dump())
    result = dq.conservative_stacking(item)
    assert result.max_levels is not None
    assert result.max_levels <= 2
    assert result.max_load_on_top_kg is not None
    assert result.max_load_on_top_kg <= mass
    if load is not None:
        assert result.max_load_on_top_kg <= load  # a stricter declaration is kept


@pytest.mark.req("DM-03")
def test_high_fragility_takes_nothing_on_top() -> None:
    result = dq.conservative_stacking(article(contents={"fragility": "high"}))
    assert (result.nothing_on_top, result.max_levels, result.max_load_on_top_kg) == (True, 1, 0)


@pytest.mark.req("DM-03")
@pytest.mark.parametrize("fragility", [Fragility.NONE, Fragility.LOW, Fragility.MEDIUM])
def test_known_fragility_keeps_the_declaration(fragility: Fragility) -> None:
    item = article(contents={"fragility": fragility}, stacking={"max_levels": 5})
    assert dq.conservative_stacking(item) == item.stacking


@pytest.mark.req("DM-03")
def test_declared_nothing_on_top_is_kept() -> None:
    item = article(stacking={"nothing_on_top": True})
    assert dq.conservative_stacking(item) == item.stacking


def test_draft_lines_carry_their_line_data() -> None:
    lines, _ = dq.complete_drafts(
        (
            draft(
                reference=None,
                stop_id="S1",
                group="kitchen",
                remarks="fragile",
                priority="optional",
                quantity=3,
            ),
        )
    )
    line = lines[0]
    assert line.article.reference == "L1"
    assert (line.stop_id, line.group, line.remarks, line.priority, line.quantity) == (
        "S1",
        "kitchen",
        "fragile",
        "optional",
        3,
    )
    assert line.article.shape == BoxShape(size=Dimensions(length_cm=60, width_cm=40, height_cm=40))


@pytest.mark.req("DM-03", "MA-05")
def test_one_declared_level_means_nothing_above() -> None:
    result = dq.conservative_stacking(article(stacking={"max_levels": 1}))
    assert (result.max_levels, result.max_load_on_top_kg) == (1, 0)
