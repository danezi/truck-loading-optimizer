"""With the lashing mode off, plans keep their bytes (plan step P2.89, ADR-0080 section 6).

The fixture ``mode_off_hashes.json`` holds the SHA-256 of the serialised plan of every golden
scenario built with the mode off and of 200 seeded random instances (vehicles with lashing
points, the mode off). It was recorded from the engine before the strap slots of ADR-0080, so
any change the slot code makes to a plan of the mode off fails here.

The instances come from :func:`_instance`, a generator seeded with ``random.Random(i)``, not
from Hypothesis: Hypothesis also draws from the literal constants of the modules loaded, so
its examples change with the tests collected in the same run. The digests also depend on
``ENGINE_VERSION`` (in the provenance): a version bump records them again.

Record it again only in a pull request that changes mode-off plans on purpose, and say why:
``UPDATE_MODE_OFF=1 uv run pytest packages/engine/tests/test_mode_off_bytes.py``.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from pathlib import Path
from typing import Any

import pytest
from engine_scenarios import box, build
from test_construct import VARIANTS
from test_strapping import railed
from tlo_domain.plan import LoadPlan

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "scenarios"))
import golden

FIXTURE = Path(__file__).with_name("mode_off_hashes.json")

#: The seeded instances, the same every run.
INSTANCES = 200

_CATEGORIES = ("general", "food", "chemical", "textile", "glass", "furniture", "liquid")
_PACKAGING = ("none", "single_wall_carton", "double_wall_carton", "wooden_crate", "unknown")


def _digest(plan: LoadPlan) -> str:
    return hashlib.sha256(plan.to_json().encode("utf-8")).hexdigest()


def _scenarios() -> dict[str, str]:
    """The digest of every golden scenario that has the mode off, by name."""
    found = {}
    for path in golden.scenario_paths():
        scenario = golden.load_scenario(path)
        if not scenario.load_list.lashing_mode():
            found[scenario.name] = _digest(golden.run(scenario))
    return found


def _article(rng: random.Random) -> dict[str, Any]:
    """A random box-shaped article, like the ``articles`` strategy of ``test_construct``."""
    size = (rng.randint(20, 160), rng.randint(20, 120), rng.randint(10, 200))
    mass = rng.randint(1, 400)
    extra: dict[str, Any] = {"packaging": {"type": rng.choice(_PACKAGING)}}
    if rng.random() < 0.5:
        extra["stacking"] = {"max_levels": rng.randint(1, 4)}
        if extra["stacking"]["max_levels"] > 1 and rng.random() < 0.5:
            extra["stacking"]["max_load_on_top_kg"] = rng.randint(1, 800)
    if rng.random() < 0.2:
        extra["mass_source"] = "estimated"
        extra["mass_low_kg"] = max(1, mass // 2)
    if rng.random() < 0.3:
        extra["orientation"] = {"this_side_up": True}
    if rng.random() < 0.5:
        extra["underside_material"] = rng.choice(("wood", "plastic", "steel"))
    return box(size, mass, (rng.choice(_CATEGORIES),), **extra)


def _instance(index: int) -> tuple[list[dict[str, Any]], dict[str, Any], int,
                                   dict[str, Any] | None, int]:  # fmt: skip
    """The ``index``-th instance: lines, vehicle with lashing points, stops, tractor, seed."""
    rng = random.Random(index)  # noqa: S311 - reproducible test data, not security
    stops = rng.randint(0, 3)
    lines = []
    for _ in range(rng.randint(1, 8)):
        line: dict[str, Any] = {
            "article": _article(rng),
            "quantity": rng.randint(1, 6),
            "priority": rng.choice(("mandatory", "desired", "optional")),
        }
        if stops:
            line["stop_id"] = f"S{rng.randint(1, stops)}"
        lines.append(line)
    vehicle, tractor = rng.choice(VARIANTS)
    return lines, railed(vehicle, rng.choice((10, 20, 40))), stops, tractor, rng.randint(0, 2**31)


def _instances() -> list[str]:
    """The digests of the seeded instances, in order."""
    found = []
    for index in range(INSTANCES):
        lines, data, stops, tractor, seed = _instance(index)
        found.append(_digest(build(lines, data, stops, seed, tractor)))
    return found


@pytest.mark.req("AR-04")
@pytest.mark.req("OP-05")
def test_plans_with_the_mode_off_keep_their_bytes() -> None:
    actual = {"scenarios": _scenarios(), "instances": _instances()}
    if os.environ.get("UPDATE_MODE_OFF"):
        FIXTURE.write_text(json.dumps(actual, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert actual["scenarios"] == expected["scenarios"]
    assert len(actual["instances"]) == INSTANCES
    changed = [i for i, (a, b) in enumerate(zip(actual["instances"], expected["instances"],
                                                strict=True)) if a != b]  # fmt: skip
    assert changed == [], f"mode-off plans changed for instances {changed[:10]}"
