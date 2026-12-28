"""Ergonomic placing height (ST-04, ADR-0060): a soft rule, warnings only.

The validator's own check, from the geometry of the plan and the rule set (ADR-0004).

- **Hand height.** A unit is placed with the hands at about half its placed height above its
  bottom: ``H = z_bottom + h / 2``, in cm from the cargo floor (the vertical location of the
  NIOSH lifting equation and ISO 11228-1; secondary source). The worker stands in the cargo
  space or on a dock level with it; loading from the ground comes with the loading mode (ST-05).
- **Limits.** The high end of the unit's mass picks a fixed band, inclusive at the top: up to
  5, 10, 15 kg and up to ``manual_handling_max_kg``; each band has its highest hand height in
  the rule set (``ergonomics``). A hand height above it is an ``ergonomic_height`` warning, one
  per band with every unit concerned and the highest hand height.
- **Which units.** Boxes, bags (not big bags), cylinders and long goods: units placed by hand.
  Pallets, IBCs, roll cages, machines and big bags are moved with equipment. A unit of a manual
  kind above ``manual_handling_max_kg`` gets one ``ergonomic_height`` warning: handling aids,
  equipment or a team lift. Above twice that mass (more than two people can lift) a unit is
  moved with equipment too and not checked (project assumption, ADR-0060).
- **Missing limits.** No default value (DM-03): units whose limit is missing are listed in one
  ``ergonomics_not_checked`` warning. Without ``manual_handling_max_kg`` the bands up to 15 kg
  are still checked; heavier units are not, since the last band ends at that mass.

The thresholds belong to a customer or site rule set, never to a person; no data about
individual workers is used (GDPR, AI Act Annex III, IA-02). Never an error: specification §6.2
lists the placing height among the soft constraints.
"""

from __future__ import annotations

from typing import Final

from tlo_domain.article import Article, BagShape, BoxShape, CylinderShape, LongGoodsShape
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet, SourcedValue

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import extents

__all__ = ["carried_by_hand", "check_ergonomics", "placed_by_hand"]

#: Mass bands (upper bound in kg, inclusive; ``None`` = the manual maximum) and their fields.
_BANDS: Final = (
    (5.0, "max_hand_height_up_to_5kg_cm"),
    (10.0, "max_hand_height_5_10kg_cm"),
    (15.0, "max_hand_height_10_15kg_cm"),
    (None, "max_hand_height_15_25kg_cm"),
)

#: Above this multiple of the manual reference a unit is moved with equipment: more than a team
#: of two can lift (project assumption, ADR-0060).
_TEAM_LIFT_FACTOR: Final = 2.0

#: Relative margin: a hand height equal to the limit passes (rounding only).
_RELATIVE_TOLERANCE: Final = 1e-9


def placed_by_hand(article: Article) -> bool:
    """True for kinds of units placed by hand; the others are moved with equipment (ADR-0060).

    Also decides the height of the rear way in and out of a unit (ADR-0061).
    """
    shape = article.shape
    if isinstance(shape, BagShape):
        return not shape.big_bag
    return isinstance(shape, BoxShape | CylinderShape | LongGoodsShape)


#: Without the manual handling reference only the light bands are known (DM-03, ADR-0060).
_KNOWN_LIGHT_KG: Final = 15.0


def carried_by_hand(article: Article, rules: RuleSet | None) -> bool:
    """True for a unit people carry in: a manual kind light enough for a team of two.

    Above twice ``manual_handling_max_kg`` a unit is moved with equipment, as in ADR-0060;
    without the reference (or without a rule set) only units up to 15 kg count as carried
    (conservative, DM-03). Decides the height of the rear way in and out (ADR-0061).
    """
    if not placed_by_hand(article):
        return False
    reference = rules.ergonomics.manual_handling_max_kg if rules is not None else None
    limit = reference.value * _TEAM_LIFT_FACTOR if reference is not None else _KNOWN_LIGHT_KG
    return article.mass_band_kg[1] <= limit


