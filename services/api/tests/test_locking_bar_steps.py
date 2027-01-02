"""The locking bars in the loading instructions and the PDF (plan steps P2.94, P2.95; ADR-0084).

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
from test_locking_bars_stops import as_derived, stopped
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


# --- after each stop (plan step P2.95, ADR-0084 section 9) -----------------------------------


def _two_stops() -> LoadPlan:
    """Row A at the headboard for stop 2, row B behind it for stop 1, bars as derived."""
    units = [unit(CRATE, 0, 0), unit(CRATE, 0, 100), unit(CRATE, 120, 0), unit(CRATE, 120, 100)]
    return as_derived(stopped(units, [2, 2, 1, 1], railed([95.0])))


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_after_a_stop_is_no_loading_step_and_names_its_stop() -> None:
    checked = check(_two_stops(), RULES)
    assert checked.status is not PlanStatus.REFUSED
    instructions = loading_instructions(checked)
    assert instructions is not None
    first, after = instructions.locking_bars
    assert (first.stop_id, first.unit_ids) == (None, ["L2/1", "L3/1"])
    assert (after.stop_id, after.unit_ids, after.x_cm) == ("s1", ["L0/1", "L1/1"], 120.0)
    # Only the bar of the loading is set at a loading step.
    assert [s.locking_bars for s in instructions.steps] == [[], [], [], [1]]


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_sets_the_bar_after_the_stop_and_says_what_becomes_of_each_bar(
    language: Language,
) -> None:
    doc = plan_document(check(_two_stops(), RULES), language)
    texts = TEXTS[language]
    first, after = doc.locking_bars
    assert texts["equipment.locking_bar.after_step"].format(step=4) in first
    # The stop is named as in the rest of the document (its sequence), not by identifier.
    assert texts["equipment.locking_bar.after_stop"].format(stop="1") in after
    # The bar behind row B leaves with it at stop 1: stowed, never told to go back in.
    assert texts["equipment.locking_bar.stow"].format(stop="1") in first
    assert texts["equipment.locking_bar.back"] not in first
    assert texts["equipment.locking_bar.back"] not in after
    setting = {texts["equipment.locking_bar.step"].format(numbers=n) for n in ("1", "2")}
    notes = [n for step in doc.steps for n in step.notes if n in setting]
    assert notes == [texts["equipment.locking_bar.step"].format(numbers="1")]


@pytest.mark.req("AR-06")
@pytest.mark.req("RE-01")
def test_a_bar_still_in_place_after_a_stop_is_put_back() -> None:
    units = [unit(CRATE, 0, 0), unit(CRATE, 0, 100), unit(CRATE, 180, 0), unit(CRATE, 180, 100)]
    bars = locking_bar_steps(as_derived(stopped(units, [2, 2, 1, 1], railed([95.0]))), RULES,
                             {"L0/1": 1, "L1/1": 2, "L2/1": 3, "L3/1": 4})  # fmt: skip
    fates = {tuple(b.unit_ids): (b.put_back, b.ended_at) for b in bars}
    assert fates == {("L0/1", "L1/1"): (True, None), ("L2/1", "L3/1"): (False, "s1")}
