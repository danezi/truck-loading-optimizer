"""What the load plan document says, independent of its format (DO-01, SI-03, DO-03, AR-07).

:func:`plan_document` turns a plan that the validator accepted into a :class:`PlanDocument`:

- one **step** per placed unit in loading order, with its position, orientation (in words),
  what it rests on and the securing hints for it (SI-03, DO-03);
- the **load distribution plan** (DO-02): the admissible payload by the position of its centre
  of gravity, with the load's own centre of gravity in full and after each stop (RE-01);
- the units **not loaded** with their reason (CA-06);
- the **estimated or missing data** (DM-02) and the validator's warnings;
- the **decision-support notice** (AR-07), always.

The renderer (:mod:`tlo_api.documents.pdf`) only lays this out. Nothing here depends on the
time or the machine, so the same plan gives the same document (QL-03).

Example:
    >>> # see services/api/tests/test_documents.py
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from tlo_domain.load_list import Priority
from tlo_domain.plan import (
    EquipmentKind,
    LoadPlan,
    Placement,
    Severity,
    Violation,
    ViolationCode,
)
from tlo_domain.vehicle import SupportKind, TareSource, VehicleKind
from tlo_validator.axles import load_states
from tlo_validator.distribution import (
    DistributionPoint,
    LoadDistribution,
    NotComputableError,
)
from tlo_validator.securing import Hint
from tlo_validator.strapping import StrapValues, strap_values

from tlo_api.documents.texts import TEXTS, Language
from tlo_api.figures import units_total, volume_share
from tlo_api.instructions import (
    Corners,
    LockingBarOut,
    StrapPlacementOut,
    edge_protectors_by_strap,
    equipment_by_unit,
    estimated_units,
    hint_key,
    locking_bar_steps,
    shown_purpose,
    strap_placements,  # fmt: skip
    strap_steps,
    support_ranks,
)
from tlo_api.planning import Checked, PlanStatus

__all__ = ["Box2", "Distribution", "EquipmentLine", "LimitSpan", "NotDocumentableError",
           "PlanDocument", "StatePoint", "Step", "StrapLine", "Unloaded", "number",
           "plan_document"]  # fmt: skip


class NotDocumentableError(ValueError):
    """The plan was refused by the validator: it is never printed as a load plan (CLAUDE.md 2.2)."""


@dataclass(frozen=True)
class Step:
    """One loading step (SI-03).

    Attributes:
        rank: Loading order, 1 first.
        unit_id: The unit.
        item: Designation of its article.
        stop: Stop name or identifier, if any.
        position: Corner nearest to the front wall, the left wall and the floor (cm).
        orientation: Orientation in words, with the rotation code.
        support: What it rests on: the floor or earlier steps.
        notes: Securing hints and data flags for this unit.
        estimated: True when its size or weight is estimated (DM-02).
    """

    rank: int
    unit_id: str
    item: str
    stop: str | None
    position: tuple[float, float, float]
    orientation: str
    support: str
    notes: tuple[str, ...]
    estimated: bool


@dataclass(frozen=True)
class EquipmentLine:
    """One item of the securing equipment the plan relies on (AR-06, ADR-0082 rule 8).

    Attributes:
        kind: The kind, e.g. ``anti_slip_mat``.
        unit_id: The unit it belongs to.
        step: For a mat, the loading step of its unit (laid before it); for an edge protector,
            the step after which its first strap is applied (put on with the strap).
        length_cm: Footprint of the unit along the vehicle, rounded up to whole cm.
        width_cm: Footprint of the unit across, rounded up to whole cm.
        straps: For an edge protector, the numbers of the straps that bear on the unit
            (ADR-0083); empty for a mat.
        purpose: For an edge protector, ``packaging`` or ``strap``; ``None`` for a mat.
    """

    kind: str
    unit_id: str
    step: int
    length_cm: int
    width_cm: int
    straps: tuple[int, ...] = ()
    purpose: str | None = None


@dataclass(frozen=True)
class StrapLine:
    """A listed top-over strap as the document states it (ADR-0079 section 5, P2.90).

    Attributes:
        number: Its number, 1 first, as in the screens.
        after_step: The loading step after which it is applied.
        x_cm: Where it crosses the load, from the front wall (cm).
        left_x_cm: Its left lashing point, from the front wall (cm).
        right_x_cm: Its right lashing point, from the front wall (cm).
        stf_dan: The tension the far-side indicator must show at least (daN), or ``None``
            when the rule set lacks the strap values.
        problem: Why the check gives it no credit (the validator's words), or ``None``.
        max_dan: The tension per leg the check allowed for at most (daN), or ``None``.
        lc_dan: The LC the straps' label must show at least (daN), or ``None``.
        left_point: Index of the left lashing point, as the findings name it.
        right_point: Index of the right lashing point.
        left_y_cm: The left lashing point from the left wall (cm), for the top view.
        right_y_cm: The right lashing point from the left wall (cm).
    """

    number: int
    after_step: int
    x_cm: float
    left_x_cm: float
    right_x_cm: float
    stf_dan: float | None
    problem: str | None
    max_dan: float | None = None
    lc_dan: float | None = None
    left_point: int = 0
    right_point: int = 0
    left_y_cm: float = 0.0
    right_y_cm: float = 0.0


@dataclass(frozen=True)
class Unloaded:
    """A unit not loaded, with its reason; ``mandatory`` units make the plan incomplete."""

    unit_id: str
    item: str
    reason: str
    mandatory: bool


@dataclass(frozen=True)
class Box2:
    """A placed box for the drawings: its step and its corners (cm)."""

    rank: int
    low: tuple[float, float, float]
    high: tuple[float, float, float]
    estimated: bool


@dataclass(frozen=True)
class StatePoint:
    """The load's centre of gravity at one moment of the trip, against the plan (DO-02, RE-01).

    Attributes:
        number: Its mark in the diagram, 1 for the full load.
        label: ``full load`` or ``after stop ...``, in the document's language.
        mass_kg: Load on board (kg, high masses).
        x_cm: Its centre of gravity from the front wall (cm).
        admissible: The admissible payload range at that position, as text.
        inside: Whether the load lies inside the admissible area (exact, not read off the curve).
    """

    number: int
    label: str
    mass_kg: float
    x_cm: float
    admissible: str
    inside: bool


@dataclass(frozen=True)
class LimitSpan:
    """Positions where the same check limits the payload (explainability, CLAUDE.md 2.4).

    Attributes:
        start_cm: First position of the span (cm).
        end_cm: Last position of the span (cm).
        limit: What limits the payload, in the document's language.
        example: The validator's message at the first position of the span.
    """

    start_cm: float
    end_cm: float
    limit: str
    example: str


@dataclass(frozen=True)
class Distribution:
    """The load distribution plan (DO-02, VDI 2700 sheet 4).

    Attributes:
        length_cm: Length of the cargo space (cm).
        payload_kg: Payload of the vehicle (kg).
        supports: ``(label, x_cm)`` of the load carrier's axles, kingpin or coupling.
        points: The admissible payload along the cargo space.
        states: The load's centre of gravity, full and after each stop.
        limits: Which check limits the payload, by span of positions.
        reason: Why the plan cannot be drawn; then ``points`` is empty.
        lower: Why the vehicle needs a minimum load somewhere (a validator message), or "".
        caveats: What the plan does not cover for this vehicle, in the document's language.
        data: The supports the plan is built from: label, position, empty load, rated load and
            minimum load, as text.
        weights: Payload, gross weight, tare and rule sets, as one line of text.
    """

    length_cm: float
    payload_kg: float
    supports: tuple[tuple[str, float], ...]
    points: tuple[DistributionPoint, ...]
    states: tuple[StatePoint, ...]
    limits: tuple[LimitSpan, ...]
    reason: str | None = None
    lower: str = ""
    caveats: tuple[str, ...] = ()
    data: tuple[tuple[str, str, str, str, str], ...] = ()
    weights: str = ""


@dataclass(frozen=True)
class PlanDocument:
    """Everything the load plan document shows, already in its language.

    Attributes:
        language: Language of the document's own texts.
        texts: Those texts, by key (``tlo_api.documents.texts``).
        plan_name: Name of the plan.
        vehicle: Name of the vehicle.
        interior_cm: Length, width and height of the cargo space (cm).
        status: ``validated`` or ``incomplete`` (a refused plan has no document).
        summary: (label, value) rows of the first page.
        steps: The loading steps in order.
        unloaded: The units not loaded.
        errors: Why an incomplete plan is incomplete (the plan's own errors).
        flags: Estimated or missing data (DM-02).
        securing: Securing hints, translated (DO-03).
        findings: The validator's warnings not already shown as hints.
        boxes: Placed boxes for the views (cm).
        notice: The decision-support notice (AR-07).
        distribution: The load distribution plan (DO-02).
        valid_only_with_straps: The plan holds only with its listed straps (ADR-0079): the
            document says so instead of the general strap sentence.
        straps: The listed straps, in order (ADR-0079 section 5); empty with the mode off.
        indicative_straps: A ``lashing`` warning gives an indicative strap count (ADR-0078):
            the document then says that it is a guide only, in either mode.
        strap_tolerance_cm: The placement tolerance the strap check allowed for (cm,
            ADR-0081), or ``None`` when the rule set gives none: the strap list then says to
            place every strapped unit exactly.
        equipment: The securing equipment the plan relies on, in loading order (ADR-0082).
    """

    language: Language
    texts: dict[str, str]
    plan_name: str
    vehicle: str
    interior_cm: tuple[float, float, float]
    status: PlanStatus
    summary: tuple[tuple[str, str], ...]
    steps: tuple[Step, ...]
    unloaded: tuple[Unloaded, ...]
    errors: tuple[str, ...]
    flags: tuple[str, ...]
    securing: tuple[str, ...]
    findings: tuple[str, ...]
    boxes: tuple[Box2, ...]
    notice: str
    distribution: Distribution
    valid_only_with_straps: bool = False
    straps: tuple[StrapLine, ...] = ()
    indicative_straps: bool = False
    strap_tolerance_cm: float | None = None
    equipment: tuple[EquipmentLine, ...] = ()
    locking_bars: tuple[str, ...] = ()


def _dan(newton: float | None) -> float | None:
    """A force in N as daN, or ``None``."""
    return None if newton is None else newton / 10


def number(value: float) -> str:
    """A length or mass without a useless decimal: ``120``, ``62.5``."""
    rounded = round(value, 1)
    return f"{rounded:.0f}" if rounded == int(rounded) else f"{rounded:.1f}"


def _orientation(placement: Placement, texts: dict[str, str]) -> str:
    """``upright, length along the vehicle (+L+W+H)``: the pose in words (SI-03)."""
    rotation = placement.rotation
    along = rotation.value[1]  # the source dimension placed along x (ADR-0009)
    return f"{texts[rotation.height_axis.value]}, {texts['along.' + along]} ({rotation.value})"


def _towards(towards: str, texts: dict[str, str], bulkhead: str | None = None) -> str:
    if bulkhead is not None:
        return texts["towards.bulkhead"].format(label=bulkhead)
    key = f"towards.{towards}"
    return texts[key] if key in texts else texts["towards.unit"].format(unit=towards)


def _hint_text(hint: Hint, texts: dict[str, str]) -> str:
    return texts["hint"].format(unit=hint.gap.unit_id, size=number(hint.gap.size_cm),
                                towards=_towards(hint.gap.towards, texts, hint.gap.bulkhead),
                                measure=texts[f"measure.{hint.kind.value}"])  # fmt: skip


def plan_document(checked: Checked, language: Language = Language.EN) -> PlanDocument:
    """The content of the load plan document for a checked plan (DO-01).

    Args:
        checked: The plan with the findings and securing hints of the independent validator.
        language: Language of the document's own texts.

    Returns:
        The document content.

    Raises:
        NotDocumentableError: If the validator refused the plan.
    """
    if checked.status is PlanStatus.REFUSED:
        raise NotDocumentableError("the validator refused this plan; it cannot be printed")
    plan, texts = checked.plan, dict(TEXTS[language])
    estimated = estimated_units(plan)
    sequence = plan.loading_sequence()
    boxes = {p.unit_id: _corners(plan, p) for p in sequence}
    rank = {p.unit_id: p.loading_rank for p in sequence}
    hints: dict[str, list[str]] = {}
    for hint in checked.hints:
        hints.setdefault(hint.gap.unit_id, []).append(_hint_text(hint, texts))
    # The straps as the screens show them: same numbers, paths read by the validator.
    straps = tuple(StrapLine(number=s.number, after_step=s.after_step, x_cm=s.x_cm,
                             left_x_cm=s.left.x_cm, right_x_cm=s.right.x_cm,
                             stf_dan=_dan(s.stf_n), problem=s.problem,
                             max_dan=_dan(s.stf_max_n), lc_dan=_dan(s.lc_n),
                             left_point=s.left_point, right_point=s.right_point,
                             left_y_cm=s.left.y_cm, right_y_cm=s.right.y_cm)
                   for s in strap_steps(plan, checked.rules))  # fmt: skip
    # How precisely each unit of a strapped stack stands, as the screens say it (ADR-0081).
    placements = strap_placements(plan, checked.rules, boxes, rank)
    values = strap_values(plan, checked.rules) if checked.rules is not None else None
    tolerance = values.placement_tolerance_cm if isinstance(values, StrapValues) else None
    # The mats as the screens show them: laid before the unit goes in (ADR-0082 rule 8).
    laid = equipment_by_unit(plan)
    lines = []
    for uid, kinds in sorted(laid.items(), key=lambda e: rank[e[0]]):
        low, high = boxes[uid]
        for kind in kinds:
            lines.append(EquipmentLine(kind.value, uid, rank[uid],
                                       math.ceil(round(high[0] - low[0], 3)),
                                       math.ceil(round(high[1] - low[1], 3))))  # fmt: skip
    # The edge protectors, put on with their straps (ADR-0083 section 6), in the list's order.
    for item in plan.equipment:
        if item.kind is EquipmentKind.EDGE_PROTECTOR:
            uid = item.unit_ids[0]
            low, high = boxes[uid]
            # Put on with its first strap: after that strap's step, not the unit's own.
            first = min(plan.straps[n - 1].after_rank for n in item.straps)
            lines.append(EquipmentLine(item.kind.value, uid, first,
                                       math.ceil(round(high[0] - low[0], 3)),
                                       math.ceil(round(high[1] - low[1], 3)), item.straps,
                                       shown_purpose(plan, uid).value))  # fmt: skip
    equipment = tuple(lines)
    # The locking bars as the screens show them: set after their last unit (ADR-0084 §8).
    bars = locking_bar_steps(plan, checked.rules, rank)
    barred: dict[int, list[str]] = {}
    for bar in bars:
        if bar.stop_id is None:  # a bar after a stop is set at the stop, not in a loading step
            barred.setdefault(bar.after_step, []).append(str(bar.number))
    protected = {
        n: [e.unit_id for e in found] for n, found in edge_protectors_by_strap(plan).items()
    }
    after: dict[int, list[str]] = {}
    edged: dict[int, list[str]] = {}
    for strap in straps:
        after.setdefault(strap.after_step, []).append(f"#{strap.number}")
        for uid in protected.get(strap.number, []):
            if uid not in edged.setdefault(strap.after_step, []):
                edged[strap.after_step].append(uid)
    steps = []
    for placement in sequence:
        unit = plan.unit(placement.unit_id)
        notes = list(hints.get(unit.id, ()))
        if unit.id in estimated:
            notes.append(texts["estimated"])
        if placement.loading_rank in after:
            # First, so that a long cell never cuts it off; said before the next unit goes in.
            numbers = after[placement.loading_rank]
            key = "strap.step" if len(numbers) == 1 else "strap.steps"
            note = texts[key].format(numbers=", ".join(numbers))
            if edged.get(placement.loading_rank):
                note += ", " + texts["equipment.edge_protector.step"].format(
                    units=", ".join(edged[placement.loading_rank]))  # fmt: skip
            notes.insert(0, note)
        if unit.id in placements:
            # Right after the strap note: both survive a long cell (the cut keeps the start).
            notes.insert(1 if placement.loading_rank in after else 0,
                         _placement_text(placements[unit.id], texts))  # fmt: skip
        if placement.loading_rank in barred:
            # Set once the unit and its straps are in, before the next unit goes in.
            notes.insert(0, texts["equipment.locking_bar.step"].format(
                numbers=", ".join(barred[placement.loading_rank])))  # fmt: skip
        # First of all: the mat goes down before the unit (ADR-0082 rule 8).
        for line in (e for e in equipment if e.unit_id == unit.id and not e.straps):
            notes.insert(0, texts[f"equipment.{line.kind}.step"].format(
                length=number(line.length_cm), width=number(line.width_cm)))  # fmt: skip
        steps.append(Step(
            rank=placement.loading_rank, unit_id=unit.id, item=unit.article.designation,
            stop=_stop(plan, unit.stop_id), position=placement.position.as_tuple(),
            orientation=_orientation(placement, texts),
            support=_support(unit.id, boxes, rank, texts), notes=tuple(notes),
            estimated=unit.id in estimated,
        ))  # fmt: skip
    unloaded = tuple(Unloaded(u.unit_id, plan.unit(u.unit_id).article.designation,
                              texts[f"reason.{u.reason.value}"]
                              + (f" ({u.detail})" if u.detail else ""),
                              plan.unit(u.unit_id).priority is Priority.MANDATORY)
                     for u in plan.unplaced)  # fmt: skip
    errors = tuple(v.message for v in plan.violations if v.severity is Severity.ERROR)
    flags = tuple(v.message for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA)
    flags += tuple(f"{e.designation} ({e.quantity} x): {texts[f'reason.{e.reason.value}']}"
                   + (f" ({e.detail})" if e.detail else "")
                   for e in plan.excluded_lines)  # fmt: skip
    shown = {hint_key(h) for h in checked.hints}  # already listed, translated, as hints
    findings = tuple(_finding_text(v, language, texts) for v in checked.findings
                     if v.severity is not Severity.ERROR
                     and (v.code, v.unit_ids, v.measured) not in shown)  # fmt: skip
    interior = plan.vehicle.interior.as_tuple()
    return PlanDocument(
        language=language, texts=texts, plan_name=plan.name, vehicle=plan.vehicle.name,
        interior_cm=interior, status=checked.status,
        summary=_summary(plan, texts), steps=tuple(steps), unloaded=unloaded, errors=errors,
        flags=flags, securing=tuple(t for s in steps for t in hints.get(s.unit_id, ())),
        findings=findings,
        boxes=tuple(Box2(rank[u], low, high, u in estimated) for u, (low, high) in boxes.items()),
        notice=texts["notice"], distribution=_distribution(checked, texts),
        valid_only_with_straps=plan.valid_only_with_straps, straps=straps,
        indicative_straps=any(v.code is ViolationCode.LASHING for v in checked.findings),
        strap_tolerance_cm=tolerance if plan.straps else None, equipment=equipment,
        locking_bars=tuple(_bar_text(b, texts, lambda s: _stop(plan, s) or s) for b in bars),
    )  # fmt: skip


def _bar_text(bar: LockingBarOut, texts: dict[str, str],
              stop_name: Callable[[str], str] = str) -> str:  # fmt: skip
    """A locking bar as printed: where, in which rail, the force to check (ADR-0084 §8, §9).

    Stops are named as in the rest of the document (sequence and name), never by identifier.
    """
    units = ", ".join(bar.unit_ids)
    if bar.stop_id is None:
        when = texts["equipment.locking_bar.after_step"].format(step=bar.after_step)
    else:
        when = texts["equipment.locking_bar.after_stop"].format(stop=stop_name(bar.stop_id))
    fate = texts["equipment.locking_bar.back"] if bar.put_back else ""
    if bar.ended_at is not None and bar.replaced_by is not None:
        fate += texts["equipment.locking_bar.replaced"].format(stop=stop_name(bar.ended_at),
                                                               by=bar.replaced_by)  # fmt: skip
    elif bar.ended_at is not None:
        fate += texts["equipment.locking_bar.stow"].format(stop=stop_name(bar.ended_at))
    if bar.problem is not None or bar.x_cm is None or bar.low_cm is None or bar.high_cm is None:
        return texts["equipment.locking_bar.problem"].format(
            number=bar.number, units=units, when=when, problem=bar.problem or "")  # fmt: skip
    if bar.rail_cm is not None:
        rail = texts["equipment.locking_bar.rail"].format(rail=number(bar.rail_cm))
    else:
        # Rounded inwards: the printed band never grants a height the check did not allow.
        low: float = math.ceil(bar.low_cm - 1e-9)
        high: float = math.floor(bar.high_cm + 1e-9)
        if low > high:  # narrower than a cm: to 0.1 cm, still inwards, never inverted
            low = math.ceil(bar.low_cm * 10 - 1e-9) / 10
            high = max(low, math.floor(bar.high_cm * 10 + 1e-9) / 10)  # one height, not inverted
        rail = texts["equipment.locking_bar.band"].format(low=number(low), high=number(high))
    force = (texts["equipment.locking_bar.force"].format(
                 force=number(math.ceil(bar.force_n / 10 - 1e-9)))
             if bar.force_n is not None else texts["equipment.locking_bar.unsized"])  # fmt: skip
    return texts["equipment.locking_bar.line"].format(
        number=bar.number, units=units, when=when, position=number(bar.x_cm),
        rail=rail, force=force,
        board=texts["equipment.locking_bar.board"] if bar.spreader_board else "",
        fate=fate)  # fmt: skip


def _placement_text(placement: StrapPlacementOut, texts: dict[str, str]) -> str:
    """How precisely a unit of a strapped stack stands, in words (ADR-0081, P2.92)."""
    if not placement.floor:
        below = ", ".join(str(r) for r in placement.below_steps) or str(placement.column_step)
        return texts["strap.place.flush"].format(step=placement.column_step, below=below)
    where = {"distance": number(placement.distance_cm),
             "wall": texts[f"towards.{placement.wall}"],
             "side": texts[f"strap.side.{placement.wall}"]}  # fmt: skip
    if placement.tolerance_cm:
        # Rounded down: the printed margin never grants more than the check allowed.
        margin = math.floor(placement.tolerance_cm * 10) / 10
        return texts["strap.place.within"].format(tolerance=number(margin), **where)
    why = texts[f"strap.why.{placement.exact_reason or 'unknown'}"]
    return texts["strap.place.exact"].format(why=why, **where)


def _finding_text(finding: Violation, language: Language, texts: dict[str, str]) -> str:
    """A validator warning as printed: its code and English message (the validator's text).

    The ``lashing_required`` warning is a condition of the plan: in French and German its
    counts come first in the document's language, then the validator's English text in full,
    so that nothing it says is lost (ADR-0079 section 5, P2.92).
    """
    text = f"{finding.code.value}: {finding.message}"
    if finding.code is ViolationCode.LOCKING_BAR_REQUIRED and language is not Language.EN:
        # A condition of the plan too (ADR-0084 section 8): its head in the document's language.
        return texts["finding.lockingBarRequired"].format(message=finding.message)
    if finding.code is ViolationCode.EDGE_PROTECTOR_REQUIRED and language is not Language.EN:
        # A condition of the plan too (ADR-0083 section 5): its head in the document's language.
        return texts["finding.edgeProtectorRequired"].format(message=finding.message)
    if (finding.code is ViolationCode.ANTI_SLIP_REQUIRED and language is not Language.EN
            and finding.unit_ids):  # fmt: skip
        # A condition of the plan too (ADR-0082 rule 8): its head in the document's language.
        return texts["finding.antiSlipRequired"].format(root=finding.unit_ids[0],
                                                        message=finding.message)  # fmt: skip
    if (
        finding.code is not ViolationCode.LASHING_REQUIRED
        or language is Language.EN
        or finding.measured is None
        or finding.limit is None
        or not finding.unit_ids
    ):
        return text
    return texts["finding.lashingRequired"].format(
        count=f"{finding.measured:g}", required=f"{finding.limit:g}",
        root=finding.unit_ids[0], message=finding.message)  # fmt: skip


def _corners(plan: LoadPlan, placement: Placement
             ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:  # fmt: skip
    box = plan.placed_box(placement)
    return box.origin.as_tuple(), box.max_corner_cm


def _stop(plan: LoadPlan, stop_id: str | None) -> str | None:
    if stop_id is None:
        return None
    stop = next((s for s in plan.load_list.stops if s.id == stop_id), None)
    if stop is None:
        return stop_id
    return f"{stop.sequence}: {stop.name}" if stop.name else f"{stop.sequence}"


def _support(unit_id: str, boxes: dict[str, Corners], rank: dict[str, int],
             texts: dict[str, str]) -> str:  # fmt: skip
    """``floor`` or the steps whose tops touch this unit's bottom (the screens' own rule)."""
    below = support_ranks(unit_id, boxes, rank)
    if below is None:
        return texts["floor"]
    return f"{texts['steps.on']} {', '.join(str(r) for r in below)}" if below else "-"


def _summary(plan: LoadPlan, texts: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """Vehicle, cargo space, units, mass, payload, volume used and the engine version."""
    units = Counter(plan.unit(p.unit_id).article.gross_mass_kg for p in plan.placements)
    mass = sum(m * n for m, n in units.items())
    length, width, height = plan.vehicle.interior.as_tuple()
    return (
        (texts["vehicle"], plan.vehicle.name),
        (texts["interior"], f"{number(length)} x {number(width)} x {number(height)} cm"),
        (texts["loaded"], f"{len(plan.placements)} / {units_total(plan)}"),
        (texts["mass"], f"{number(mass)} kg"),
        (texts["payload"], f"{number(plan.vehicle.weights.payload_kg)} kg"),
        (texts["fill"], f"{100 * volume_share(plan):.1f} %"),
        (texts["engine"], f"TLO engine {plan.provenance.engine_version}, "
                          f"seed {plan.provenance.seed}"),
    )  # fmt: skip


def _kg_range(point: DistributionPoint, texts: dict[str, str]) -> str:
    if point.max_kg is None or point.min_kg is None or point.max_kg <= 0:
        return texts["distribution.nothing"]
    return f"{number(point.min_kg)} - {number(point.max_kg)} kg"


def _limit_text(point: DistributionPoint, texts: dict[str, str]) -> str:
    if point.max_kg is None:
        return texts["distribution.nothing"]
    code = point.limited_by
    return texts.get(f"limit.{code.value}", code.value) if code else texts["limit.none"]


def _limits(points: tuple[DistributionPoint, ...], texts: dict[str, str]
            ) -> tuple[LimitSpan, ...]:  # fmt: skip
    """Consecutive positions limited by the same check, as spans.

    A span ends where the next one starts: the change of limit lies between the two samples.
    """
    spans: list[LimitSpan] = []
    for point in points:
        limit = _limit_text(point, texts)
        if spans and spans[-1].limit == limit:
            spans[-1] = dataclasses.replace(spans[-1], end_cm=point.x_cm)
        else:
            if spans:
                spans[-1] = dataclasses.replace(spans[-1], end_cm=point.x_cm)
            spans.append(LimitSpan(point.x_cm, point.x_cm, limit, point.detail))
    return tuple(spans)


def _caveats(plan: LoadPlan, texts: dict[str, str]) -> tuple[str, ...]:
    """What the distribution plan leaves out for this vehicle (said next to it, CLAUDE.md 2.5)."""
    vehicle, tractor = plan.vehicle, plan.tractor
    supports = vehicle.supports + (tractor.supports if tractor is not None else ())
    caveats = []
    if any(s.liftable for s in supports):
        caveats.append(texts["caveat.liftable"])
    if vehicle.kind in (VehicleKind.DRAWBAR_TRAILER, VehicleKind.CENTRE_AXLE_TRAILER):
        caveats.append(texts["caveat.towing"])
    if any(s.kind is SupportKind.DRAWBAR_COUPLING for s in vehicle.supports):
        caveats.append(texts["caveat.coupling"])
    if not vehicle.supports:
        caveats.append(texts["caveat.carrier"])
    tares = [vehicle.weights.tare_source] + ([tractor.tare_source] if tractor else [])
    if TareSource.ESTIMATED in tares:
        caveats.append(texts["caveat.tare"])
    return tuple(caveats)


def _data(plan: LoadPlan) -> tuple[tuple[str, str, str, str, str], ...]:
    """The supports of the vehicle (and the tractor) the plan is built from."""
    rows = []
    owners = [("", plan.vehicle.supports)]
    if plan.tractor is not None:
        owners.append((f"{plan.tractor.name}: ", plan.tractor.supports))
    for owner, supports in owners:
        for s in supports:
            minimum = [f"{number(s.min_load_kg)} kg"] if s.min_load_kg > 0 else []
            if s.min_load_fraction is not None:
                minimum.append(f"{s.min_load_fraction:.0%}")
            rows.append((owner + s.label, number(s.x_cm),
                         "-" if s.tare_load_kg is None else number(s.tare_load_kg),
                         number(s.max_load_kg), ", ".join(minimum) or "-"))  # fmt: skip
    return tuple(rows)


def _distribution(checked: Checked, texts: dict[str, str]) -> Distribution:
    """The load distribution plan with the load's centre of gravity in every state (DO-02)."""
    plan = checked.plan
    vehicle = plan.vehicle
    weights = vehicle.weights
    empty = Distribution(vehicle.interior.length_cm, weights.payload_kg, (), (), (), ())
    if checked.rules is None:
        return dataclasses.replace(empty, reason=texts["distribution.no_rules"])
    try:
        model = LoadDistribution(vehicle, plan.tractor, checked.rules,
                                 plan.bulkhead_positions_cm)  # fmt: skip
    except NotComputableError as error:
        return dataclasses.replace(empty, reason=str(error))
    points = model.curve()
    estimated = estimated_units(plan)
    states = []
    for index, state in enumerate(load_states(plan)):
        label = (texts["state.full"] if state.stop_id is None
                 else texts["state.after"].format(stop=_stop(plan, state.stop_id)))  # fmt: skip
        if estimated & set(state.unit_ids):
            label += f" {texts['state.estimated']}"
        x = state.centre_of_gravity_cm[0]
        states.append(StatePoint(index + 1, label, state.mass_kg, x,
                                 _kg_range(model.point(x), texts),
                                 model.admits(x, state.mass_kg)))  # fmt: skip
    rules = ", ".join(checked.rules.components) or f"{checked.rules.id}@{checked.rules.version}"
    return Distribution(
        model.length_cm, weights.payload_kg, model.supports, points, tuple(states),
        _limits(points, texts), None,
        next((p.lower_detail for p in points if p.lower_detail), ""),
        _caveats(plan, texts), _data(plan),
        texts["distribution.weights"].format(
            payload=number(weights.payload_kg), gross=number(weights.gross_vehicle_weight_kg),
            tare=number(weights.tare_kg), source=weights.tare_source.value, rules=rules),
    )  # fmt: skip
