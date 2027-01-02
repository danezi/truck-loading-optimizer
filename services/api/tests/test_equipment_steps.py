"""The securing equipment in the loading instructions and the PDF (plan step P2.30, ADR-0082).

A mat the plan lists is an action before its unit goes in: the step says so with the footprint,
and the PDF has a "Securing equipment (required actions)" section. Nothing is judged here.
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
from tlo_api.instructions import loading_instructions
from tlo_api.planning import PlanStatus, check, rules_for
from tlo_domain.plan import LoadPlan, ViolationCode

sys.path.insert(0, str(Path(__file__).parents[3] / "packages" / "validator" / "tests"))
from test_straps import CRATE, Y, protected, strapped, unit

RULES = rules_for(("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642", "ISO-1496"))
STRONG = {**CRATE, "stacking": {"max_levels": 3, "max_load_on_top_kg": 6000}}


def _matted() -> LoadPlan:
    plan = strapped([unit(STRONG, 250, Y)], securing={"anti_slip_mats": True})
    data = plan.model_dump(mode="json")
    data.pop("valid_only_with_straps")
    data["equipment"] = [{"kind": "anti_slip_mat", "unit_ids": ["L0/1"], "reason": "mat"}]
    return protected(LoadPlan.model_validate(data))


def _words(data: bytes) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
                    .split())  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("LO-06")
def test_the_step_of_a_unit_on_a_mat_lists_the_mat() -> None:
    checked = check(_matted(), RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    assert [s.equipment for s in instructions.steps] == [["anti_slip_mat"]]
    # The mat's condition reaches the unit's step: a required action, never filtered.
    (index,) = [i for i, f in enumerate(checked.findings)
                if f.code is ViolationCode.ANTI_SLIP_REQUIRED]  # fmt: skip
    assert index in instructions.steps[0].findings
    plain = check(protected(strapped([unit(STRONG, 250, Y)])), RULES)
    bare = loading_instructions(plain)
    assert bare is not None
    assert [s.equipment for s in bare.steps] == [[]]


@pytest.mark.req("AR-06")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_lists_the_mat_first_at_its_step_and_in_its_own_section(
    language: Language,
) -> None:
    doc = plan_document(check(_matted(), RULES), language)
    texts = TEXTS[language]
    line, edge = doc.equipment
    assert (edge.kind, edge.unit_id, edge.straps, edge.purpose) == (
        "edge_protector", "L0/1", (1, 2, 3), "strap")  # fmt: skip
    assert (line.kind, line.unit_id, line.step, line.length_cm, line.width_cm) == (
        "anti_slip_mat", "L0/1", 1, 200, 60)  # fmt: skip
    # Said before the straps: the mat goes down before the unit does.
    assert doc.steps[0].notes[0] == texts["equipment.anti_slip_mat.step"].format(
        length="200", width="60")  # fmt: skip
    words = _words(render_pdf(doc))
    assert " ".join(texts["equipment"].split()) in words
    assert " ".join(texts["equipment.anti_slip_mat.line"].format(
        unit="L0/1", step=1, length="200", width="60").split())[:60] in words  # fmt: skip
    plain = plan_document(check(protected(strapped([unit(STRONG, 250, Y)])), RULES), language)
    assert [e.kind for e in plain.equipment] == ["edge_protector"]  # no mat without the input
    assert texts["equipment.anti_slip_mat.line"][:20] not in _words(render_pdf(plain))


@pytest.mark.req("AR-06")
def test_each_strap_names_its_edge_protectors_and_no_step_lays_them_before_the_unit() -> None:
    checked = check(protected(strapped([unit(STRONG, 250, Y)])), RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    assert [[(e.unit_id, e.purpose) for e in s.edge_protectors] for s in instructions.straps] == [
        [("L0/1", "strap")]] * 3  # fmt: skip
    assert [s.equipment for s in instructions.steps] == [[]]
    # The condition reaches the plan, never filtered (a required action without a unit).
    assert any(f.code is ViolationCode.EDGE_PROTECTOR_REQUIRED for f in checked.findings)
    # Without its protectors the plan is refused: the strap's credit would be lost.
    assert check(strapped([unit(STRONG, 250, Y)]), RULES).status is PlanStatus.REFUSED


@pytest.mark.req("AR-06")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_lists_the_edge_protectors_with_their_straps(language: Language) -> None:
    doc = plan_document(check(protected(strapped([unit(STRONG, 250, Y)])), RULES), language)
    texts = TEXTS[language]
    (edge,) = doc.equipment
    assert (edge.kind, edge.straps, edge.purpose) == ("edge_protector", (1, 2, 3), "strap")
    assert doc.steps[0].notes[0] == texts["strap.steps"].format(numbers="#1, #2, #3") + ", " + (
        texts["equipment.edge_protector.step"].format(units="L0/1"))  # fmt: skip
    words = _words(render_pdf(doc))
    line = texts["equipment.edge_protector.line"].format(
        unit="L0/1", step=1, straps="#1, #2, #3", purpose=texts["equipment.purpose.strap"]
    )
    assert " ".join(line.split())[:60] in words
    head = texts["finding.edgeProtectorRequired"].split(";")[0]
    assert (head if language is not Language.EN else "edge_protector_required: Valid only") in words
