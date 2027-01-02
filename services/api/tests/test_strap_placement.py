"""How precisely a unit of a strapped column must stand, per loading step (P2.92, ADR-0081).

The validator counts top-over straps with the floor unit up to the placement tolerance off its
position (ADR-0081). The step card may give that tolerance only where ADR-0081 section 7 holds:
no other strapped column within twice the tolerance beside it, no other strap within twice the
tolerance along it, no unit outside the strapped columns near it or its straps (ADR-0081
section 10). Units above the floor unit are placed on the unit below as shown, measured from it.
"""

from __future__ import annotations

import dataclasses
import io
import random
import sys
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from tlo_api.documents.content import _placement_text, plan_document
from tlo_api.documents.pdf import render_pdf
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.instructions import Corners, loading_instructions, strap_placements
from tlo_api.planning import PlanStatus, check, rules_for
from tlo_domain.plan import LoadPlan
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_validator.strapping import StrapValues, strap_paths, strap_values

sys.path.insert(0, str(Path(__file__).parents[3] / "packages" / "validator" / "tests"))
from test_securing import box
from test_straps import CRATE, XS, Y, anchors, protected, unit
from test_straps import strapped as bare_strapped


def strapped(*args: Any, **kwargs: Any) -> LoadPlan:
    """The test plan with the edge protectors its straps need, as the engine lists them."""
    return protected(bare_strapped(*args, **kwargs))


RULES = rules_for(("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642", "ISO-1496"))
STRONG = {**CRATE, "stacking": {"max_levels": 3, "max_load_on_top_kg": 6000}}
#: A low crate (60 cm across, 50 cm high) to stand on the reference crate.
SMALL = box((60, 60, 50), 50, underside_material="wood", packaging={"type": "wooden_crate"})


def _boxes(plan: LoadPlan) -> tuple[dict[str, Corners], dict[str, int]]:
    boxes: dict[str, Corners] = {}
    for p in plan.loading_sequence():
        box = plan.placed_box(p)
        boxes[p.unit_id] = (box.origin.as_tuple(), box.max_corner_cm)
    return boxes, {p.unit_id: p.loading_rank for p in plan.loading_sequence()}


def _placements(plan: LoadPlan, rules: RuleSet | None = RULES) -> dict[str, Any]:
    boxes, rank = _boxes(plan)
    return strap_placements(plan, rules, boxes, rank)


def _also_strapped(plan: LoadPlan, credited_to: str, xs: tuple[float, ...]) -> LoadPlan:
    """The plan with straps at ``xs`` credited to ``credited_to`` as well, after its unit."""
    data = plan.model_dump(mode="json")
    points = data["vehicle"]["equipment"]["lashing_points"]
    after = next(p["loading_rank"] for p in data["placements"] if p["unit_id"] == credited_to)
    for x in xs:
        if not any(p["position"]["x_cm"] == x for p in points):
            points += [{"position": {"x_cm": x, "y_cm": y, "z_cm": 0.0}, "capacity_n": 20_000.0}
                       for y in (-5.0, 245.0)]  # fmt: skip
        left, right = anchors(data["vehicle"], x)
        data["straps"].append({"left_anchor": left, "right_anchor": right, "x_cm": x,
                               "credited_to": credited_to, "after_rank": after})  # fmt: skip
    data["straps"].sort(key=lambda s: (s["x_cm"], s["credited_to"], s["left_anchor"]))
    data.pop("valid_only_with_straps", None)  # derived from the straps again
    return LoadPlan.model_validate(data)


