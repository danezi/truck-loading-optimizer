"""Golden scenarios replayed on every build (plan step P1.20; QL-01, OP-04).

Each reference case in this directory is planned again and compared with the metrics accepted
in ``expected.json``: a validator error, a new violation, a lower fill rate or fewer loaded
units fails the build. Accept an improvement with ``make golden``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "scenarios"))
import golden

EXPECTED: dict[str, dict[str, Any]] = json.loads(
    (golden.SCENARIO_DIR / golden.EXPECTED_FILE).read_text(encoding="utf-8")
)
PATHS = golden.scenario_paths()

#: The kinds of loads the plan step asks for (P1.20 deliverables).
REQUIRED = {"van-parcels", "truck-7t5-mixed", "semi-trailer-pallets", "mixed-adr", "multi-stop",
            "removal"}  # fmt: skip


def test_every_required_kind_of_load_has_a_scenario_and_accepted_metrics() -> None:
    names = {p.stem for p in PATHS}
    assert names >= REQUIRED
    assert names == set(EXPECTED)


@pytest.mark.req("QL-01", "OP-04")
@pytest.mark.parametrize("path", PATHS, ids=[p.stem for p in PATHS])
def test_a_golden_scenario_does_not_regress(path: Path) -> None:
    scenario = golden.load_scenario(path)
    actual = golden.metrics(golden.run(scenario), scenario.rules)
    regressions, _ = golden.compare(EXPECTED[scenario.name], actual)
    assert regressions == [], f"{scenario.name}: {regressions}"