def _band(mass_kg: float) -> int:
    """Index of the band of a mass (inclusive upper bounds)."""
    for index, (upper, _) in enumerate(_BANDS):
        if upper is None or mass_kg <= upper:
            return index
    raise AssertionError("the last band has no upper bound")  # pragma: no cover


def _warning(code: ViolationCode, message: str, unit_ids: list[str], **values: object
             ) -> Violation:  # fmt: skip
    data = {"code": code, "severity": Severity.WARNING, "message": message,
            "unit_ids": tuple(unit_ids)}  # fmt: skip
    return Violation.model_validate({**data, **values})


@with_compartments
def check_ergonomics(plan: LoadPlan, rules: RuleSet) -> tuple[Violation, ...]:
    """Placing heights of the units placed by hand against the rule set (ST-04, ADR-0060).

    Args:
        plan: The plan to check; heights come from its geometry.
        rules: The combined rule set; its ``ergonomics`` section gives the limits.

    Returns:
        Warnings only: ``ergonomic_height`` per mass band (lightest first), then for units above
        the manual maximum, then one ``ergonomics_not_checked`` for units without a limit.

    Example:
        An 8 kg carton 30 cm high placed at 136 cm has its hands at 151 cm: above the default
        150 cm of the 5 to 10 kg band, a warning.
    """
    limits = rules.ergonomics
    manual_max: SourcedValue | None = limits.manual_handling_max_kg
    over: dict[int, list[tuple[str, float]]] = {}
    heavy: list[str] = []
    unchecked: list[str] = []
    for box in sorted(extents(plan), key=lambda b: b.label):
        article = plan.unit(box.label).article
        if not placed_by_hand(article):
            continue
        mass_kg = article.mass_band_kg[1]
        band = _band(mass_kg)
        if manual_max is None and _BANDS[band][0] is None:
            unchecked.append(box.label)
            continue
        if manual_max is not None and mass_kg > manual_max.value * _TEAM_LIFT_FACTOR:
            continue
        if manual_max is not None and mass_kg > manual_max.value:
            heavy.append(box.label)
            continue
        limit: SourcedValue | None = getattr(limits, _BANDS[band][1])
        if limit is None:
            unchecked.append(box.label)
            continue
        hand_cm = box.low[2] + (box.high[2] - box.low[2]) / 2
        if hand_cm > limit.value * (1 + _RELATIVE_TOLERANCE):
            over.setdefault(band, []).append((box.label, hand_cm))
    found = []
    for band in sorted(over):
        units = over[band]
        limit_cm = getattr(limits, _BANDS[band][1]).value
        highest = max(hand for _, hand in units)
        upper = _BANDS[band][0]
        span = f"up to {upper:g} kg" if upper is not None else "up to the manual maximum"
        found.append(_warning(
            ViolationCode.ERGONOMIC_HEIGHT,
            f"units {span} placed with the hands above {limit_cm:g} cm from the cargo floor "
            f"(highest {highest:.0f} cm): place them lower or use a step or a platform (ST-04)",
            [label for label, _ in units], measured=highest, limit=limit_cm,
            unit_of_measure="cm"))  # fmt: skip
    if heavy and manual_max is not None:
        found.append(_warning(
            ViolationCode.ERGONOMIC_HEIGHT,
            f"units above the manual handling reference of {manual_max.value:g} kg: move them "
            "with handling aids or equipment, or as a team lift, and place them low (ST-04)",
            heavy, limit=manual_max.value, unit_of_measure="kg"))  # fmt: skip
    if unchecked:
        found.append(_warning(
            ViolationCode.ERGONOMICS_NOT_CHECKED,
            "placing heights not checked: the rule set has no ergonomic limit for these units "
            "(ST-04)", unchecked))  # fmt: skip
    return tuple(found)
