"""Tests for the engine skeleton module."""

from tlo_engine import component_name


def test_component_name_mentions_the_engine() -> None:
    assert component_name() == "Truck Loading Optimizer engine (units: cm, kg, N)"
