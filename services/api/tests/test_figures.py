"""Tests for the key figures of a plan and the web app's plan fixture (plan step P1.37).

The fixture ``apps/web/src/test/fixtures/plan.json`` is what the API answers for a real plan: the
web tests rely on it, so it must stay what the API would answer today.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from tlo_api.documents.content import _summary
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.figures import plan_figures, volume_share
from tlo_api.planning import Checked, PlanStatus
from tlo_api.plans import PlanOut
from tlo_domain.plan import ExcludedLine

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "web"))
import plan_fixture  # noqa: E402

UPDATE = "run: uv run python tools/web/plan_fixture.py"


@pytest.fixture(scope="module")
def stored() -> PlanOut:
    """The committed fixture, read as the API model."""
    return PlanOut.model_validate_json(plan_fixture.OUTPUT.read_text(encoding="utf-8"))


@pytest.mark.req("CF-06", "QL-02")
def test_the_web_fixture_is_what_the_api_answers(stored: PlanOut) -> None:
    again = plan_fixture.answer(stored.plan)
    assert again.status is PlanStatus.VALIDATED
    # Compared as data: prettier lays the file out.
    written = json.loads(plan_fixture.OUTPUT.read_text(encoding="utf-8"))
    assert again.model_dump(mode="json") == written, UPDATE


@pytest.mark.req("CF-04", "RP-01")
def test_the_fill_fixture_is_what_the_api_answers_and_moves_nothing(stored: PlanOut) -> None:
    written = json.loads(plan_fixture.FILL_OUTPUT.read_text(encoding="utf-8"))
    assert plan_fixture.fill(stored.plan) == written, UPDATE
    added = PlanOut.model_validate(written["added"])
    assert added.status is PlanStatus.VALIDATED
    before = {p.unit_id: p for p in stored.plan.placements}
    after = {p.unit_id: p for p in added.plan.placements}
    assert len(after) == len(before) + 1
    assert all(after[unit] == placement for unit, placement in before.items())


@pytest.mark.req("CF-06", "RE-02")
def test_the_figures_of_a_plan(stored: PlanOut) -> None:
    figures = stored.figures
    assert (figures.units_loaded, figures.units_total) == (50, 50)
    # 3 x 480 + 16 x 11 + 2 x 620 + 3 x 180 + 10 x 9 + 4 x 260 + 12 x 22 kg.
    assert figures.mass_kg == pytest.approx(4790)
    assert figures.payload_kg == 10000
    assert figures.volume_share == pytest.approx(0.369, abs=5e-4)
    # The load shares between the axles: 8 t empty vehicle and 4790 kg of goods.
    assert sum(a.load_kg for a in figures.axles) == pytest.approx(8000 + 4790)
    assert [(a.label, a.limit_kg) for a in figures.axles] == [("front", 7100), ("rear", 11500)]


@pytest.mark.req("CA-06", "CF-06")
def test_unloaded_units_count_in_the_total(stored: PlanOut) -> None:
    last = stored.plan.loading_sequence()[-1].unit_id
    plan = stored.plan.model_copy(
        update={"placements": tuple(p for p in stored.plan.placements if p.unit_id != last)}
    )
    shorter = plan_figures(Checked(plan, PlanStatus.INCOMPLETE, ()))
    assert shorter.units_loaded == 49
    # Without the rule set the limits are unknown: no axle figure rather than an unchecked one.
    assert shorter.axles == []
    assert volume_share(plan) < stored.figures.volume_share


@pytest.mark.req("CA-06", "RG-03")
def test_pieces_with_missing_data_count_in_the_total_everywhere(stored: PlanOut) -> None:
    line = ExcludedLine.model_validate({"line_id": "X", "designation": "Unknown crate",
                                        "quantity": 4, "priority": "mandatory",
                                        "reason": "missing_data"})  # fmt: skip
    plan = stored.plan.model_copy(update={"excluded_lines": (line,)})
    assert plan_figures(Checked(plan, PlanStatus.INCOMPLETE, ())).units_total == 54
    assert ("Units loaded", "50 / 54") in _summary(plan, TEXTS[Language.EN])


@pytest.mark.req("CF-06")
def test_an_empty_vehicle_has_zero_figures(stored: PlanOut) -> None:
    plan = stored.plan.model_copy(update={"placements": ()})
    figures = plan_figures(Checked(plan, PlanStatus.INCOMPLETE, ()))
    assert (figures.units_loaded, figures.mass_kg, figures.volume_share) == (0, 0, 0)
