"""A real plan for the tests and stories of the web app (plan step P1.37).

The screens are tested with what the API answers, not with invented figures: the distribution
round of the design samples is planned by the engine, checked by the independent validator and
written as the API's plan answer to ``apps/web/src/test/fixtures/plan.json``. The customers,
places and goods are made up.

Run ``uv run python tools/web/plan_fixture.py``, then ``make format``; a test fails when the file
is out of date.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "design"))

import sample_plans  # noqa: E402  (tools are scripts, not a package)
from tlo_api.control import final_indicators  # noqa: E402
from tlo_api.figures import plan_figures  # noqa: E402
from tlo_api.instructions import loading_instructions  # noqa: E402
from tlo_api.planning import check, rules_for, with_rule_sets  # noqa: E402
from tlo_api.plans import PlanOut  # noqa: E402
from tlo_domain.plan import LoadPlan  # noqa: E402

OUTPUT = ROOT / "apps" / "web" / "src" / "test" / "fixtures" / "plan.json"
#: A fixed identifier: the fixture must not change from run to run.
PLAN_ID = uuid.UUID("00000000-0000-4000-8000-000000000118")


def answer(plan: LoadPlan) -> PlanOut:
    """The API's answer for a plan, checked again by the validator.

    Args:
        plan: The plan, as the engine made it or as the fixture holds it.

    Returns:
        What ``GET /v1/plans/{plan_id}`` answers for it.
    """
    names = tuple(sorted(sample_plans.RULE_SETS))
    checked = check(with_rule_sets(plan, names), rules_for(names))
    return PlanOut(id=PLAN_ID, status=checked.status, plan=checked.plan,
                   figures=plan_figures(checked), validation=list(checked.findings),
                   instructions=loading_instructions(checked),
                   indicators=final_indicators(checked))  # fmt: skip


def main() -> int:
    """Plan the round and write the fixture."""
    plan, _ = sample_plans._plan("round", sample_plans.ROUND)
    out = answer(plan.model_copy(update={"name": "Tour 118"}))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(out.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{OUTPUT.relative_to(ROOT)}: {out.status}, {out.figures.model_dump()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
