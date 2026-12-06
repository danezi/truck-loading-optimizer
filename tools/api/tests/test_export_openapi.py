"""Tests for tools/api/export_openapi.py (plan step P1.25, IN-01)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export_openapi as export


@pytest.mark.req("IN-01")
def test_the_committed_schema_and_api_page_are_up_to_date() -> None:
    assert export.main(["--check"]) == 0


@pytest.mark.req("IN-01")
def test_the_page_lists_every_endpoint_of_the_schema() -> None:
    data = export.schema()
    page = export.page(data)
    for path in data["paths"]:
        assert f"`{path}`" in page
    assert export.schema_text(data) == export.schema_text(export.schema())


def test_a_stale_file_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                  capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    monkeypatch.setattr(export, "ROOT", tmp_path)
    monkeypatch.setattr(export, "SCHEMA_PATH", tmp_path / "docs" / "api" / "openapi.json")
    monkeypatch.setattr(export, "PAGE_PATH", tmp_path / "docs" / "api.md")
    assert export.main(["--check"]) == 1
    assert "out of date" in capsys.readouterr().err
    assert export.main([]) == 0
    assert export.main(["--check"]) == 0
