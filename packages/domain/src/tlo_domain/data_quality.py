"""Data quality before calculation: missing, estimated and suspicious data.

Requirements: SA-05, DM-01, DM-02, DM-03.

Real load lists are incomplete: a line without dimensions, a weight nobody knows, a carton of
2 m³ declared at 0.5 kg. This module prepares the data before the engine runs, so that nothing
is guessed silently and nothing disappears unseen (CLAUDE.md sections 2.4 and 2.5):

- :func:`complete_drafts` turns free-form draft lines (LI-01) into load lines. A line without
  complete dimensions, or whose weight cannot be estimated, is excluded and recorded as an
  :class:`~tlo_domain.plan.ExcludedLine` with its reason (DM-01). A missing weight is estimated
  as a band (low and high) from the density bands of the selected rule set and the volume, and
  the article is marked ``estimated`` (DM-02).
- :func:`check_load_list` reports suspicious densities (SA-05), estimated data, unknown fragility
  and dismantled forms that weigh less than the object they replace, for lines and their parts.
- :func:`conservative_stacking` gives the stacking limits to apply when the shipper declared
  none: limited, never unlimited (DM-03).
- :func:`estimated_data_violations` and :func:`excluded_line_violations` give the violations a
  plan must carry for estimated data and excluded mandatory lines.

This is data preparation shared by the engine and the validator so that both work on the same
completed data; why it lives here and how it is guarded is recorded in ADR-0011. The loading
rules themselves stay separate (ADR-0004).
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
    CylinderAxis,
    CylinderShape,
    DataSource,
    Fragility,
    IbcShape,
    MachineShape,
    PackagingType,
    PhysicalState,
    RollCageShape,
)
from tlo_domain.base import MAX_KG, DomainModel, Flag, Label, NonNegativeKg, PositiveCm, PositiveKg
from tlo_domain.geometry import Dimensions
from tlo_domain.load_list import ExpandedUnit, Identifier, LoadLine, LoadList, Priority, Quantity
from tlo_domain.plan import ExcludedLine, Severity, UnplacedReason, Violation, ViolationCode
from tlo_domain.rules import RuleSet

__all__ = [
    "FINDING_REQUIREMENTS",
    "DraftCompletion",
    "DraftLine",
    "Finding",
    "FindingCode",
    "FindingSeverity",
    "StackingLimits",
    "check_load_list",
    "complete_drafts",
    "conservative_stacking",
    "estimated_data_violations",
    "excluded_line_violations",
    "has_strength_model",
]

_CM3_PER_M3 = 1_000_000.0

#: Densities outside this range are suspicious (SA-05): lighter than packed foam, heavier than
#: lead. Project assumptions; a value outside only causes a warning.
_MIN_PLAUSIBLE_KG_PER_M3: Final = 10.0
_MAX_PLAUSIBLE_KG_PER_M3: Final = 12_000.0

#: Dismantled parts may weigh less than the object by at most this much (kg, or share).
_DISMANTLED_TOLERANCE_KG: Final = 1.0
_DISMANTLED_TOLERANCE_SHARE: Final = 0.02

#: Cylinder axes that never stand on their end.
_LYING_ONLY: Final = frozenset(
    {CylinderAxis.HORIZONTAL, CylinderAxis.LONGITUDINAL, CylinderAxis.TRANSVERSE}
)

#: Packaging whose load on top the strength rule bounds (EM-01); unknown means weakest carton.
_STRENGTH_MODELLED: Final = frozenset(
    {
        PackagingType.UNKNOWN,
        PackagingType.SINGLE_WALL_CARTON,
        PackagingType.DOUBLE_WALL_CARTON,
        PackagingType.TRIPLE_WALL_CARTON,
    }
)

#: With unknown fragility, at most this many levels counting the item itself (DM-03).
_UNKNOWN_FRAGILITY_MAX_LEVELS: Final = 2


class FindingCode(StrEnum):
    """What a data-quality finding is about."""

    MISSING_DIMENSIONS = "missing_dimensions"
    MASS_NOT_ESTIMABLE = "mass_not_estimable"
    ESTIMATED_MASS = "estimated_mass"
    ESTIMATED_DIMENSIONS = "estimated_dimensions"
    SUSPICIOUS_DENSITY = "suspicious_density"
    UNKNOWN_FRAGILITY = "unknown_fragility"
    LYING_BUT_UPRIGHT = "lying_but_upright"
    DISMANTLED_PARTS_TOO_LIGHT = "dismantled_parts_too_light"
    STOP_ORDER_ASSUMED = "stop_order_assumed"


#: Requirement IDs behind each finding.
FINDING_REQUIREMENTS: Final = MappingProxyType(
    {
        FindingCode.MISSING_DIMENSIONS: ("DM-01", "SA-05"),
        FindingCode.MASS_NOT_ESTIMABLE: ("DM-02", "SA-05"),
        FindingCode.ESTIMATED_MASS: ("DM-02",),
        FindingCode.ESTIMATED_DIMENSIONS: ("DM-01", "DM-02"),
        FindingCode.SUSPICIOUS_DENSITY: ("SA-05",),
        FindingCode.UNKNOWN_FRAGILITY: ("DM-03",),
        FindingCode.LYING_BUT_UPRIGHT: ("MA-04", "SA-05"),
        FindingCode.DISMANTLED_PARTS_TOO_LIGHT: ("SA-05", "LI-05"),
        FindingCode.STOP_ORDER_ASSUMED: ("LI-04", "SA-05"),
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
    """A free-form line as typed or imported (LI-01): every measurement may be missing.

    ``dimensions_source`` and ``mass_source`` say where given values come from; values proposed
    by a photo or an assistant are ``estimated`` until the user confirms them.
    """

    id: Identifier
    designation: Label
    reference: Label | None = None
    quantity: Quantity = 1
    length_cm: PositiveCm | None = None
    width_cm: PositiveCm | None = None
    height_cm: PositiveCm | None = None
    dimensions_source: DataSource = DataSource.DECLARED
    gross_mass_kg: PositiveKg | None = None
    mass_source: DataSource = DataSource.DECLARED
    categories: tuple[ContentCategory, ...] = ()
    fragility: Fragility | None = None
    stop_id: Identifier | None = None
    group: Label | None = None
    priority: Priority = Priority.MANDATORY
    remarks: Annotated[str, Strict(), Field(max_length=1000)] | None = None


class DraftCompletion(DomainModel):
    """The result of :func:`complete_drafts`.

    ``lines`` can be computed (it may be empty); ``excluded`` lines go into the plan as
    :class:`~tlo_domain.plan.ExcludedLine` values; ``findings`` are shown to the user.
    """

    lines: tuple[LoadLine, ...]
    excluded: tuple[ExcludedLine, ...]
    findings: tuple[Finding, ...]


def _estimate_band_kg(
    volume_cm3: float, categories: tuple[ContentCategory, ...], rule_set: RuleSet
) -> tuple[float, float] | None:
    """``(low, high)`` mass from the density bands; ``None`` if a band is missing.

    With several categories the band spans all of them: the lowest low and the highest high.
    """
    lows, highs = [], []
    for category in categories or (ContentCategory.GENERAL,):
        band = rule_set.densities.band(category.value)
        if band is None:
            return None
        lows.append(band[0].value)
        highs.append(band[1].value)
    volume_m3 = volume_cm3 / _CM3_PER_M3
    low = max(round(min(lows) * volume_m3, 3), 0.001)
    high = max(round(max(highs) * volume_m3, 3), low)
    return (low, high)


def complete_drafts(drafts: tuple[DraftLine, ...], rule_set: RuleSet) -> DraftCompletion:
    """Turn draft lines into load lines; exclude and report what cannot be placed.

    Args:
        drafts: The draft lines, in list order.
        rule_set: The selected (combined) rule set; its density bands estimate missing weights.

    Returns:
        The lines that can be computed, the excluded lines and the findings, in input order.
    """
    lines: list[LoadLine] = []
    excluded: list[ExcludedLine] = []
    findings: list[Finding] = []

    def exclude(draft: DraftLine, code: FindingCode, message: str) -> None:
        text = f"{draft.designation}: {message}"
        findings.append(Finding(code=code, severity=FindingSeverity.BLOCKING, line_id=draft.id,
                                message=text))  # fmt: skip
        excluded.append(ExcludedLine(line_id=draft.id, designation=draft.designation,
                                     quantity=draft.quantity, priority=draft.priority,
                                     reason=UnplacedReason.MISSING_DATA, detail=text))  # fmt: skip

    for draft in drafts:
        length, width, height = draft.length_cm, draft.width_cm, draft.height_cm
        if length is None or width is None or height is None:
            exclude(draft, FindingCode.MISSING_DIMENSIONS,
                    "dimensions missing; measure the item by photo or enter them")  # fmt: skip
            continue
        size = Dimensions(length_cm=length, width_cm=width, height_cm=height)
        mass, mass_low, source = draft.gross_mass_kg, None, draft.mass_source
        if mass is None:
            band = _estimate_band_kg(size.volume_cm3, draft.categories, rule_set)
            if band is None or band[1] > MAX_KG:
                exclude(draft, FindingCode.MASS_NOT_ESTIMABLE,
                        "weight missing and not estimable; enter the weight")  # fmt: skip
                continue
            mass_low, mass = band
            source = DataSource.ESTIMATED
            findings.append(Finding(
                code=FindingCode.ESTIMATED_MASS, severity=FindingSeverity.WARNING,
                line_id=draft.id,
                message=f"{draft.designation}: weight estimated at {mass_low:g} to {mass:g} kg "
                "from the typical density of its content",
            ))  # fmt: skip
        article = Article(
            reference=draft.reference or draft.id,
            designation=draft.designation,
            shape=BoxShape(size=size),
            dimensions_source=draft.dimensions_source,
            gross_mass_kg=mass,
            mass_low_kg=mass_low,
            mass_source=source,
            contents=Contents(categories=draft.categories, fragility=draft.fragility),
        )
        lines.append(LoadLine(id=draft.id, article=article, quantity=draft.quantity,
                              stop_id=draft.stop_id, group=draft.group, priority=draft.priority,
                              remarks=draft.remarks))  # fmt: skip
    return DraftCompletion(lines=tuple(lines), excluded=tuple(excluded), findings=tuple(findings))


def _density_kg_per_m3(article: Article) -> float:
    return article.gross_mass_kg / (article.bounding_box().volume_cm3 / _CM3_PER_M3)


def check_load_list(load_list: LoadList) -> tuple[Finding, ...]:
    """Report suspicious and estimated data of a load list and of its dismantled parts.

    Requirements: SA-05, DM-02, DM-03. Estimated masses reported by :func:`complete_drafts`
    are reported here again; the API shows the findings of this function before a calculation.

    Returns:
        The findings in line order; all of them are warnings, the list can be computed.
    """
    findings: list[Finding] = []

    def warn(code: FindingCode, line: LoadLine, message: str) -> None:
        findings.append(Finding(code=code, severity=FindingSeverity.WARNING, line_id=line.id,
                                message=message))  # fmt: skip

    def check_article(line: LoadLine, article: Article, what: str) -> None:
        density = _density_kg_per_m3(article)
        if not _MIN_PLAUSIBLE_KG_PER_M3 <= density <= _MAX_PLAUSIBLE_KG_PER_M3:
            warn(FindingCode.SUSPICIOUS_DENSITY, line,
                 f"{what}: density {density:.1f} kg/m³ is implausible; check weight and "
                 "dimensions")  # fmt: skip
        if article.mass_source is DataSource.ESTIMATED:
            warn(FindingCode.ESTIMATED_MASS, line, f"{what}: weight is estimated")
        if article.dimensions_source is DataSource.ESTIMATED:
            warn(FindingCode.ESTIMATED_DIMENSIONS, line, f"{what}: dimensions are estimated")
        shape = article.shape
        goods = article.dangerous_goods
        must_stand = article.orientation.this_side_up or (
            goods is not None and goods.physical_state is PhysicalState.LIQUID
        )
        if isinstance(shape, CylinderShape) and shape.axis in _LYING_ONLY and must_stand:
            warn(FindingCode.LYING_BUT_UPRIGHT, line,
                 f"{what}: declared lying but must stay upright; it cannot be placed")  # fmt: skip
        if article.contents.fragility is None and not article.stacking.nothing_on_top:
            warn(FindingCode.UNKNOWN_FRAGILITY, line,
                 f"{what}: fragility unknown; stacking is limited as a precaution")  # fmt: skip

    for line in load_list.lines:
        article = line.article
        check_article(line, article, article.designation)
        if line.dismantled_parts:
            for part in line.dismantled_parts:
                check_article(line, part.article, f"{article.designation}, part "
                              f"{part.article.designation}")  # fmt: skip
            parts_kg = sum(p.article.gross_mass_kg * p.quantity for p in line.dismantled_parts)
            tolerance = max(_DISMANTLED_TOLERANCE_KG,
                            _DISMANTLED_TOLERANCE_SHARE * article.gross_mass_kg)  # fmt: skip
            if parts_kg < article.gross_mass_kg - tolerance:
                warn(FindingCode.DISMANTLED_PARTS_TOO_LIGHT, line,
                     f"{article.designation}: dismantled parts weigh {parts_kg:g} kg, the object "
                     f"{article.gross_mass_kg:g} kg; correct the masses: taken apart, the "
                     "parts' masses count, so the object is never taken apart automatically "
                     "and a plan that loads it in parts is refused")  # fmt: skip
    return tuple(findings)


class StackingLimits(DomainModel):
    """Stacking limits to apply to an article, with where they come from (DM-03).

    ``defaulted`` is true when a limit was completed by the conservative default rather than
    declared by the shipper. A defaulted ``max_load_on_top_kg`` never replaces the packaging
    strength limit (EM-01): the rules apply the smaller of the two.
    """

    nothing_on_top: Flag
    may_rest_on_others: Flag | None
    max_levels: Annotated[int, Strict(), Field(ge=1, le=100)] | None
    max_load_on_top_kg: NonNegativeKg | None
    defaulted: Flag


def has_strength_model(article: Article) -> bool:
    """True if the packaging-strength rule (EM-01) bounds the load on top of the article.

    Only a box in a corrugated carton, or of unknown packaging (taken as the weakest carton),
    has one. A pallet, bag or cylinder of cartons has none yet: a unit-load model must not apply
    McKee to its outer perimeter. The engine and the validator both use this one definition
    (ADR-0013), so that an item without a strength model always gets the stacking default.
    """
    return isinstance(article.shape, BoxShape) and article.packaging.type in _STRENGTH_MODELLED


def conservative_stacking(article: Article) -> StackingLimits:
    """The stacking limits to apply to an article (DM-03, MA-05, specification 4.1).

    - A roll cage is never stacked: nothing on top and never on others.
    - A machine takes nothing on top unless the shipper declares otherwise; an IBC stays on the
      floor unless the shipper declares otherwise.
    - A declaration of ``nothing_on_top``, of no load on top or of a single level is kept as
      nothing on top; high fragility always means nothing on top.
    - When neither a level limit nor a load limit is declared, and no packaging-strength model
      bounds the load (boxes in cartons or of unknown packaging have one, EM-01), at most one
      tier on top (two levels) carrying at most the article's own **low** mass applies,
      whatever the known fragility: knowing the fragility is not knowing the stacking capacity.
    - Unknown fragility always limits stacking that way, or to the declared values if stricter.

    ``max_levels`` counts tiers including the article itself; ``defaulted`` is true when a limit
    was completed or tightened rather than declared.
    """
    declared = article.stacking
    fragility = article.contents.fragility
    shape = article.shape
    if isinstance(shape, RollCageShape):
        as_declared = declared.nothing_on_top is True and declared.may_rest_on_others is False
        return StackingLimits(nothing_on_top=True, may_rest_on_others=False, max_levels=1,
                              max_load_on_top_kg=0.0, defaulted=not as_declared)  # fmt: skip
    rest_on_others = declared.may_rest_on_others
    defaulted = False
    if isinstance(shape, IbcShape) and rest_on_others is None:
        rest_on_others, defaulted = False, True
    nothing_on_top = (
        bool(declared.nothing_on_top)
        or declared.max_load_on_top_kg == 0
        or (declared.max_levels == 1)
    )
    if isinstance(shape, MachineShape) and declared.nothing_on_top is None:
        nothing_on_top, defaulted = True, True
    if fragility is Fragility.HIGH and not nothing_on_top:
        nothing_on_top, defaulted = True, True
    if nothing_on_top:
        return StackingLimits(
            nothing_on_top=True,
            may_rest_on_others=rest_on_others,
            max_levels=1,
            max_load_on_top_kg=0.0,
            defaulted=defaulted,
        )
    undeclared = declared.max_levels is None and declared.max_load_on_top_kg is None
    if fragility is not None and not (undeclared and not has_strength_model(article)):
        return StackingLimits(
            nothing_on_top=False,
            may_rest_on_others=rest_on_others,
            max_levels=declared.max_levels,
            max_load_on_top_kg=declared.max_load_on_top_kg,
            defaulted=defaulted,
        )
    levels = min(declared.max_levels or _UNKNOWN_FRAGILITY_MAX_LEVELS,
                 _UNKNOWN_FRAGILITY_MAX_LEVELS)  # fmt: skip
    own_low_kg = article.mass_band_kg[0]
    load = declared.max_load_on_top_kg
    if load is None or load > own_low_kg:
        load = own_low_kg
    return StackingLimits(nothing_on_top=False, may_rest_on_others=rest_on_others,
                          max_levels=levels, max_load_on_top_kg=load, defaulted=True)  # fmt: skip


def estimated_data_violations(units: tuple[ExpandedUnit, ...]) -> tuple[Violation, ...]:
    """``estimated_data`` warnings for a plan: one per article of a line with estimated data.

    Requirement: DM-02. Units are grouped by line and article (the parts of a dismantled line
    are different articles), in unit order, so that the plan stays readable and deterministic.
    """
    groups: dict[tuple[str, str], list[ExpandedUnit]] = {}
    for unit in units:
        article = unit.article
        if DataSource.ESTIMATED in (article.mass_source, article.dimensions_source):
            groups.setdefault((unit.line_id, article.reference), []).append(unit)
    violations = []
    for group in groups.values():
        article = group[0].article
        what = [name for name, source in (("weight", article.mass_source),
                                           ("dimensions", article.dimensions_source))
                if source is DataSource.ESTIMATED]  # fmt: skip
        violations.append(Violation(
            code=ViolationCode.ESTIMATED_DATA, severity=Severity.WARNING,
            message=f"{article.designation}: {' and '.join(what)} estimated",
            unit_ids=tuple(u.id for u in group),
        ))  # fmt: skip
    return tuple(violations)


def excluded_line_violations(excluded: tuple[ExcludedLine, ...]) -> tuple[Violation, ...]:
    """``mandatory_not_loaded`` errors for the excluded mandatory lines (DM-01, SA-06, CA-06)."""
    mandatory = tuple(e for e in excluded if e.priority is Priority.MANDATORY)
    if not mandatory:
        return ()
    names = ", ".join(e.designation for e in mandatory)
    return (Violation(
        code=ViolationCode.MANDATORY_NOT_LOADED, severity=Severity.ERROR,
        message=f"mandatory lines left out for missing data: {names}"[:1000],
        line_ids=tuple(e.line_id for e in mandatory),
    ),)  # fmt: skip