def _two_columns(gap_cm: float) -> LoadPlan:
    """Two reference crates side by side across, ``gap_cm`` apart, each with its own straps."""
    plan = strapped([unit(STRONG, 250, 20), unit(STRONG, 250, 80 + gap_cm)])
    # A lashing point holds one strap: the second column's straps sit 10 cm behind.
    return _also_strapped(plan, "L1/1", tuple(x + 10 for x in XS))


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
def test_a_lone_strapped_crate_gets_its_wall_distance_and_the_tolerance() -> None:
    found = _placements(strapped([unit(STRONG, 250, Y)]))
    assert set(found) == {"L0/1"}
    placement = found["L0/1"]
    assert placement.floor
    assert placement.column_step == 1
    assert (placement.wall, placement.distance_cm) == ("left wall", Y)
    assert placement.tolerance_cm == 5.0
    assert placement.exact_reason is None


@pytest.mark.req("AR-05")
def test_the_nearer_side_wall_is_named() -> None:
    found = _placements(strapped([unit(STRONG, 250, 150)]))
    assert (found["L0/1"].wall, found["L0/1"].distance_cm) == ("right wall", 30.0)


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
def test_a_unit_on_the_strapped_crate_is_measured_from_it_not_given_the_tolerance() -> None:
    plan = strapped([unit(STRONG, 250, Y), unit(SMALL, 300, Y, 200)], credited_to="L0/1")
    found = _placements(plan)
    assert set(found) == {"L0/1", "L1/1"}
    upper = found["L1/1"]
    assert not upper.floor
    assert upper.column_step == 1
    assert upper.below_steps == [1]


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
def test_a_third_level_unit_is_measured_from_the_unit_it_rests_on() -> None:
    plan = strapped([unit(STRONG, 250, Y), unit(SMALL, 300, Y, 200), unit(SMALL, 300, Y, 250)],
                    credited_to="L0/1")  # fmt: skip
    found = _placements(plan)
    assert (found["L2/1"].column_step, found["L2/1"].below_steps) == (1, [2])
    # The PDF names the unit it rests on, not the floor unit (the layout itself need not pass).
    texts = dict(TEXTS[Language.EN])
    assert _placement_text(found["L2/1"], texts) == texts["strap.place.flush"].format(
        step=1, below="2")  # fmt: skip


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
@pytest.mark.parametrize(("gap_cm", "exact"), [(0.0, True), (9.9, True), (10.0, True),
                                                 (10.1, False), (30.0, False)])  # fmt: skip
def test_two_strapped_columns_closer_than_twice_the_tolerance_are_placed_exactly(
    gap_cm: float, exact: bool
) -> None:
    # Both columns may stand 5 cm off towards each other: at 10 cm or less they could close to
    # contact (ADR-0081 section 7).
    found = _placements(_two_columns(gap_cm))
    for unit_id in ("L0/1", "L1/1"):
        if exact:
            assert found[unit_id].tolerance_cm is None
            assert found[unit_id].exact_reason == "across"
        else:
            # The straps of the other column lie along this one: still exact, for that reason.
            assert found[unit_id].exact_reason == "along"


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
@pytest.mark.parametrize(("anchors_x", "exact"), [
    ((465.0, 465.0), True), ((466.0, 466.0), False), ((460.0, 465.0), True),
    ((466.0, 476.0), False), ((234.0, 234.0), False), ((235.0, 235.0), True),
])  # fmt: skip
def test_another_columns_strap_range_within_twice_the_tolerance_along_means_exact(
    anchors_x: tuple[float, float], exact: bool
) -> None:
    # The first crate spans x 250..450. A small crate well beside it across carries one strap
    # whose anchors stand at ``anchors_x``: the validator reads its range as the anchors' x
    # widened by the 5 cm edge margin, fixed while the crate moves 5 cm along; 5 cm more is
    # kept as margin: the range must stay more than 10 cm from the crate's ends, so the anchors
    # more than 15 cm.
    mean = sum(anchors_x) / 2
    plan = strapped([unit(STRONG, 250, Y), unit(SMALL, mean - 30, 0)])
    data = plan.model_dump(mode="json")
    points = data["vehicle"]["equipment"]["lashing_points"]
    for x, y in zip(anchors_x, (-5.0, 245.0), strict=True):
        points.append({"position": {"x_cm": x, "y_cm": y, "z_cm": 0.0}, "capacity_n": 20_000.0})
    data["straps"].append({"left_anchor": len(points) - 2, "right_anchor": len(points) - 1,
                           "x_cm": mean, "credited_to": "L1/1", "after_rank": 2})  # fmt: skip
    data["straps"].sort(key=lambda s: (s["x_cm"], s["credited_to"], s["left_anchor"]))
    found = _placements(LoadPlan.model_validate(data))
    assert found["L0/1"].exact_reason == ("along" if exact else None)


