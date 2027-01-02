"""Edge protectors under the top-over straps (AR-06, ADR-0083).

The validator's own reading (ADR-0004): it derives from its own strap paths
(:func:`tlo_validator.strapping.strap_paths`) which units need an edge protector under which
strap, and compares that with the plan's equipment list. It never reads the listed purpose or
reason to decide.

- **Needed (rule 2).** A unit that strap N touches (a top corner on its path at any shift of the
  placement tolerance, ADR-0081) and that is not a cylinder. A drum has rounded edges; the
  shape alone decides.
- **Purpose (rule 3).** ``packaging`` for cartons, film, no, unknown or other packaging, or
  medium, high or undeclared fragility; ``strap`` otherwise (crates, steel frames). It only
  changes the message: both are errors when missing, since either way the strap's credit is
  lost (the strap sinks in and loses its pretension, or the edge cuts it).
- **Accepted.** A protector on a unit the strap crosses without touching it, on a cylinder, or
  with another purpose: harmless, and the engine reads "touched" leniently.

The result is decision support to be checked by a trained person (AR-07).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from tlo_domain.article import Article, CylinderShape, Fragility, PackagingType
from tlo_domain.plan import (
    EdgePurpose,
    EquipmentKind,
    LoadPlan,
    Severity,
    Violation,
    ViolationCode,
)
from tlo_domain.rules import RuleSet

from tlo_validator.strapping import StrapPath, strap_paths, strap_values

__all__ = ["check_edge_protectors", "edge_purpose", "required_edge_protectors"]

#: Packagings a strap cuts into (ADR-0083 rule 3); ``none`` too: the goods' own surface.
_GIVES_WAY: Final = frozenset({
    PackagingType.SINGLE_WALL_CARTON, PackagingType.DOUBLE_WALL_CARTON,
    PackagingType.TRIPLE_WALL_CARTON, PackagingType.FILM, PackagingType.NONE,
    PackagingType.UNKNOWN, PackagingType.OTHER,
})  # fmt: skip

#: Fragility that the strap's pressure on an edge may break; ``None`` (undeclared) too (DM-03).
_FRAGILE: Final = frozenset({Fragility.MEDIUM, Fragility.HIGH, None})


def edge_purpose(article: Article) -> EdgePurpose | None:
    """Why a unit under a strap needs an edge protector, or ``None`` for a cylinder.

    Requirements: AR-06 (ADR-0083 rules 2 and 3).

    Args:
        article: The unit's article.

    Returns:
        ``PACKAGING`` when the strap could cut into the goods or their packaging, ``STRAP`` when
        a sharp edge could cut the strap, ``None`` for a cylinder (rounded edges).

    Example:
        >>> from tlo_domain.article import BoxShape
        >>> from tlo_domain.geometry import Dimensions
        >>> crate = Article(reference="C", designation="Crate", gross_mass_kg=80,
        ...                 shape=BoxShape(size=Dimensions(length_cm=80, width_cm=60,
        ...                                                height_cm=50)))
        >>> edge_purpose(crate)  # unknown packaging, undeclared fragility
        <EdgePurpose.PACKAGING: 'packaging'>
    """
    if isinstance(article.shape, CylinderShape):
        return None
    if article.packaging.type in _GIVES_WAY or article.contents.fragility in _FRAGILE:
        return EdgePurpose.PACKAGING
    return EdgePurpose.STRAP


def required_edge_protectors(plan: LoadPlan,
                             paths: Sequence[StrapPath]) -> dict[str, set[int]]:  # fmt: skip
    """The straps that need an edge protector on each unit, by unit (ADR-0083 rule 2).

    Args:
        plan: The plan with its straps.
        paths: Its straps as the validator reads them (:func:`strap_paths`).

    Returns:
        For each unit a strap touches and that is not a cylinder, the numbers of those straps.
    """
    articles = {u.id: u.article for u in plan.units()}
    needed: dict[str, set[int]] = {}
    for path in paths:
        for label in path.touched:
            if edge_purpose(articles[label]) is not None:
                needed.setdefault(label, set()).add(path.number)
    return needed


def _violation(code: ViolationCode, message: str, unit_ids: tuple[str, ...] = (), *,
               severity: Severity = Severity.ERROR) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids})  # fmt: skip


def check_edge_protectors(plan: LoadPlan, rules: RuleSet) -> list[Violation]:
    """The plan's edge protectors against the validator's own reading (AR-06, ADR-0083 rule 5).

    Args:
        plan: The plan.
        rules: The rule set (``lashing.*``).

    Returns:
        An ``equipment`` error for each unit a strap touches without a listed protector under
        that strap, and for each protector under a strap that does not cross its unit; one
        ``edge_protector_required`` warning when protectors are needed. Nothing without straps
        or when a strap value is missing (the straps already fail, naming it).
    """
    if not plan.straps:
        return []
    values = strap_values(plan, rules)
    if isinstance(values, str):
        return []
    paths = strap_paths(plan, values)
    articles = {u.id: u.article for u in plan.units()}
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    listed: dict[str, set[int]] = {}
    for item in plan.equipment:
        if item.kind == EquipmentKind.EDGE_PROTECTOR.value:
            listed.setdefault(item.unit_ids[0], set()).update(item.straps)
    found: list[Violation] = []
    needed = required_edge_protectors(plan, paths)
    for label in sorted(needed, key=lambda u: (ranks[u], u)):
        missing = sorted(needed[label] - listed.get(label, set()))
        if not missing:
            continue
        many = len(missing) > 1
        straps = f"strap{'s' if many else ''} {', '.join(map(str, missing))}"
        bear = "bear" if many else "bears"
        harm = ("the strap may cut into its packaging and lose its pretension"
                if edge_purpose(articles[label]) is EdgePurpose.PACKAGING
                else "its sharp edge may cut the strap")  # fmt: skip
        found.append(_violation(
            ViolationCode.EQUIPMENT, f"no edge protector listed where {straps} {bear} on "
            f"{label}: {harm}, and the strap's credit is lost (AR-06)", (label,)))  # fmt: skip
    # Only the straps a protector names are looked up: no set per strap of a large plan.
    named = set().union(*listed.values())
    crossed = {p.number: set(p.crossed) for p in paths if p.number in named}
    for label in sorted(listed, key=lambda u: (ranks[u], u)):
        stray = sorted(n for n in listed[label] if label not in crossed[n])
        if stray:
            found.append(_violation(
                ViolationCode.EQUIPMENT, f"an edge protector is listed on {label} under strap "
                f"{', '.join(map(str, stray))}, which does not cross it: the list does not match "
                "the plan's straps (AR-06)", (label,)))  # fmt: skip
    if needed:
        found.append(_violation(
            ViolationCode.EDGE_PROTECTOR_REQUIRED, "Valid only with edge protectors (edge "
            "angles) on each top edge a strap bears on, as listed: each at least as long as the "
            f"strap is wide plus {values.placement_tolerance_cm:g} cm on each side (the "
            "placement tolerance), lying flat under the strap. Re-tension the straps after the "
            "first kilometres and after each stop (AR-06).",
            severity=Severity.WARNING))  # fmt: skip
    return found
