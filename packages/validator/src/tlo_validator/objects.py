"""Dismantled objects in a plan: safe parts, and every part or none (LI-05, ADR-0066).

An object of a dismantled line is ``line/n``; its parts are the units ``line/n/p/m`` of the
plan. The validator finds them from the plan's own ``dismantled_lines`` and the unit ids,
with no engine code (ADR-0004).

- Parts that weigh less than the object beyond max(1 kg, 2 %) would understate the payload,
  and a part that drops a safety attribute of the object (dangerous goods, temperature range,
  derived tags, moisture sensitivity, fragility, handling restrictions) would lift a hard
  rule: both are errors (``dismantled_parts``, DM-03, SA-05). The "this way up" the object
  declares for its assembled shape is not asked of the parts.
- A partly loaded object is no safety violation, so it is a warning (``partial_object``): the
  customer must not believe the object is complete.
"""

from __future__ import annotations

from math import fsum
from typing import Final

from tlo_domain.article import Article, Fragility
from tlo_domain.compatibility import CompatibilityData, effective_handling, tags_of
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode

__all__ = ["check_objects"]

#: The data-quality tolerance (SA-05): parts may weigh this much less than the object.
_LIGHTER_KG: Final = 1.0
_LIGHTER_SHARE: Final = 0.02

#: Unknown fragility counts as high (DM-03).
_RANK: Final[dict[Fragility | None, int]] = {
    Fragility.NONE: 0,
    Fragility.LOW: 1,
    Fragility.MEDIUM: 2,
    Fragility.HIGH: 3,
    None: 3,
}


def _dropped(part: Article, whole: Article, data: CompatibilityData) -> list[str]:
    """The safety attributes of ``whole`` that ``part`` does not keep."""
    lost = []
    p, w = part.contents, whole.contents
    if whole.dangerous_goods is not None and part.dangerous_goods != whole.dangerous_goods:
        lost.append("dangerous goods")
    low_ok = w.temperature_min_c is None or (
        p.temperature_min_c is not None and p.temperature_min_c >= w.temperature_min_c
    )
    high_ok = w.temperature_max_c is None or (
        p.temperature_max_c is not None and p.temperature_max_c <= w.temperature_max_c
    )
    if not (low_ok and high_ok):
        lost.append("temperature range")
    missing = sorted(t.value for t in set(tags_of(whole)) - set(tags_of(part)))
    if missing:
        lost.append("tags " + ", ".join(missing))
    if w.moisture_sensitive and not p.moisture_sensitive:
        lost.append("moisture sensitivity")
    if _RANK[p.fragility] < _RANK[w.fragility]:
        lost.append("fragility")
    whole_rules = effective_handling(
        whole.model_copy(
            update={"orientation": whole.orientation.model_copy(update={"this_side_up": False})}
        ),
        data,
    )
    part_rules = effective_handling(part, data).handling.model_dump()
    rules = sorted(name for name, on in whole_rules.handling.model_dump().items()
                   if on and not part_rules[name])  # fmt: skip
    if rules:
        lost.append("handling " + ", ".join(rules))
    return lost


def _check_parts(plan: LoadPlan, data: CompatibilityData) -> list[Violation]:
    found = []
    for line in plan.load_list.lines:
        if line.id not in plan.dismantled_lines or line.dismantled_parts is None:
            continue
        whole = line.article
        parts_kg = fsum(p.article.gross_mass_kg * p.quantity for p in line.dismantled_parts)
        floor = whole.gross_mass_kg - max(_LIGHTER_KG, _LIGHTER_SHARE * whole.gross_mass_kg)
        problems = []
        if parts_kg < floor:
            problems.append(f"its parts weigh {parts_kg:g} kg, the object "
                            f"{whole.gross_mass_kg:g} kg (SA-05)")  # fmt: skip
        for part in line.dismantled_parts:
            lost = _dropped(part.article, whole, data)
            if lost:
                problems.append(f"part {part.article.designation} drops "
                                f"{'; '.join(lost)} (DM-03)")  # fmt: skip
        if problems:
            found.append(Violation(
                code=ViolationCode.DISMANTLED_PARTS, severity=Severity.ERROR,
                message=f"line {line.id} must not travel taken apart: {'; '.join(problems)}",
                line_ids=(line.id,),
            ))  # fmt: skip
    return found


def check_objects(plan: LoadPlan, compatibility: CompatibilityData) -> list[Violation]:
    """Check the dismantled objects of a plan (LI-05, DM-03, SA-05).

    Args:
        plan: The plan.
        compatibility: Content compatibility data (handling defaults of the categories).

    Returns:
        A ``dismantled_parts`` error per dismantled line whose parts are too light or drop a
        safety attribute of the object, then one ``partial_object`` warning per object with
        some parts placed and some not, in object order, naming the parts left behind.

    Example:
        >>> # see packages/validator/tests/test_objects.py
    """
    dismantled = set(plan.dismantled_lines)
    placed = {p.unit_id for p in plan.placements}
    parts: dict[str, list[str]] = {}
    for unit_id in [*(p.unit_id for p in plan.placements), *(u.unit_id for u in plan.unplaced)]:
        pieces = unit_id.split("/")
        if pieces[0] in dismantled and len(pieces) == 4:
            parts.setdefault("/".join(pieces[:2]), []).append(unit_id)
    found = _check_parts(plan, compatibility)
    for key in sorted(parts):
        missing = sorted(u for u in parts[key] if u not in placed)
        if missing and len(missing) < len(parts[key]):
            found.append(Violation(
                code=ViolationCode.PARTIAL_OBJECT, severity=Severity.WARNING,
                message=f"object {key} travels incomplete: {', '.join(missing)} not loaded; "
                        "load every part or none (LI-05)",
                unit_ids=tuple(sorted(parts[key])),
            ))  # fmt: skip
    return found
