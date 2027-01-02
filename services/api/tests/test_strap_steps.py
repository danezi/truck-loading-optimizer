"""The strap steps of the loading instructions (plan step P2.88, ADR-0079 section 5).

The instructions only pass on the plan's straps with the path the validator reads: when to
apply each, where its anchors are and why it gives no credit. Nothing is judged here. The PDF
lists them too (plan step P2.90); its text for a strapped plan is a golden file in each
language: accept a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest services/api/tests/test_strap_steps.py``.
"""

from __future__ import annotations

import dataclasses
import io
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from tlo_api.documents.content import plan_document
from tlo_api.documents.pdf import render_pdf
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.instructions import loading_instructions, strap_steps
from tlo_api.planning import PlanStatus, check, rules_for
from tlo_domain.plan import REQUIRED_ACTION_CODES, LoadPlan

sys.path.insert(0, str(Path(__file__).parents[3] / "packages" / "validator" / "tests"))
from test_straps import CRATE, XS, Y, protected, unit
from test_straps import strapped as bare_strapped


def strapped(*args: Any, **kwargs: Any) -> LoadPlan:
    """The test plan with the edge protectors its straps need, as the engine lists them."""
    return protected(bare_strapped(*args, **kwargs))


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


# --- the PDF (P2.90) ---------------------------------------------------------------------------

GOLDEN = Path(__file__).parent / "golden"


def _words(data: bytes) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
                    .split())  # fmt: skip


def _flat(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_lists_each_strap_after_its_step_with_its_tension_and_how_to_apply_it(
    language: Language,
) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    doc = plan_document(checked, language)
    texts = TEXTS[language]
    assert [(s.number, s.after_step, s.x_cm) for s in doc.straps] == [
        (n, 1, x) for n, x in enumerate(XS, start=1)]  # fmt: skip
    assert {s.problem for s in doc.straps} == {None}
    # The STF the count assumes, and the most per leg the clamp force allowed for (rule 13).
    assert {(s.stf_dan, s.max_dan, s.lc_dan) for s in doc.straps} == {(250.0, 500.0, 2000.0)}
    # Said first at the step after which the straps go on, so that no cut can drop it.
    # The edge protectors are put on with the straps (ADR-0083): named in the same note.
    assert doc.steps[0].notes[0] == texts["strap.steps"].format(numbers="#1, #2, #3") + ", " + (
        texts["equipment.edge_protector.step"].format(units="L0/1"))  # fmt: skip
    words = _words(render_pdf(doc))
    assert _flat(texts["straps"]) in words
    assert _flat(texts["strap.tension"].format(stf="250", max="500")) in words
    assert _flat(texts["strap.guide.kind"].format(lc="2000", stf="250")) in words
    for key in ("ratchet", "edges", "tension", "doors", "retension"):
        assert _flat(texts[f"strap.guide.{key}"])[:40] in words, key
    # The check's lashing-required warnings are printed, never filtered (CLAUDE.md 2.4).
    assert "lashing_required" in words


@pytest.mark.req("AR-05")
def test_a_declared_lower_stf_is_the_one_printed() -> None:
    plan = strapped([unit(STRONG, 250, Y)])
    securing = plan.load_list.securing
    assert securing is not None
    lower = plan.load_list.model_copy(update={"securing": securing.model_copy(
        update={"strap_stf_n": 1500.0})})  # fmt: skip
    # The plan then needs more straps and is refused; the value the PDF prints comes from here.
    steps = strap_steps(plan.model_copy(update={"load_list": lower}), RULES)
    assert steps
    assert {s.stf_n for s in steps} == {1500.0}
    # The ceiling stays the clamp force's, from the rule set: never lowered by a declaration.
    assert {s.stf_max_n for s in steps} == {5000.0}


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("language", list(Language))
def test_the_strap_note_survives_a_step_cell_cut_to_its_longest(language: Language) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    doc = plan_document(checked, language)
    first = doc.steps[0]
    long = dataclasses.replace(first, notes=(*first.notes, "x" * 900))
    words = _words(render_pdf(dataclasses.replace(doc, steps=(long, *doc.steps[1:]))))
    assert _flat(TEXTS[language]["strap.steps"].format(numbers="#1, #2, #3")) in words


@pytest.mark.req("AR-05")
@pytest.mark.req("QL-03")
def test_a_strapped_plan_always_gives_the_same_pdf_bytes() -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    assert render_pdf(plan_document(checked)) == render_pdf(plan_document(checked))


@pytest.mark.req("AR-05")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_says_when_a_strap_has_no_credit_and_its_tension_is_unknown(
    language: Language,
) -> None:
    # Deliberately artificial: a plan checked without its rule set. A real strap without credit
    # makes the plan refused, and a refused plan is never printed; this shows the column.
    checked = dataclasses.replace(check(strapped([unit(STRONG, 250, Y)]), RULES), rules=None)
    doc = plan_document(checked, language)
    texts = TEXTS[language]
    assert {s.stf_dan for s in doc.straps} == {None}
    words = _words(render_pdf(doc))
    assert _flat(texts["strap.unknown"]) in words
    problem = texts["strap.problem"].format(problem="no rule set to read the strap path with")
    assert _flat(problem)[:60] in words


@pytest.mark.req("AR-05")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_of_a_strapped_plan_prints_as_its_accepted_golden_text(
    language: Language,
) -> None:
    checked = check(strapped([unit(STRONG, 250, Y)]), RULES)
    data = render_pdf(plan_document(checked, language))
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages) + "\n"
    golden = GOLDEN / f"strapped-{language.value}.txt"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        golden.write_text(text, encoding="utf-8", newline="\n")
    assert text == golden.read_text(encoding="utf-8"), "accept a change with UPDATE_GOLDEN=1"


@pytest.mark.req("AR-05")
def test_the_printed_tension_is_never_an_inverted_range() -> None:
    from tlo_api.documents.content import StrapLine
    from tlo_api.documents.pdf import _tension

    texts = TEXTS[Language.EN]

    def line(stf: float | None, top: float | None) -> StrapLine:
        return StrapLine(number=1, after_step=1, x_cm=100, left_x_cm=100, right_x_cm=100,
                         stf_dan=stf, problem=None, max_dan=top)  # fmt: skip

    assert _tension(line(250.04, 500.09), texts) == texts["strap.tension"].format(
        stf="250.1", max="500")  # fmt: skip
    # The ceiling is the STF itself: one exact value, never "at least 250.1, at most 250".
    assert _tension(line(250.05, 250.05), texts) == texts["strap.tensionExact"].format(stf="250")
    assert _tension(line(None, None), texts) == texts["strap.unknown"]
