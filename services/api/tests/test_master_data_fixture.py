"""Tests for the web app's master-data fixture (plan step P1.38).

``apps/web/src/test/fixtures/master-data.json`` holds what the API answers about sample vehicles,
articles and files: the web tests rely on it, so it must stay what the API would answer today.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "web"))
import master_data_fixture  # noqa: E402


@pytest.mark.req("SA-02", "SA-05", "FL-08")
def test_the_web_fixture_is_what_the_api_answers() -> None:
    written = json.loads(master_data_fixture.OUTPUT.read_text(encoding="utf-8"))
    # Compared as data: prettier lays the file out.
    again = json.loads(json.dumps(master_data_fixture.build()))
    assert again == written, "run: uv run python tools/web/master_data_fixture.py, make format"
