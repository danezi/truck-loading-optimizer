"""Tests for the requirement marker validation in the root conftest.py."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT_CONFTEST = Path(__file__).resolve().parents[2] / "conftest.py"
MARKER_INI = "[pytest]\nmarkers =\n    req(*ids): requirement IDs\naddopts = -p no:cacheprovider\n"


def _run(pytester: pytest.Pytester, test_source: str) -> pytest.RunResult:
    pytester.makeconftest(
        ROOT_CONFTEST.read_text(encoding="utf-8").replace('pytest_plugins = ["pytester"]', "")
    )
    pytester.makeini(MARKER_INI)
    pytester.makepyfile(test_source)
    return pytester.runpytest_subprocess()


def test_valid_marker_is_accepted(pytester: pytest.Pytester) -> None:
    result = _run(
        pytester,
        'import pytest\n\n@pytest.mark.req("EM-03", "RE-01")\ndef test_ok():\n    pass\n',
    )
    result.assert_outcomes(passed=1)


@pytest.mark.parametrize(
    "args",
    ['"em-03"', '"EM-3"', '"EM03"', "3", ""],
    ids=["lowercase", "one-digit", "no-dash", "not-a-string", "no-id"],
)
def test_invalid_marker_stops_the_run(pytester: pytest.Pytester, args: str) -> None:
    result = _run(
        pytester,
        f"import pytest\n\n@pytest.mark.req({args})\ndef test_bad():\n    pass\n",
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*test_bad*"])
