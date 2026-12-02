"""Data quality before calculation: missing, estimated and suspicious data.

Requirements: SA-05, DM-01, DM-02, DM-03.

Real load lists are incomplete: a line without dimensions, a weight nobody knows, a carton of
2 m³ declared at 0.5 kg. This module prepares the data before the engine runs, so that nothing
is guessed silently (CLAUDE.md section 2.5):

- :func:`complete_drafts` turns free-form draft lines (LI-01) into load lines. A line without
  complete dimensions cannot be placed: it is reported and left out of the list (DM-01). A
  missing weight is estimated from the typical density of the content category and the volume,
  and the article is marked ``estimated`` (DM-02).
- :func:`check_load_list` reports suspicious densities (SA-05), estimated data, unknown fragility
  and dismantled forms that weigh much less than the object they replace.
- :func:`conservative_stacking` gives the stacking limits to apply when the shipper declared
  none: limited, never unlimited (DM-03).
- :func:`estimated_data_violations` turns estimated data into ``estimated_data`` warnings on a
  plan (DM-02).

Like the rule sets (ADR-0010), this is data preparation shared by the engine and the validator,
so that both work on the same completed data; the loading rules themselves stay separate
(ADR-0004). The densities and thresholds are project assumptions, flagged as such.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final

from pydantic import Field, Strict

from tlo_domain.article import (
    Article,
    BoxShape,
    ContentCategory,
    Contents,
    DataSource,
    Fragility,
    Stacking,
)
from tlo_domain.base import Count, DomainModel, Label, PositiveCm, PositiveKg
from tlo_domain.geometry import Dimensions
from tlo_domain.load_list import ExpandedUnit, Identifier, LoadLine, LoadList, Priority
from tlo_domain.plan import Severity, Violation, ViolationCode

__all__ = [
    "DENSITY_KG_PER_M3",
    "FINDING_REQUIREMENTS",
    "DraftLine",
    "Finding",
    "FindingCode",
    "FindingSeverity",
    "check_load_list",
    "complete_drafts",
    "conservative_stacking",
    "estimated_data_violations",
]

_CM3_PER_M3 = 1_000_000.0

#: Typical density per content category in kg/m³, used to estimate a missing weight (DM-02).
#: Project assumptions from common freight densities; to be calibrated on the pilot's data.
DENSITY_KG_PER_M3: Final = MappingProxyType(
    {
        ContentCategory.GENERAL: 250.0,
        ContentCategory.GLASS: 600.0,
        ContentCategory.LIQUID: 900.0,
        ContentCategory.ELECTRONICS: 250.0,
        ContentCategory.FOOD: 400.0,
        ContentCategory.ANIMAL_FEED: 600.0,
        ContentCategory.PHARMACEUTICAL: 250.0,
        ContentCategory.CHEMICAL: 900.0,
        ContentCategory.HEAVY_METAL: 2000.0,
        ContentCategory.TEXTILE: 150.0,
        ContentCategory.FURNITURE: 150.0,
    }
)

#: Densities outside this range are suspicious (SA-05): lighter than packed foam, heavier than
#: solid steel. Project assumptions.
_MIN_PLAUSIBLE_KG_PER_M3: Final = 10.0
_MAX_PLAUSIBLE_KG_PER_M3: Final = 8000.0

#: Dismantled parts weighing less than this share of the assembled object are suspicious.
_MIN_DISMANTLED_MASS_SHARE: Final = 0.9

#: Stacking applied when the shipper declared nothing and the fragility is unknown (DM-03):
#: at most one item of any kind on top, carrying at most the item's own mass.
_UNKNOWN_FRAGILITY_MAX_LEVELS: Final = 2


class FindingCode(StrEnum):
    """What a data-quality finding is about."""

    MISSING_DIMENSIONS = "missing_dimensions"
    ESTIMATED_MASS = "estimated_mass"
    ESTIMATED_DIMENSIONS = "estimated_dimensions"
    SUSPICIOUS_DENSITY = "suspicious_density"
    UNKNOWN_FRAGILITY = "unknown_fragility"
    DISMANTLED_PARTS_TOO_LIGHT = "dismantled_parts_too_light"


#: Requirement IDs behind each finding.
FINDING_REQUIREMENTS: Final = MappingProxyType(
    {
        FindingCode.MISSING_DIMENSIONS: ("DM-01", "SA-05"),
        FindingCode.ESTIMATED_MASS: ("DM-02",),
        FindingCode.ESTIMATED_DIMENSIONS: ("DM-01", "DM-02"),
        FindingCode.SUSPICIOUS_DENSITY: ("SA-05",),
        FindingCode.UNKNOWN_FRAGILITY: ("DM-03",),
        FindingCode.DISMANTLED_PARTS_TOO_LIGHT: ("SA-05", "LI-05"),
    }
)


class FindingSeverity(StrEnum):
    """``blocking``: the item cannot be placed until the data are fixed. ``warning``: it can."""

    BLOCKING = "blocking"
    WARNING = "warning"


class Finding(DomainModel):
    """A data-quality finding on one line, shown to the user before the calculation."""

    code: FindingCode
    severity: FindingSeverity
    line_id: Identifier
    message: Annotated[str, Strict(), Field(min_length=1, max_length=1000)]

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """The requirements behind the finding."""
        return FINDING_REQUIREMENTS[self.code]


class DraftLine(DomainModel):
    """A free-form line as typed or imported (LI-01): every measurement may be missing."""

    id: Identifier
    designation: Label
    reference: Label | None = None
    quantity: Annotated[Count, Field(ge=1, le=10_000)] = 1
    length_cm: PositiveCm | None = None
    width_cm: PositiveCm | None = None
    height_cm: PositiveCm | None = None
    gross_mass_kg: PositiveKg | None = None
    categories: tuple[ContentCategory, ...] = ()
    fragility: Fragility | None = None
    stop_id: Identifier | None = None
    group: Label | None = None
    priority: Priority = Priority.MANDATORY
    remarks: Annotated[str, Strict(), Field(max_length=1000)] | None = None


def _estimate_mass_kg(volume_cm3: float, categories: tuple[ContentCategory, ...]) -> float:
    """Typical density x volume; with several categories the densest one (conservative)."""
    density = max(DENSITY_KG_PER_M3[c] for c in categories or (ContentCategory.GENERAL,))
    return round(density * volume_cm3 / _CM3_PER_M3, 3)


def complete_drafts(
    drafts: tuple[DraftLine, ...],
) -> tuple[tuple[LoadLine, ...], tuple[Finding, ...]]:
    """Turn draft lines into load lines; report what is missing or estimated (DM-01, DM-02).

    Lines without complete dimensions are left out and reported as blocking: they are never
    placed. A missing weight is estimated and the article is marked ``estimated``.

    Args:
        drafts: The draft lines, in list order.

    Returns:
        The load lines that can be placed, in the same order, and the findings.
    """
    lines: list[LoadLine] = []
    findings: list[Finding] = []
    for draft in drafts:
        sizes = (draft.length_cm, draft.width_cm, draft.height_cm)
        if any(s is None for s in sizes):
            findings.append(
                Finding(
                    code=FindingCode.MISSING_DIMENSIONS,
                    severity=FindingSeverity.BLOCKING,
                    line_id=draft.id,
                    message=f"{draft.designation}: dimensions missing; measure the item by photo "
                    "or enter them",
                )
            )
            continue
        length, width, height = (s for s in sizes if s is not None)
        size = Dimensions(length_cm=length, width_cm=width, height_cm=height)
        mass = draft.gross_mass_kg
        source = DataSource.DECLARED
        if mass is None:
            mass = max(_estimate_mass_kg(size.volume_cm3, draft.categories), 0.001)
            source = DataSource.ESTIMATED
            findings.append(
                Finding(
                    code=FindingCode.ESTIMATED_MASS,
                    severity=FindingSeverity.WARNING,
                    line_id=draft.id,
                    message=f"{draft.designation}: weight estimated at {mass:g} kg from the "
                    "typical density of its content",
                )
            )
        article = Article(
            reference=draft.reference or draft.id,
            designation=draft.designation,
            shape=BoxShape(size=size),
            gross_mass_kg=mass,
            mass_source=source,
            contents=Contents(categories=draft.categories, fragility=draft.fragility),
        )
        lines.append(
            LoadLine(
                id=draft.id,
                article=article,
                quantity=draft.quantity,
                stop_id=draft.stop_id,
                group=draft.group,
                priority=draft.priority,
                remarks=draft.remarks,
            )
        )
    return tuple(lines), tuple(findings)


def _density_kg_per_m3(article: Article) -> float:
    return article.gross_mass_kg / (article.bounding_box().volume_cm3 / _CM3_PER_M3)


def check_load_list(load_list: LoadList) -> tuple[Finding, ...]:
    """Report suspicious and estimated data of a load list (SA-05, DM-02, DM-03).

    Returns:
        The findings, in line order; all of them are warnings, the list can be computed.
    """
    findings: list[Finding] = []

    def warn(code: FindingCode, line: LoadLine, message: str) -> None:
        findings.append(Finding(code=code, severity=FindingSeverity.WARNING, line_id=line.id,
                                message=f"{line.article.designation}: {message}"))  # fmt: skip

    for line in load_list.lines:
        article = line.article
        density = _density_kg_per_m3(article)
        if not _MIN_PLAUSIBLE_KG_PER_M3 <= density <= _MAX_PLAUSIBLE_KG_PER_M3:
            warn(
                FindingCode.SUSPICIOUS_DENSITY,
                line,
                f"density {density:.1f} kg/m³ is implausible; check weight and dimensions",
            )
        if article.mass_source is DataSource.ESTIMATED:
            warn(FindingCode.ESTIMATED_MASS, line, "weight is estimated")
        if article.dimensions_source is DataSource.ESTIMATED:
            warn(FindingCode.ESTIMATED_DIMENSIONS, line, "dimensions are estimated")
        if article.contents.fragility is None:
            warn(FindingCode.UNKNOWN_FRAGILITY, line,
                 "fragility unknown; stacking is limited as a precaution")  # fmt: skip
        if line.dismantled_parts:
            parts_kg = sum(p.article.gross_mass_kg * p.quantity for p in line.dismantled_parts)
            if parts_kg < _MIN_DISMANTLED_MASS_SHARE * article.gross_mass_kg:
                warn(
                    FindingCode.DISMANTLED_PARTS_TOO_LIGHT,
                    line,
                    f"dismantled parts weigh {parts_kg:g} kg, the object "
                    f"{article.gross_mass_kg:g} kg; check the parts",
                )
    return tuple(findings)


def conservative_stacking(article: Article) -> Stacking:
    """The stacking limits to apply to an article: declared ones, completed conservatively.

    A declared limit is kept. Without a declaration, highly fragile contents take nothing on
    top, and unknown fragility allows at most one item on top carrying at most the article's own
    mass; never unlimited stacking (DM-03).
    """
    declared = article.stacking
    fragility = article.contents.fragility
    if declared.nothing_on_top:
        return declared
    if fragility is Fragility.HIGH:
        return Stacking.model_validate({**declared.model_dump(), "nothing_on_top": True,
                                        "max_levels": 1, "max_load_on_top_kg": 0.0})  # fmt: skip
    if fragility is not None:
        return declared
    levels = min(declared.max_levels or _UNKNOWN_FRAGILITY_MAX_LEVELS,
                 _UNKNOWN_FRAGILITY_MAX_LEVELS)  # fmt: skip
    load = declared.max_load_on_top_kg
    if load is None or load > article.gross_mass_kg:
        load = article.gross_mass_kg
    if levels == 1:
        load = 0.0  # one level means nothing above (MA-05)
    # Validate the result: a completed declaration must be as consistent as a typed one.
    return Stacking.model_validate(
        {**declared.model_dump(), "max_levels": levels, "max_load_on_top_kg": load}
    )


def estimated_data_violations(units: tuple[ExpandedUnit, ...]) -> tuple[Violation, ...]:
    """``estimated_data`` warnings for a plan, one per line with estimated data (DM-02).

    Units of the same line are grouped, in unit order, so that the plan stays readable and
    deterministic.
    """
    by_line: dict[str, list[ExpandedUnit]] = {}
    for unit in units:
        article = unit.article
        if DataSource.ESTIMATED in (article.mass_source, article.dimensions_source):
            by_line.setdefault(unit.line_id, []).append(unit)
    violations = []
    for line_units in by_line.values():
        article = line_units[0].article
        what = [name for name, source in (("weight", article.mass_source),
                                           ("dimensions", article.dimensions_source))
                if source is DataSource.ESTIMATED]  # fmt: skip
        violations.append(
            Violation(
                code=ViolationCode.ESTIMATED_DATA,
                severity=Severity.WARNING,
                message=f"{article.designation}: {' and '.join(what)} estimated",
                unit_ids=tuple(u.id for u in line_units),
            )
        )
    return tuple(violations)