def _layout(rng: random.Random) -> LoadPlan:
    """Crate A strapped at x 20..220 and a crate B somewhere behind it, strapped or not."""
    x_b, y_b = rng.uniform(200, 400), rng.uniform(0, 180)
    plan = strapped([unit(STRONG, 20, rng.uniform(0, 180)), unit(STRONG, x_b, y_b)], xs=())
    plan = _also_strapped(plan, "L0/1", (70.0, 120.0, 170.0))
    if rng.random() < 0.5:
        plan = _also_strapped(plan, "L1/1", (round(x_b + 100),))
    return plan


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
def test_a_given_margin_never_brings_the_column_near_a_strap_or_unit_it_was_checked_without() -> (
    None
):
    # The guarantee itself, on random layouts: moved by its margin, a column that was given one
    # stays clear of every strap range but its own, of every other unit beside it by more than
    # the other unit's own possible move, and keeps every other unit out of its own straps'
    # range (ADR-0081 sections 7 and 10).
    rng = random.Random(292)  # noqa: S311 - reproducible test data, not security
    given = 0
    for _ in range(200):
        plan = _layout(rng)
        values = strap_values(plan, RULES)
        assert isinstance(values, StrapValues)
        paths = strap_paths(plan, values)
        boxes, _ = _boxes(plan)
        for root, placement in _placements(plan).items():
            if placement.tolerance_cm is None:
                continue
            given += 1
            t = placement.tolerance_cm
            reach = max(2 * t, t + 2.5)
            (x0, y0, _), (x1, y1, _) = boxes[root]
            own = [(p.x_low, p.x_high) for p in paths if p.strap.credited_to == root]
            for p in paths:
                if p.strap.credited_to != root:
                    assert p.x_high < x0 - reach or p.x_low > x1 + reach
            for other, ((ox0, oy0, _), (ox1, oy1, _)) in boxes.items():
                if other == root:
                    continue
                if min(x1, ox1) - max(x0, ox0) >= -2 * t:
                    assert max(oy0 - y1, y0 - oy1) > 2 * t
                for low, high in own:
                    assert ox0 > high + reach or ox1 < low - reach
    assert given >= 20


@pytest.mark.req("AR-05")
@pytest.mark.req("LO-06")
@pytest.mark.parametrize(("y_other", "x_other", "exact"), [
    (150.0, 250.0, True),    # unstrapped box right beside the crate, under a strap
    (160.1, 250.0, True),    # more than 10 cm beside, but still under its straps' range
    (0.0, 431.0, True),      # behind it, 6 cm from the last strap's range (415..425)
    (0.0, 436.0, False),     # 11 cm from that range, and beside it by more than 10 cm
])  # fmt: skip
def test_a_unit_without_straps_near_the_column_or_its_straps_means_exact(
    y_other: float, x_other: float, exact: bool
) -> None:
    # The check held every other unit fixed; pushed by the crew towards the strap or the crate,
    # an unstrapped unit could meet them (ADR-0081 section 10, ``near``).
    plan = strapped([unit(STRONG, 250, Y), unit(SMALL, x_other, y_other)], after_rank=1,
                    credited_to="L0/1")  # fmt: skip
    found = _placements(plan)
    assert found["L0/1"].exact_reason == ("near" if exact else None)


