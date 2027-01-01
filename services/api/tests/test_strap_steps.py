"""The strap steps of the loading instructions (plan step P2.88, ADR-0079 section 5).

The instructions only pass on the plan's straps with the path the validator reads: when to
apply each, where its anchors are and why it gives no credit. Nothing is judged here.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader
from tlo_api.documents.content import plan_document
from tlo_api.documents.pdf import render_pdf
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.instructions import loading_instructions, strap_steps
from tlo_api.planning import PlanStatus, check, rules_for
from tlo_domain.plan import REQUIRED_ACTION_CODES

sys.path.insert(0, str(Path(__file__).parents[3] / "packages" / "validator" / "tests"))
from test_straps import CRATE, XS, Y, strapped, unit

RULES = rules_for(("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642", "ISO-1496"))
#: The reference crate with a load limit that takes the straps' clamp force.
STRONG = {**CRATE, "stacking": {"max_levels": 3, "max_load_on_top_kg": 6000}}


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_each_listed_strap_is_a_step_after_its_unit_with_its_path() -> None:
    plan = strapped([unit(STRONG, 250, Y)])
    checked = check(plan, RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    steps = instructions.straps
    assert [s.number for s in steps] == [1, 2, 3]
    assert [s.x_cm for s in steps] == list(XS)
    assert {(s.after_step, s.credited_to, s.problem) for s in steps} == {(1, "L0/1", None)}
    first = steps[0]
    assert first.left.y_cm < first.right.y_cm
    # The path runs from the left anchor over the crate's top corners to the right anchor.
    path = [(c.y_cm, c.z_cm) for c in first.path]
    assert path == [(-5.0, 0.0), (Y, 200.0), (Y + 60, 200.0), (245.0, 0.0)]
    # The lashing-required finding reaches the step of every unit it names: never filtered.
    required = [i for i, f in enumerate(checked.findings)
                if f.code in REQUIRED_ACTION_CODES]  # fmt: skip
    assert required
    by_unit = {s.unit_id: s.findings for s in instructions.steps}
    for index in required:
        for unit_id in checked.findings[index].unit_ids:
            assert index in by_unit[unit_id]


@pytest.mark.req("AR-05")
def test_without_the_strap_values_a_path_is_its_anchors_and_says_why() -> None:
    plan = strapped([unit(STRONG, 250, Y)])
    (first, *_) = strap_steps(plan, None)
    path = [(c.y_cm, c.z_cm) for c in first.path]
    assert path == [(first.left.y_cm, first.left.z_cm), (first.right.y_cm, first.right.z_cm)]
    assert first.problem == "no rule set to read the strap path with"


@pytest.mark.req("AR-05")
def test_with_the_mode_off_there_is_no_strap_step() -> None:
    # The crate then tips sideways and the plan is refused: the steps list nothing either way.
    plan = strapped([unit(STRONG, 250, Y)], mode=False)
    assert strap_steps(plan, RULES) == []


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_of_a_strapped_plan_says_it_is_valid_only_with_its_straps(
    language: Language,
) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    doc = plan_document(checked, language)
    assert doc.valid_only_with_straps
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(render_pdf(doc))).pages)
    words = " ".join(text.split())
    assert " ".join(TEXTS[language]["securing.strapsListed"].split())[:30] in words
    # The sentence for plans without straps is not printed: it would contradict the plan.
    assert " ".join(TEXTS[language]["securing.straps"].split())[:30] not in words
