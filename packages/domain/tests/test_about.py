"""Tests for the domain skeleton module."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tlo_domain import PROJECT_NAME, UNITS, describe


def test_internal_units_are_cm_kg_n() -> None:
    assert dict(UNITS) == {"length": "cm", "mass": "kg", "force": "N"}


def test_describe_names_project_component_and_units() -> None:
    assert describe("engine") == "Truck Loading Optimizer engine (units: cm, kg, N)"


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_describe_rejects_blank_component(blank: str) -> None:
    with pytest.raises(ValueError, match="blank"):
        describe(blank)


@given(st.text(min_size=1).filter(lambda s: s.strip()))
def test_describe_always_contains_project_and_stripped_name(name: str) -> None:
    text = describe(name)
    assert text.startswith(PROJECT_NAME)
    assert name.strip() in text
