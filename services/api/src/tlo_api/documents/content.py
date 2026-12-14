"""What the load plan document says, independent of its format (DO-01, SI-03, DO-03, AR-07).

:func:`plan_document` turns a plan that the validator accepted into a :class:`PlanDocument`:

- one **step** per placed unit in loading order, with its position, orientation (in words),
  what it rests on and the securing hints for it (SI-03, DO-03);
- the units **not loaded** with their reason (CA-06);
- the **estimated or missing data** (DM-02) and the validator's warnings;
- the **decision-support notice** (AR-07), always.

The renderer (:mod:`tlo_api.documents.pdf`) only lays this out. Nothing here depends on the
time or the machine, so the same plan gives the same document (QL-03).

Example:
    >>> # see services/api/tests/test_documents.py
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Final

from tlo_domain.load_list import Priority
from tlo_domain.plan import LoadPlan, Placement, Severity, ViolationCode
from tlo_validator.geometry import TOLERANCE_CM
from tlo_validator.securing import Hint

from tlo_api.documents.texts import TEXTS, Language
from tlo_api.planning import Checked, PlanStatus

__all__ = ["Box2", "NotDocumentableError", "PlanDocument", "Step", "Unloaded", "number",
           "plan_document"]  # fmt: skip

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
        notice=texts["notice"],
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
