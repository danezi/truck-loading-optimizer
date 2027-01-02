"""The locking bars in the loading instructions and the PDF (plan step P2.94, ADR-0084).

A bar the plan lists is an action after its last unit goes in: the step says so, the
instructions carry the validator's reading (position, rail or band, force) and the PDF lists
it under "Securing equipment". A bar the validator cannot use is shown with its reason.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader
from tlo_api.documents.content import _bar_text, plan_document
from tlo_api.documents.pdf import render_pdf
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.instructions import loading_instructions, locking_bar_steps
from tlo_api.planning import PlanStatus, check, rules_for
from tlo_domain.plan import LoadPlan

sys.path.insert(0, str(Path(__file__).parents[3] / "packages" / "validator" / "tests"))
from test_locking_bars import listed_as_derived, listing, railed, side_by_side
from test_securing import box, plan, unit

RULES = rules_for(("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642", "ISO-1496"))
#: A squat wooden crate (b/h 100/120, does not tip); centre of gravity at 60 cm.
CRATE = box((120, 100, 120), packaging={"type": "wooden_crate"})


def _barred(heights: list[float] | None = None) -> LoadPlan:
    """Two pallets at the headboard, a bar behind them, the rest of the body free."""
    return listed_as_derived(plan(side_by_side(CRATE), railed(heights)), RULES)


def _words(data: bytes) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
                    .split())  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("LO-06")
def test_the_step_after_the_last_unit_sets_the_bar_with_the_validators_reading() -> None:
    checked = check(_barred([95.0]), RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    assert [s.locking_bars for s in instructions.steps] == [[], [1]]
    [bar] = instructions.locking_bars
    assert (bar.number, bar.after_step, bar.unit_ids, bar.steps) == (
        1, 2, ["L0/1", "L1/1"], [1, 2])  # fmt: skip
    assert (bar.x_cm, bar.rail_cm, bar.problem) == (120.0, 95.0, None)
    assert bar.force_n is not None
    assert bar.force_n > 0
    assert not bar.spreader_board
    # Mats only in the step's equipment: the bar is its own list.
    assert [s.equipment for s in instructions.steps] == [[], []]
    plain = loading_instructions(check(plan(side_by_side(CRATE)), RULES))
    assert plain is not None
    assert plain.locking_bars == []


@pytest.mark.req("AR-06")
@pytest.mark.req("DO-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_lists_the_bar_at_its_step_and_in_the_equipment_section(
    language: Language,
) -> None:
    doc = plan_document(check(_barred([95.0]), RULES), language)
    texts = TEXTS[language]
    [line] = doc.locking_bars
    rail = texts["equipment.locking_bar.rail"].format(rail="95")
    assert rail in line
    assert "L0/1, L1/1" in line
    assert texts["equipment.locking_bar.board"] not in line
    assert doc.steps[1].notes[0] == texts["equipment.locking_bar.step"].format(numbers="1")
    assert all(not n.startswith(texts["equipment.locking_bar.step"].format(numbers=""))
               for n in doc.steps[0].notes)  # fmt: skip
    words = _words(render_pdf(doc))
    assert " ".join(texts["equipment"].split()) in words
    assert " ".join(line.split())[:60] in words
    # The condition of the plan, with its head in the document's language.
    [finding] = [f for f in doc.findings if "locking_bar_required" in f]
    if language is not Language.EN:
        head = texts["finding.lockingBarRequired"].split("{message}")[0]
        assert finding.startswith(head)


@pytest.mark.req("AR-06")
@pytest.mark.req("DM-03")
def test_without_declared_heights_the_pdf_gives_the_band_rounded_inwards() -> None:
    doc = plan_document(check(_barred(), RULES), Language.EN)
    [line] = doc.locking_bars
    # Band 60 to 105 cm (ADR-0084 rule 5): the conditional text, never a rail that may not exist.
    assert TEXTS[Language.EN]["equipment.locking_bar.band"].format(low="60", high="105") in line


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_bar_the_validator_cannot_use_refuses_the_plan_and_reads_with_its_reason() -> None:
    staggered = plan([unit(CRATE, 0, 0), unit(CRATE, 200, 100)], railed([95.0]))
    wrong = listing(staggered, ("L0/1", "L1/1"))
    checked = check(wrong, RULES)
    # Never shown as valid: the listed bar is an equipment error (ADR-0084 section 6).
    assert checked.status is PlanStatus.REFUSED
    assert loading_instructions(checked) is None
    [bar] = locking_bar_steps(wrong, RULES, {"L0/1": 1, "L1/1": 2})
    assert bar.problem is not None
    assert "rear faces" in bar.problem
    assert (bar.x_cm, bar.rail_cm, bar.force_n) == (None, None, None)
    # Without a rule set nothing is read, and the line says so instead of guessing (DM-03).
    [unread] = locking_bar_steps(_barred([95.0]), None, {"L0/1": 1, "L1/1": 2})
    assert unread.problem == "no rule set to read the bar with"
    text = _bar_text(unread, dict(TEXTS[Language.EN]))
    assert text.startswith("Locking bar 1 behind L0/1, L1/1 (after step 2)")
