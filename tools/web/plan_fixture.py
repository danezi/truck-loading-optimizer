"""A real plan for the tests and stories of the web app (plan step P1.37).

The screens are tested with what the API answers, not with invented figures: the distribution
round of the design samples is planned by the engine, checked by the independent validator and
written as the API's plan answer to ``apps/web/src/test/fixtures/plan.json``. The customers,
places and goods are made up.

For the free-space screen (P1.43) the same pipeline writes ``fill.json``: the free spaces the
validator confirms, the checked places for one more piece of the smallest article on board, and
the new plan with that piece at the first place, checked again. Nothing in it is invented.

For the movable bulkheads (P2.76) it writes ``reefer.json``: the golden scenario
``multi-temperature-declared`` (a reefer semi-trailer with a frozen and a chilled compartment)
planned and checked the same way, with the step at which the loader sets the bulkhead.

Run ``uv run python tools/web/plan_fixture.py``, then ``make format``; a test fails when the file
is out of date.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "design"))

import sample_plans  # noqa: E402  (tools are scripts, not a package)
from tlo_api.control import final_indicators, free_spaces  # noqa: E402
from tlo_api.figures import plan_figures  # noqa: E402
from tlo_api.instructions import loading_instructions  # noqa: E402
from tlo_api.planning import Planner, check, rules_for, with_rule_sets  # noqa: E402
from tlo_api.plans import PlanOut, SuggestionsOut, suggestion_out, validated_with  # noqa: E402
from tlo_domain.load_list import LoadLine, LoadList  # noqa: E402
from tlo_domain.plan import LoadPlan, UnplacedUnit  # noqa: E402
from tlo_domain.vehicle import Tractor, Vehicle  # noqa: E402
from tlo_engine import EngineParameters  # noqa: E402

OUTPUT = ROOT / "apps" / "web" / "src" / "test" / "fixtures" / "plan.json"
FILL_OUTPUT = OUTPUT.with_name("fill.json")
#: A fixed identifier: the fixture must not change from run to run.
PLAN_ID = uuid.UUID("00000000-0000-4000-8000-000000000118")
#: The plan with one more piece, as the API would store it.
ADDED_ID = uuid.UUID("00000000-0000-4000-8000-000000000119")
#: The reefer plan with a movable bulkhead (P2.76), and the golden scenario it comes from.
REEFER_OUTPUT = OUTPUT.with_name("reefer.json")
REEFER_ID = uuid.UUID("00000000-0000-4000-8000-000000000120")
REEFER_SCENARIO = ROOT / "tests" / "scenarios" / "multi-temperature-declared.json"
#: Places asked for, as the web app does (``MAX_PLACES`` in ``features/plan/fill.ts``).
PLACES = 3


def answer(plan: LoadPlan) -> PlanOut:
    """The API's answer for a plan, checked again by the validator.

    Args:
        plan: The plan, as the engine made it or as the fixture holds it.

    Returns:
        What ``GET /v1/plans/{plan_id}`` answers for it.
    """
    names = _names()
    checked = check(with_rule_sets(plan, names), rules_for(names))
    return PlanOut(id=PLAN_ID, status=checked.status, plan=checked.plan,
                   figures=plan_figures(checked), validation=list(checked.findings),
                   instructions=loading_instructions(checked),
                   indicators=final_indicators(checked))  # fmt: skip


def _names() -> tuple[str, ...]:
    return tuple(sorted(sample_plans.RULE_SETS))


def _volume(line: LoadLine) -> float:
    size = line.article.shape.bounding_box()
    return size.length_cm * size.width_cm * size.height_cm


def _one_more(plan: LoadPlan) -> LoadLine:
    """One more piece of the smallest article on board, with the id the web app gives it."""
    loaded = {p.unit_id.split("/")[0] for p in plan.placements}
    lines = [line for line in plan.load_list.lines if line.id in loaded]
    line = min(lines, key=lambda line: (_volume(line), line.id))
    return line.model_copy(update={"id": f"{line.id}.more-1", "quantity": 1,
                                   "dismantled_parts": None})  # fmt: skip


def fill(plan: LoadPlan) -> dict[str, object]:
    """Free spaces, checked places and the plan with one more piece (P1.43, RP-01).

    Args:
        plan: The plan of the fixture.

    Returns:
        ``free_spaces`` (``GET /plans/{id}/free-spaces``), ``line_id`` of the article, ``item``
        (what the web app sends), ``suggestions`` (``POST .../suggestions``) and ``added``
        (``POST .../items`` with rank 1).

    Raises:
        SystemExit: If the round has no free space, no checked place or no valid result: the
            fixture must show the whole flow.
    """
    names = _names()
    rules = rules_for(names)
    checked = check(with_rule_sets(plan, names), rules)
    spaces = free_spaces(checked)
    if spaces is None or not spaces.spaces:
        raise SystemExit("fill fixture: no confirmed free space")
    item = _one_more(plan)
    planner = Planner()
    found = planner.suggest(plan, item, rules, PLACES)
    if isinstance(found, UnplacedUnit) or not found:
        raise SystemExit("fill fixture: no place for one more piece")
    kept = [s for s in found if validated_with(planner, plan, item, s, names) is not None]
    if not kept:
        raise SystemExit("fill fixture: every place was refused")
    suggestions = SuggestionsOut(suggestions=[suggestion_out(s) for s in kept], reason=None,
                                 refused=len(found) - len(kept))  # fmt: skip
    # The API's add path: the suggestion of the chosen rank, re-checked as POST /items does.
    added = validated_with(
        planner, with_rule_sets(plan, names), item, found[kept[0].rank - 1], names
    )
    if added is None:
        raise SystemExit("fill fixture: the first kept place does not hold")
    out = PlanOut(id=ADDED_ID, status=added.status, plan=added.plan,
                  figures=plan_figures(added), validation=list(added.findings),
                  instructions=loading_instructions(added),
                  indicators=final_indicators(added))  # fmt: skip
    return {
        "free_spaces": spaces.model_dump(mode="json"),
        "line_id": item.id.removesuffix(".more-1"),
        "item": {"line": item.model_dump(mode="json")},
        "suggestions": suggestions.model_dump(mode="json"),
        "added": out.model_dump(mode="json"),
    }


def reefer() -> PlanOut:
    """The reefer scenario planned, checked and answered as the API does (P2.76, TE-02).

    Returns:
        What ``GET /v1/plans/{plan_id}`` answers for it.

    Raises:
        SystemExit: If the plan is not validated or sets no bulkhead before a step: the fixture
            must show the bulkhead step.
    """
    data = json.loads(REEFER_SCENARIO.read_text(encoding="utf-8"))
    names = tuple(sorted(data["rule_sets"]))
    rules = rules_for(names)
    plan = Planner().build(LoadList.model_validate(data["load_list"]),
                           Vehicle.model_validate(data["vehicle"]), rules, seed=data["seed"],
                           tractor=Tractor.model_validate(data["tractor"]),
                           parameters=EngineParameters(), name="Reefer 7")  # fmt: skip
    checked = check(with_rule_sets(plan, names), rules)
    out = PlanOut(id=REEFER_ID, status=checked.status, plan=checked.plan,
                  figures=plan_figures(checked), validation=list(checked.findings),
                  instructions=loading_instructions(checked),
                  indicators=final_indicators(checked))  # fmt: skip
    if out.instructions is None or not any(b.before_step for b in out.instructions.bulkheads):
        raise SystemExit("reefer fixture: no bulkhead step")
    return out


def main() -> int:
    """Plan the round and write the fixture."""
    plan, _ = sample_plans._plan("round", sample_plans.ROUND)
    out = answer(plan.model_copy(update={"name": "Tour 118"}))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(out.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{OUTPUT.relative_to(ROOT)}: {out.status}, {out.figures.model_dump()}")
    filled = fill(out.plan)
    FILL_OUTPUT.write_text(
        json.dumps(filled, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{FILL_OUTPUT.relative_to(ROOT)}: one more {filled['line_id']}")
    cooled = reefer()
    REEFER_OUTPUT.write_text(cooled.model_dump_json(indent=2) + "\n", encoding="utf-8",
                             newline="\n")  # fmt: skip
    print(
        f"{REEFER_OUTPUT.relative_to(ROOT)}: {cooled.status}, {cooled.plan.bulkhead_positions_cm}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