@pytest.mark.req("AR-05")
def test_without_the_tolerance_or_without_rules_every_unit_is_placed_exactly() -> None:
    plan = strapped([unit(STRONG, 250, Y)])
    value = None
    rules = RULES.model_copy(update={
        "lashing": RULES.lashing.model_copy(update={"placement_tolerance_cm": value})})  # fmt: skip
    for found in (_placements(plan, rules), _placements(plan, None)):
        assert found["L0/1"].tolerance_cm is None
        assert found["L0/1"].exact_reason == "unknown"


@pytest.mark.req("AR-05")
def test_a_zero_tolerance_means_exact() -> None:
    plan = strapped([unit(STRONG, 250, Y)])
    zero = SourcedValue(value=0.0, source="t", verified=False)
    rules = RULES.model_copy(update={"lashing": RULES.lashing.model_copy(update={
        "placement_tolerance_cm": zero})})  # fmt: skip
    found = _placements(plan, rules)["L0/1"]
    assert (found.tolerance_cm, found.exact_reason) == (None, "unknown")


@pytest.mark.req("AR-05")
def test_the_loading_steps_carry_the_placement_and_the_mode_off_carries_none() -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    (step,) = instructions.steps
    assert step.strap_placement is not None
    assert step.strap_placement.tolerance_cm == 5.0
    assert _placements(strapped([unit(STRONG, 250, Y)], mode=False)) == {}


# --- the PDF -------------------------------------------------------------------------------------


def _pdf_words(doc: Any) -> str:
    data = render_pdf(doc)
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    return " ".join(text.split())


def _flat(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_states_the_tolerance_as_an_unverified_assumption_and_each_units_place(
    language: Language,
) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    doc = plan_document(checked, language)
    texts = TEXTS[language]
    assert doc.strap_tolerance_cm == 5.0
    words = _pdf_words(doc)
    assert _flat(texts["strap.guide.tolerance"].format(tolerance="5")) in words
    place = texts["strap.place.within"].format(distance="90", wall=texts["towards.left wall"],
                                               side=texts["strap.side.left wall"],
                                               tolerance="5")  # fmt: skip
    assert place in doc.steps[0].notes
    # Said right after the strap note, so a long cell keeps both.
    assert doc.steps[0].notes[1] == place


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("language", list(Language))
def test_without_a_tolerance_the_pdf_says_to_place_every_strapped_unit_exactly(
    language: Language,
) -> None:
    rules = RULES.model_copy(update={
        "lashing": RULES.lashing.model_copy(update={"placement_tolerance_cm": None})})  # fmt: skip
    # Checked with the tolerance, printed as if the rule set had none: the fail-safe wording.
    checked = dataclasses.replace(check(strapped([unit(STRONG, 250, Y)]), RULES), rules=rules)
    doc = plan_document(checked, language)
    texts = TEXTS[language]
    assert doc.strap_tolerance_cm is None
    assert _flat(texts["strap.guide.noTolerance"]) in _pdf_words(doc)
    exact = texts["strap.place.exact"].format(distance="90", wall=texts["towards.left wall"],
                                              side=texts["strap.side.left wall"],
                                              why=texts["strap.why.unknown"])  # fmt: skip
    assert exact in doc.steps[0].notes


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
@pytest.mark.parametrize("language", [Language.DE, Language.FR])
def test_the_lashing_warning_comes_in_the_documents_language_with_the_validator_text(
    language: Language,
) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    doc = plan_document(checked, language)
    (line,) = (f for f in doc.findings if f.startswith("lashing_required"))
    warning = next(v for v in checked.findings if v.code.value == "lashing_required")
    assert line == TEXTS[language]["finding.lashingRequired"].format(
        count="3", required="3", root="L0/1", message=warning.message)  # fmt: skip
    english = plan_document(checked, Language.EN)
    assert f"lashing_required: {warning.message}" in english.findings
