"""Change the status of one step in ``docs/plan/plan.yaml`` (CLAUDE.md section 5).

Used by ``make step`` and the ``next-step`` and ``update-plan`` skills. The edit is textual and
touches only the three fields of the step, so comments and formatting of the YAML file stay
exactly as they are. Run ``make plan`` afterwards to render the Word plan.

Usage:
    uv run python tools/plan/set_status.py P1.04 in_progress
    uv run python tools/plan/set_status.py P1.04 done --pr 42 [--date 2027-01-15]
    uv run python tools/plan/set_status.py P1.04 todo

Rules: ``done`` needs a pull request number and sets ``completed_on`` (today by default);
``todo`` and ``in_progress`` clear both fields.

Exit codes: 0 ok, 1 invalid request (nothing written), 2 usage or I/O error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections.abc import Sequence
from pathlib import Path

DEFAULT_PLAN = Path(__file__).resolve().parents[2] / "docs" / "plan" / "plan.yaml"
STATUSES = ("todo", "in_progress", "done")
STEP_ID = re.compile(r"^P\d\.\d{2}$")


class PlanEditError(Exception):
    """The requested change is invalid; the plan was not modified."""


def _step_block(text: str, step_id: str) -> tuple[int, int]:
    match = re.search(rf"^  - id: {re.escape(step_id)}\n", text, re.MULTILINE)
    if not match:
        raise PlanEditError(f"step {step_id} not found")
    following = re.search(r"^  - id: ", text[match.end() :], re.MULTILINE)
    end = match.end() + following.start() if following else len(text)
    return match.start(), end


def _set_field(block: str, name: str, value: str) -> str:
    pattern = re.compile(rf"^(    {name}:) .*$", re.MULTILINE)
    if not pattern.search(block):
        raise PlanEditError(f"field {name!r} missing in the step")
    return pattern.sub(lambda m: f"{m.group(1)} {value}", block, count=1)


def set_status(
    text: str, step_id: str, status: str, pr: int | None = None, date: dt.date | None = None
) -> str:
    """Return ``text`` with the status, completion date and PR of ``step_id`` changed.

    Raises:
        PlanEditError: If the step does not exist, the status is unknown, or ``done`` lacks a PR.
    """
    if not STEP_ID.match(step_id):
        raise PlanEditError(f"step ID must look like P1.04, got {step_id!r}")
    if status not in STATUSES:
        raise PlanEditError(f"status must be one of {', '.join(STATUSES)}")
    if status == "done" and (pr is None or pr <= 0):
        raise PlanEditError("a done step needs its pull request number (--pr)")
    start, end = _step_block(text, step_id)
    block = _set_field(text[start:end], "status", status)
    if status == "done":
        block = _set_field(block, "completed_on", (date or dt.date.today()).isoformat())
        block = _set_field(block, "pr", str(pr))
    else:
        block = _set_field(block, "completed_on", "null")
        block = _set_field(block, "pr", "null")
    return text[:start] + block + text[end:]


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Set the status of a plan step.")
    parser.add_argument("step")
    parser.add_argument("status", choices=STATUSES)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--date", type=dt.date.fromisoformat)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    args = parser.parse_args(argv)
    try:
        text = args.plan.read_text(encoding="utf-8")
        updated = set_status(text, args.step, args.status, args.pr, args.date)
        args.plan.write_text(updated, encoding="utf-8", newline="\n")
    except PlanEditError as exc:
        print(f"Plan not changed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"I/O error: {exc}", file=sys.stderr)
        return 2
    print(f"{args.step} -> {args.status}. Run `make plan` to render the Word plan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
