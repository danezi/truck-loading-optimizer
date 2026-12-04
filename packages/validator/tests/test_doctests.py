"""Run the examples in the docstrings of tlo_validator, so the documentation cannot drift."""

from __future__ import annotations

import doctest
import importlib
import pkgutil

import pytest
import tlo_validator

MODULES = sorted(m.name for m in pkgutil.iter_modules(tlo_validator.__path__, "tlo_validator."))


@pytest.mark.parametrize("name", MODULES)
def test_docstring_examples(name: str) -> None:
    result = doctest.testmod(importlib.import_module(name), raise_on_error=False)
    assert result.failed == 0
