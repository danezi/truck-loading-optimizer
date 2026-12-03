"""Repository-wide pytest configuration.

Validates the traceability marker (CLAUDE.md section 7): ``@pytest.mark.req("EM-03")`` must
name at least one requirement ID in the specification format ``XX-NN``. A malformed marker would
silently drop a test from the traceability matrix, so it stops the test run instead.
"""

from __future__ import annotations

import re

import pytest
from hypothesis import settings

# Property tests must not depend on the speed of the machine: no per-example deadline, so that a
# busy laptop or CI runner never turns a correct test red (OP-05, reproducible results).
settings.register_profile("tlo", deadline=None)
settings.load_profile("tlo")

# pytester lets tests run pytest on generated files (used to test this conftest).
pytest_plugins = ["pytester"]

REQ_ID_PATTERN = re.compile(r"^[A-Z]{2}-\d{2}$")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Reject ``req`` markers without IDs or with IDs that are not of the form ``XX-NN``."""
    errors: list[str] = []
    for item in items:
        for marker in item.iter_markers(name="req"):
            if not marker.args:
                errors.append(f"{item.nodeid}: @pytest.mark.req needs at least one ID")
            bad = [a for a in marker.args if not (isinstance(a, str) and REQ_ID_PATTERN.match(a))]
            if bad:
                errors.append(f"{item.nodeid}: invalid requirement ID(s) {bad!r}, expected XX-NN")
    if errors:
        raise pytest.UsageError("\n".join(errors))
