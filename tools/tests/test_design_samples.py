"""The sample plans of the visual directions (tools/design/sample_plans.py, plan step P1.36)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def samples() -> ModuleType:
    """The script as a module (tools are scripts, not a package)."""
    spec = importlib.util.spec_from_file_location(
        "sample_plans", ROOT / "tools" / "design" / "sample_plans.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["round", "move"])
def test_sample_is_complete_and_reproducible(samples: ModuleType, name: str) -> None:
    """Both loads are planned completely, without validator errors, and twice the same."""
    sample = {"round": samples.ROUND, "move": samples.MOVE}[name]
    first = samples.plan_sample(name, sample)  # raises on an unplaced unit or a validator error
    expected = sum(line["quantity"] for line in sample["load_list"]["lines"])
    assert len(first["units"]) == expected
    assert [unit["rank"] for unit in first["units"]] == list(range(1, expected + 1))
    assert first == samples.plan_sample(name, sample)


def test_texts_on_the_screens_match_the_data() -> None:
    """The mock-ups describe these placements in words; the committed data must agree."""
    data = ROOT / "apps" / "web" / "design" / "data"
    round_, move = (
        json.loads((data / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("round", "move")
    )
    units = round_["units"]
    # "On the floor, against the left wall, 230 cm from the front wall", for stop 2.
    assert (units[16]["position_cm"], units[16]["stop"]) == ([230, 0, 0], "S2")
    assert {unit["stop"] for unit in units[:16]} == {"S3"}  # "Freiburg is done"
    assert {unit["stop"] for unit in units[31:]} == {"S1"}  # "Kehl comes last"
    # "Space left at the doors": on the floor and up to the rear opening.
    space = round_["free_spaces"][4]
    assert space["floor"] == "floor"
    assert space["box"]["origin"]["x_cm"] + space["box"]["size"]["length_cm"] == 720
    # Mattress: "flat on the floor, against the right wall, behind the chest of drawers".
    chest, mattress = move["units"][3], move["units"][4]
    assert (chest["line"], mattress["line"]) == ("CHEST", "MATT")
    assert mattress["position_cm"][2] == 0
    assert mattress["position_cm"][1] + mattress["size_cm"][1] == 175
    assert mattress["position_cm"][0] == chest["position_cm"][0] + chest["size_cm"][0]


def test_every_picture_is_shown_once() -> None:
    """The design page shows each rendered picture exactly once, and no missing one."""
    folder = ROOT / "docs" / "design"
    shown = re.findall(r"\]\(([\w-]+\.webp)\)", (folder / "index.md").read_text(encoding="utf-8"))
    assert sorted(shown) == sorted(path.name for path in folder.glob("*.webp"))
    assert len(shown) == 19
