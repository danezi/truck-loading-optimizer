"""Tests for the web app's rental fixture (plan step P1.45).

``apps/web/src/test/fixtures/rental.json`` holds what the API answers when a removal is asked
which rental vehicle takes it: the mobile rental flow is tested with it, so it must stay what the
API would answer today, and show the cases the flow explains.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from tlo_api.planning import PlanStatus
from tlo_api.plans import PlanOut, RentalOut

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "web"))
import rental_fixture  # noqa: E402

UPDATE = "run: uv run python tools/web/rental_fixture.py, make format"


@pytest.fixture(scope="module")
def written() -> dict[str, object]:
    """The committed fixture as data."""
    data: dict[str, object] = json.loads(rental_fixture.OUTPUT.read_text(encoding="utf-8"))
    return data


@pytest.mark.req("LO-02", "LO-05")
def test_the_rental_fixture_is_what_the_api_answers(written: dict[str, object]) -> None:
    # Compared as data: prettier lays the file out.
    assert json.loads(json.dumps(rental_fixture.build())) == written, UPDATE


@pytest.mark.req("LO-02", "LO-05")
def test_the_fixture_has_a_licence_warning_and_two_trips(written: dict[str, object]) -> None:
    rental = RentalOut.model_validate(written["rental"])
    assert rental.recommended is not None
    assert rental.recommended.licence_warning
    assert rental.two_trips is not None
    assert len(rental.two_trips.plans) == 2
    # Every plan passed the validator; the first trip leaves the second trip's units out.
    assert PlanStatus.REFUSED not in {p.status for p in rental.two_trips.plans}
    assert rental.two_trips.plans[0].status is PlanStatus.INCOMPLETE
    assert rental.recommended.plans[0].status is PlanStatus.VALIDATED
    stored = PlanOut.model_validate(written["plan"])
    # The step-by-step screen shows the recommended plan, no other.
    assert stored.status is PlanStatus.VALIDATED
    assert stored.plan.placements == rental.recommended.plans[0].plan.placements


#: The first trip's fill rate before the loading-access rules of P2.35 (plan step P2.74).
FILL_BEFORE_ACCESS_RULES = 0.2900107411385607


@pytest.mark.req("ST-03", "ST-05", "ST-04")
def test_the_hand_reach_model_restores_the_fill_rate_before_the_access_rules(
    written: dict[str, object],
) -> None:
    # Acceptance of P2.74 (ADR-0068): the reach model and the loading sequence load the first
    # rental trip at least as full as before P2.35, and no plan has a loading-access error.
    rental = RentalOut.model_validate(written["rental"])
    assert rental.two_trips is not None
    assert rental.two_trips.fill_rates[0] >= FILL_BEFORE_ACCESS_RULES - 1e-9
    assert '"loading_access"' not in json.dumps(written)
