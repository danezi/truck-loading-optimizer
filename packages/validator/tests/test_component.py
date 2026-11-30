"""Tests for the validator skeleton module."""

from tlo_validator import component_name


def test_component_name_mentions_the_validator() -> None:
    assert component_name() == "Truck Loading Optimizer validator (units: cm, kg, N)"
