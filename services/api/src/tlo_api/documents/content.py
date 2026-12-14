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
from collections import Counter
from dataclasses import dataclass
from typing import Final

from tlo_domain.load_list import Priority
from tlo_domain.plan import LoadPlan, Placement, Severity, ViolationCode
from tlo_domain.vehicle import SupportKind, TareSource, VehicleKind
from tlo_validator.axles import load_states
from tlo_validator.distribution import (
    DistributionPoint,
    LoadDistribution,
    NotComputableError,
)
from tlo_validator.geometry import TOLERANCE_CM
from tlo_validator.securing import Hint

from tlo_api.documents.texts import TEXTS, Language
from tlo_api.planning import Checked, PlanStatus

__all__ = ["Box2", "Distribution", "LimitSpan", "NotDocumentableError", "PlanDocument",
           "StatePoint", "Step", "Unloaded", "number", "plan_document"]  # fmt: skip

#: Two faces closer than this touch (cm): the validator's own tolerance, so that "rests on"
#: names the supports the validator judged.
_TOUCH_CM: Final = TOLERANCE_CM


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


def number(value: float) -> str:
    """A length or mass without a useless decimal: ``120``, ``62.5``."""
    rounded = round(value, 1)
    return f"{rounded:.0f}" if rounded == int(rounded) else f"{rounded:.1f}"


def _orientation(placement: Placement, texts: dict[str, str]) -> str:
    """``upright, length along the vehicle (+L+W+H)``: the pose in words (SI-03)."""
    rotation = placement.rotation
    along = rotation.value[1]  # the source dimension placed along x (ADR-0009)
    return f"{texts[rotation.height_axis.value]}, {texts['along.' + along]} ({rotation.value})"


def _towards(towards: str, texts: dict[str, str]) -> str:
    key = f"towards.{towards}"
    return texts[key] if key in texts else texts["towards.unit"].format(unit=towards)


def _hint_text(hint: Hint, texts: dict[str, str]) -> str:
    return texts["hint"].format(unit=hint.gap.unit_id, size=number(hint.gap.size_cm),
                                towards=_towards(hint.gap.towards, texts),
                                measure=texts[f"measure.{hint.kind.value}"])  # fmt: skip


def _hint_key(hint: Hint) -> tuple[ViolationCode, tuple[str, ...], float]:
    """Code, unit ids and size of the void finding that goes with a hint (the validator's own)."""
    gap = hint.gap
    ids = (gap.unit_id,) if gap.wall is not None else (gap.unit_id, gap.towards)
    return ViolationCode.VOID, ids, gap.size_cm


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
    estimated = {u for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA
                 for u in v.unit_ids}  # fmt: skip
    sequence = plan.loading_sequence()
    boxes = {p.unit_id: _corners(plan, p) for p in sequence}
    rank = {p.unit_id: p.loading_rank for p in sequence}
    hints: dict[str, list[str]] = {}
    for hint in checked.hints:
        hints.setdefault(hint.gap.unit_id, []).append(_hint_text(hint, texts))
    steps = []
    for placement in sequence:
        unit = plan.unit(placement.unit_id)
        notes = list(hints.get(unit.id, ()))
        if unit.id in estimated:
            notes.append(texts["estimated"])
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
    shown = {_hint_key(h) for h in checked.hints}  # already listed, translated, as hints
    findings = tuple(f"{v.code.value}: {v.message}" for v in checked.findings
                     if v.severity is not Severity.ERROR
                     and (v.code, v.unit_ids, v.measured) not in shown)  # fmt: skip
    interior = plan.vehicle.interior.as_tuple()
    return PlanDocument(
        language=language, texts=texts, plan_name=plan.name, vehicle=plan.vehicle.name,
        interior_cm=interior, status=checked.status,
        summary=_summary(plan, boxes, texts), steps=tuple(steps), unloaded=unloaded, errors=errors,
        flags=flags, securing=tuple(t for s in steps for t in hints.get(s.unit_id, ())),
        findings=findings,
        boxes=tuple(Box2(rank[u], low, high, u in estimated) for u, (low, high) in boxes.items()),
        notice=texts["notice"], distribution=_distribution(checked, texts),
    )  # fmt: skip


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


def _support(unit_id: str,
             boxes: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
             rank: dict[str, int], texts: dict[str, str]) -> str:  # fmt: skip
    """``floor`` or the steps whose tops touch this unit's bottom with overlapping footprints."""
    low, high = boxes[unit_id]
    if low[2] <= _TOUCH_CM:
        return texts["floor"]
    below = sorted(
        rank[other] for other, (o_low, o_high) in boxes.items()
        if other != unit_id and abs(o_high[2] - low[2]) <= _TOUCH_CM
        and min(high[0], o_high[0]) - max(low[0], o_low[0]) > _TOUCH_CM
        and min(high[1], o_high[1]) - max(low[1], o_low[1]) > _TOUCH_CM
    )  # fmt: skip
    return f"{texts['steps.on']} {', '.join(str(r) for r in below)}" if below else "-"


def _summary(plan: LoadPlan,
             boxes: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
             texts: dict[str, str]) -> tuple[tuple[str, str], ...]:  # fmt: skip
    """Vehicle, cargo space, units, mass, payload, volume used and the engine version."""
    units = Counter(plan.unit(p.unit_id).article.gross_mass_kg for p in plan.placements)
    mass = sum(m * n for m, n in units.items())
    length, width, height = plan.vehicle.interior.as_tuple()
    used = sum((h[0] - lo[0]) * (h[1] - lo[1]) * (h[2] - lo[2]) for lo, h in boxes.values())
    total = len(plan.placements) + len(plan.unplaced)
    return (
        (texts["vehicle"], plan.vehicle.name),
        (texts["interior"], f"{number(length)} x {number(width)} x {number(height)} cm"),
        (texts["loaded"], f"{len(plan.placements)} / {total}"),
        (texts["mass"], f"{number(mass)} kg"),
        (texts["payload"], f"{number(plan.vehicle.weights.payload_kg)} kg"),
        (texts["fill"], f"{100 * used / (length * width * height):.1f} %"),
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
        model = LoadDistribution(vehicle, plan.tractor, checked.rules)
    except NotComputableError as error:
        return dataclasses.replace(empty, reason=str(error))
    points = model.curve()
    estimated = {u for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA
                 for u in v.unit_ids}  # fmt: skip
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
