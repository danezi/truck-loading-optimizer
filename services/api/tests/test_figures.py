"""Tests for the key figures of a plan and the web app's plan fixture (plan step P1.37).

The fixture ``apps/web/src/test/fixtures/plan.json`` is what the API answers for a real plan: the
web tests rely on it, so it must stay what the API would answer today.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from tlo_api.documents.content import _summary
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.figures import (
    BulkheadFigure,
    floor_share,
    handling_runs,
    plan_figures,
    volume_share,
)
from tlo_api.planning import Checked, PlanStatus
from tlo_api.plans import PlanOut
from tlo_api.variants import LeftOverOut, variant_figures
from tlo_domain.load_list import Priority
from tlo_domain.plan import ExcludedLine, LoadPlan, Placement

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


@pytest.mark.req("TE-02", "SI-03")
def test_the_reefer_fixture_is_what_the_api_answers() -> None:
    written = json.loads(plan_fixture.REEFER_OUTPUT.read_text(encoding="utf-8"))
    assert plan_fixture.reefer().model_dump(mode="json") == written, UPDATE
    assert written["status"] == "validated"
    assert written["instructions"]["bulkheads"] == [
        {"label": "B1", "position_cm": 560.0, "thickness_cm": 6.0, "before_step": 13}
    ]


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


# --- plan variant indicators (P2.28; CA-05, ADR-0058) ------------------------------------------


def _key(plan: LoadPlan, placement: Placement) -> tuple[str, int | None, tuple[float, ...]]:
    """What ``handling_runs`` groups by: article, stop and placed size."""
    unit = plan.unit(placement.unit_id)
    size = plan.placed_box(placement).size.as_tuple()
    return (unit.article.model_dump_json(), unit.stop_sequence, size)


def _reranked(plan: LoadPlan, order: list[int]) -> LoadPlan:
    """The plan with its placements loaded in another order (ranks only, no move)."""
    sequence = plan.loading_sequence()
    placements = [sequence[i].model_copy(update={"loading_rank": rank})
                  for rank, i in enumerate(order, start=1)]  # fmt: skip
    return plan.model_copy(update={"placements": tuple(placements)})


@pytest.mark.req("CA-05")
def test_handling_runs_count_changes_of_article_or_orientation(stored: PlanOut) -> None:
    plan = stored.plan
    assert handling_runs(plan.model_copy(update={"placements": ()})) == 0
    first = plan.loading_sequence()[0]
    assert handling_runs(plan.model_copy(update={"placements": (first,)})) == 1
    keys = {_key(plan, p) for p in plan.placements}
    # Grouped by key, each kind of unit is one run: the fewest changes the load allows.
    grouped = sorted(range(len(plan.placements)),
                     key=lambda i: _key(plan, plan.loading_sequence()[i]))  # fmt: skip
    assert handling_runs(_reranked(plan, grouped)) == len(keys)


@pytest.mark.req("CA-05")
@given(data=st.data())
@settings(max_examples=40, deadline=None)
def test_handling_runs_stay_between_the_kinds_and_the_units(data: st.DataObject) -> None:
    plan = PlanOut.model_validate_json(plan_fixture.OUTPUT.read_text(encoding="utf-8")).plan
    order = data.draw(st.permutations(range(len(plan.placements))))
    runs = handling_runs(_reranked(plan, list(order)))
    assert len({_key(plan, p) for p in plan.placements}) <= runs <= len(plan.placements)


@pytest.mark.req("CA-05")
def test_floor_share_counts_only_units_on_the_floor(stored: PlanOut) -> None:
    plan = stored.plan
    share = floor_share(plan)
    assert 0 < share <= 1
    assert floor_share(plan.model_copy(update={"placements": ()})) == 0
    on_top = [p for p in plan.placements if plan.placed_box(p).origin.z_cm > 0]
    assert on_top, "the reference plan stacks units"
    floor_only = plan.model_copy(
        update={"placements": tuple(p for p in plan.placements if p not in on_top)}
    )
    assert floor_share(floor_only) == pytest.approx(share)


@pytest.mark.req("CA-05")
@given(data=st.data())
@settings(max_examples=40, deadline=None)
def test_floor_share_stays_between_zero_and_one(data: st.DataObject) -> None:
    plan = PlanOut.model_validate_json(plan_fixture.OUTPUT.read_text(encoding="utf-8")).plan
    kept = data.draw(st.lists(st.sampled_from(plan.placements), unique_by=lambda p: p.unit_id))
    share = floor_share(plan.model_copy(update={"placements": tuple(kept)}))
    assert 0 <= share <= 1


@pytest.mark.req("CA-05", "LO-03")
def test_variant_figures_sum_over_the_vehicles(stored: PlanOut) -> None:
    one = variant_figures([stored], [])
    two = variant_figures([stored, stored], [])
    assert (one.vehicles_used, two.vehicles_used) == (1, 2)
    assert two.units_loaded == 2 * one.units_loaded == 100
    assert two.mass_kg == pytest.approx(2 * one.mass_kg)
    assert two.volume_share == pytest.approx(one.volume_share)
    assert two.floor_share == pytest.approx(one.floor_share)
    assert two.handling_runs == 2 * one.handling_runs
    assert one.remaining_weight_kg == pytest.approx(10000 - 4790)
    assert one.axle_highest_share is not None
    assert 0 < one.axle_highest_share <= 1
    assert one.remaining_volume_cm3 == stored.indicators.remaining_volume_cm3  # type: ignore[union-attr]
    # Without the validator's confirmation for every vehicle, no free-space figure at all.
    unconfirmed = stored.model_copy(update={"indicators": None})
    assert variant_figures([stored, unconfirmed], []).remaining_volume_cm3 is None
    left = [
        LeftOverOut(line_id="A", designation="Crate", priority=Priority.MANDATORY, pieces=3),
        LeftOverOut(line_id="B", designation="Box", priority=Priority.OPTIONAL, pieces=2),
    ]
    with_left = variant_figures([stored], left)
    assert (with_left.units_total, with_left.mandatory_left) == (55, 3)


@pytest.mark.req("RE-01", "TE-02", "CA-05")
def test_a_variant_subtracts_a_bulkhead_that_takes_payload(stored: PlanOut) -> None:
    # The stored figures as the API gives them for a bulkhead of 90 kg outside the tare.
    bulkhead = BulkheadFigure(label="B1", mass_kg=90, in_tare=False, payload_kg=90)
    figures = stored.figures.model_copy(update={
        "bulkheads": [bulkhead], "payload_used_kg": stored.figures.mass_kg + 90})  # fmt: skip
    massive = stored.model_copy(update={"figures": figures})
    one = variant_figures([massive], [])
    assert one.mass_kg == pytest.approx(4790)  # the goods only
    assert one.remaining_weight_kg == pytest.approx(10000 - 4790 - 90)
