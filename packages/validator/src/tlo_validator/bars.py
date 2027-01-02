"""Locking bars in the rails behind the rear faces of the load (AR-06, AR-03, ADR-0084).

The validator's own reading (ADR-0004): from its own voids (:func:`tlo_validator.securing.
find_gaps`), centres of gravity and contact chains it derives which units need a locking bar
behind them, at which rail heights the bar can bear on them and the force it must take. It
compares that with the plan's equipment list; it never reads a listed reason to decide.

- **Trigger (section 3).** A vehicle with rails (``has_rails``; a bar count alone means clamping
  bars, which are not listed), a void towards the doors above ``max_gap_cm`` behind a unit, to
  the next unit, the rear wall or a bulkhead's front face. A lying cylinder rolling along the
  length gets chocks instead. A top-over strap does not exempt the unit.
- **Section (rule 7).** The bar needs a void at least ``securing.locking_bar_section_cm`` deep;
  without that value, a void above ``stowage.void_dunnage_bag_max_cm``, and half of it is taken
  as the half section ``s``. Without either value no bar is derived.
- **Group (rule 4).** The bar stands at the rearmost rear face ``x_bar``; the candidates whose
  rear face lies within ``max_gap_cm`` of it are added from the floor up while their common
  height band stays non-empty. The rest form further bars.
- **Band (rule 5).** A rail at height ``h`` bears on a unit when ``z_low + s <= h <= z_top - s``
  and ``h`` is at or above the unit's centre of gravity (conservative for every unit, so that
  engine and validator agree without the support geometry of the tipping rule).
- **Rail (rule 6).** With declared rail heights, the highest declared rail in the band; none in
  the band means no bar. Without declared heights the bar is conditional (DM-03).
- **Fit (rule 7).** The full-width slab from ``x_bar`` to ``x_bar`` plus the section, over the
  band widened by ``s``, holds no unit and no bulkhead, and lies inside the body.
- **Force (section 4).** ``g x sum(m_high) x max(0, c_rear - mu x f_mu x c_z)`` over the bar's
  units, the units pushing on them through rearward contacts and the units resting on those. No
  capacity is claimed: the crew checks the bars' rated blocking capacity.

The result is decision support to be checked by a trained person (AR-07).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from tlo_domain.plan import (
    EdgePurpose,
    EquipmentKind,
    LoadPlan,
    Severity,
    Violation,
    ViolationCode,
)
from tlo_domain.rules import RuleSet

from tlo_validator.axles import unit_centre_of_gravity
from tlo_validator.edges import edge_purpose
from tlo_validator.geometry import TOLERANCE_CM, extents
from tlo_validator.securing import (
    STANDARD_GRAVITY_M_S2,
    Direction,
    _carried,
    _Chains,
    _face_load,
    _friction,
    _Placed,
    _rolling_axis,
    _slabs,
    _value,
    find_gaps,
)
from tlo_validator.stacking import _Unit

__all__ = [
    "BarDerivation",
    "LockingBar",
    "check_locking_bars",
    "listed_bar",
    "listed_bars",
    "listed_valid_units",
    "required_locking_bars",
]

_REFS: Final = "AR-06, AR-03"

#: Unit identifiers a message names before "and N more": a message stays within its 1000
#: characters however many units a bar bears on (T17); ``unit_ids`` keeps them all.
_NAMED: Final = 5

#: The longest message a finding carries (``Violation.message``).
_MESSAGE_MAX: Final = 1000

#: The most units one equipment item names (``EquipmentItem.unit_ids``).
_MAX_UNITS: Final = 500

#: Bucket length along x of the index the bar's slab is tested against (cm, T17).
_BUCKET_CM: Final = 50.0


def _named(ids: Sequence[str]) -> str:
    """Up to :data:`_NAMED` identifiers, then how many more."""
    shown = ", ".join(ids[:_NAMED])
    rest = len(ids) - _NAMED
    return f"{shown} and {rest} more" if rest > 0 else shown


@dataclass(frozen=True)
class LockingBar:
    """A locking bar the validator derives (ADR-0084): where it goes and what it must take.

    Attributes:
        unit_ids: The units whose rear faces it bears on, by loading rank.
        x_cm: Its front face: the rearmost rear face of its units (cm from the headboard).
        low_cm: Lowest rail height at which it bears on every unit (cm above the floor).
        high_cm: Highest such rail height (cm).
        rail_cm: The highest declared rail in the band, ``None`` when heights are undeclared.
        force_n: The force it must take (N), ``None`` without ``rearward_g`` (DM-03).
        spreader_board: True when a unit's packaging or fragility needs a board (ADR-0083 rule 3).
        after_rank: The highest loading rank of its units: it is set after that step.
        assumed_centre: The units whose centre of gravity is not declared and is taken at
            mid-height (DM-03): the bar then goes at the upper end of the band.
    """

    unit_ids: tuple[str, ...]
    x_cm: float
    low_cm: float
    high_cm: float
    rail_cm: float | None
    force_n: float | None
    spreader_board: bool
    after_rank: int
    assumed_centre: tuple[str, ...] = ()


@dataclass(frozen=True)
class BarDerivation:
    """The validator's locking bars of a plan and why a void behind a unit gets none.

    Attributes:
        bars: The derived bars, rearmost first.
        why_not: For each unit with a void towards the doors above ``max_gap_cm`` and no derived
            bar, why not ("no rails declared", "no rail in its height band", ...).
        missing: The missing rule-set values that stop any bar, else ``None``.
        voids: The rearward void behind each candidate unit (cm).
    """

    bars: tuple[LockingBar, ...]
    why_not: Mapping[str, str]
    missing: str | None
    voids: Mapping[str, float]
    #: The measuring context and the trigger-only reasons, so that the listed bars are read
    #: without building the context again (T17).
    reading: tuple[_Context, dict[str, str], str | None] | None = field(
        default=None, repr=False, compare=False
    )

    @property
    def covered(self) -> frozenset[str]:
        """The units a derived bar bears on."""
        return frozenset(uid for bar in self.bars for uid in bar.unit_ids)


@dataclass(frozen=True)
class _Context:
    """What every bar of the plan is measured with."""

    plan: LoadPlan
    placed: dict[str, _Placed]
    chains: _Chains
    carried: dict[str, list[str]]
    single_cm: float
    section_cm: float
    half_cm: float
    ranks: dict[str, int]
    voids: dict[str, float]
    #: Units by x bucket of :data:`_BUCKET_CM`: the slab test reads only the buckets it meets.
    buckets: dict[int, list[_Placed]]

    def near(self, x0: float, x1: float) -> list[_Placed]:
        """Every unit whose x range may meet ``[x0, x1]``, once each, in a fixed order."""
        seen: dict[str, _Placed] = {}
        for key in range(math.floor(x0 / _BUCKET_CM), math.floor(x1 / _BUCKET_CM) + 1):
            for unit in self.buckets.get(key, ()):
                seen.setdefault(unit.label, unit)
        return list(seen.values())


def _buckets(placed: Sequence[_Placed]) -> dict[int, list[_Placed]]:
    found: dict[int, list[_Placed]] = {}
    for unit in placed:
        first = math.floor(unit.box.low[0] / _BUCKET_CM)
        for key in range(first, math.floor(unit.box.high[0] / _BUCKET_CM) + 1):
            found.setdefault(key, []).append(unit)
    return found


def _placed(plan: LoadPlan) -> list[_Placed]:
    by_label = {p.unit_id: p for p in plan.placements}
    units = [_Unit(box, by_label[box.label], plan.unit(box.label).article)
             for box in extents(plan)]  # fmt: skip
    return [_Placed(u, unit_centre_of_gravity(plan, u.placement)) for u in units]


def _section(rules: RuleSet) -> tuple[float, float, float] | str:
    """``(minimum void, section, half section)`` of a bar (cm), or the missing values."""
    section = _value(rules.securing.locking_bar_section_cm)
    if section is not None:
        return section - TOLERANCE_CM, section, section / 2
    dunnage = _value(rules.stowage.void_dunnage_bag_max_cm)
    if dunnage is None:
        return ("the rule set needs securing.locking_bar_section_cm or "
                "stowage.void_dunnage_bag_max_cm (DM-03)")  # fmt: skip
    # Without a sourced section, only voids a dunnage bag cannot fill; half of it as s.
    return dunnage + TOLERANCE_CM, dunnage, dunnage / 2


def _band(units: Sequence[_Placed], half_cm: float) -> tuple[float, float]:
    """The rail heights at which a bar bears on every unit, at or above each centre (cm)."""
    low = max(max(u.box.low[2] + half_cm, u.centre[2]) for u in units)
    high = min(u.box.high[2] - half_cm for u in units)
    return low, high


def _bar_of(ctx: _Context, labels: Sequence[str], rules: RuleSet) -> LockingBar | str:
    """The bar behind these units, or why it cannot be set (ADR-0084 section 3)."""
    units = [ctx.placed[u] for u in labels]
    x_bar = max(u.box.high[0] for u in units)
    if any(u.box.high[0] < x_bar - ctx.single_cm - TOLERANCE_CM for u in units):
        return (f"their rear faces lie more than {ctx.single_cm:g} cm apart, so the bar does not "
                "bear on all of them")  # fmt: skip
    low, high = _band(units, ctx.half_cm)
    if low > high + TOLERANCE_CM:
        return "no rail height reaches all of them at or above their centre of gravity"
    heights = ctx.plan.vehicle.equipment.rail_heights_cm
    rail = None
    if heights:
        inside = [h for h in heights if low - TOLERANCE_CM <= h <= high + TOLERANCE_CM]
        if not inside:
            return ("their band lies below the lowest rail" if high < heights[0]
                    else "no declared rail lies in their height band")  # fmt: skip
        rail = inside[-1]
    end = x_bar + ctx.section_cm
    if end > ctx.plan.vehicle.interior.length_cm + TOLERANCE_CM:
        return "no room for the bar before the rear wall"
    z0, z1 = low - ctx.half_cm, high + ctx.half_cm
    for other in ctx.near(x_bar, end):
        box = other.box
        if (min(box.high[0], end) - max(box.low[0], x_bar) > TOLERANCE_CM
                and min(box.high[2], z1) - max(box.low[2], z0) > TOLERANCE_CM):  # fmt: skip
            return f"no room for the bar: {other.label} stands where it would go"
    for label, front, back in _slabs(ctx.plan):
        if min(back, end) - max(front, x_bar) > TOLERANCE_CM:
            return f"no room for the bar before bulkhead {label}"
    # A forbidden zone (a wheel arch, the refrigeration unit, a door clearance) interrupts the
    # rail or the way: the bar cannot be set across it.
    for zone in ctx.plan.vehicle.zones:
        if not zone.forbidden:
            continue
        lo, hi = zone.region.origin.as_tuple(), zone.region.max_corner_cm
        if (min(hi[0], end) - max(lo[0], x_bar) > TOLERANCE_CM
                and min(hi[2], z1) - max(lo[2], z0) > TOLERANCE_CM):  # fmt: skip
            return f"no room for the bar: zone {zone.label} lies where it would go"
    c = _value(rules.accelerations.rearward_g)
    force = None
    if c is not None:
        members = _face_load(list(ctx.placed.values()), list(labels), ctx.chains,
                             Direction.REARWARD, ctx.carried)  # fmt: skip
        mass = math.fsum(ctx.placed[m].unit.article.mass_band_kg[1] for m in members)
        force = STANDARD_GRAVITY_M_S2 * mass * max(0.0, c - _friction(ctx.plan, rules))
    spreader = any(edge_purpose(u.unit.article) is not EdgePurpose.STRAP for u in units)
    ordered = tuple(sorted(labels, key=lambda u: (ctx.ranks[u], u)))
    assumed = tuple(u for u in ordered if ctx.plan.unit(u).article.center_of_gravity is None)
    return LockingBar(ordered, x_bar, low, high, rail, force, spreader,
                      max(ctx.ranks[u] for u in labels), assumed)  # fmt: skip


def _context(plan: LoadPlan, rules: RuleSet) -> tuple[_Context, dict[str, str], str | None]:
    """The measuring context, the units without a bar so far, and missing values."""
    placed = _placed(plan)
    by_label = {p.label: p for p in placed}
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    headboard = _value(rules.stowage.max_headboard_gap_cm) or 0.0
    chains = _Chains(placed, plan.vehicle, headboard, _slabs(plan))
    single = _value(rules.stowage.max_gap_cm)
    section = _section(rules)
    why: dict[str, str] = {}
    voids: dict[str, float] = {}
    missing = None
    if single is not None:
        for gap in find_gaps(plan, single):
            if gap.direction is Direction.REARWARD:
                voids[gap.unit_id] = gap.size_cm
    if single is None:
        missing = "the rule set needs stowage.max_gap_cm (DM-03)"
    elif isinstance(section, str):
        missing = section
    minimum, length, half = (0.0, 0.0, 0.0) if isinstance(section, str) else section
    ctx = _Context(plan, by_label, chains, _carried(placed), single or 0.0, length, half, ranks,
                   voids, _buckets(placed))  # fmt: skip
    for label, size in voids.items():
        if not plan.vehicle.equipment.has_rails:
            why[label] = "no rails declared"
        elif missing is not None:
            why[label] = missing
        elif _rolling_axis(by_label[label].unit) == 0:
            why[label] = "a lying cylinder rolls: chocks"
        elif size < minimum:
            why[label] = f"a {size:.0f} cm void is too small for a bar"
    return ctx, why, missing


def required_locking_bars(plan: LoadPlan, rules: RuleSet) -> BarDerivation:
    """The locking bars the plan needs on the full load (AR-06, AR-03, ADR-0084).

    Args:
        plan: The plan.
        rules: The resolved rule set (voids, section, accelerations, friction).

    Returns:
        The derived bars, rearmost first, and why every other unit with a void towards the
        doors gets none.

    Example:
        Two pallets side by side with a 60 cm void behind them in a box body with rails at
        95 cm give one bar naming both, in the rail at 95 cm.
    """
    if not plan.vehicle.equipment.has_rails:
        # No bar is ever possible: only the voids and their reason, without the chains.
        single = _value(rules.stowage.max_gap_cm)
        voids = {
            g.unit_id: g.size_cm
            for g in (find_gaps(plan, single) if single is not None else ())
            if g.direction is Direction.REARWARD
        }
        return BarDerivation((), dict.fromkeys(voids, "no rails declared"), None, voids)
    ctx, why, missing = _context(plan, rules)
    return _derive(ctx, why, missing, rules)


def _derive(ctx: _Context, why: dict[str, str], missing: str | None,
            rules: RuleSet) -> BarDerivation:  # fmt: skip
    order = sorted((ctx.placed[u] for u in ctx.voids if u not in why),
                   key=lambda p: (-p.box.high[0], ctx.ranks[p.label], p.label))  # fmt: skip
    trigger = dict(why)  # the listed bars are read against the trigger's reasons only
    heights = ctx.plan.vehicle.equipment.rail_heights_cm
    done: set[str] = set()
    bars: list[LockingBar] = []
    start = 0
    while start < len(order):
        if order[start].label in done:
            start += 1
            continue
        x_bar = order[start].box.high[0]
        # The list runs from the rearmost face forwards: the flush units are a prefix of it.
        flush = []
        for p in order[start:]:
            if p.box.high[0] < x_bar - ctx.single_cm - TOLERANCE_CM:
                break
            if p.label not in done:
                flush.append(p)
        group: list[_Placed] = []
        low, high = -math.inf, math.inf
        for p in sorted(flush, key=lambda p: (p.box.low[2], -p.box.high[2], ctx.ranks[p.label],
                                              p.label)):  # fmt: skip
            # The band of the group narrowed by this unit, without re-reading the group.
            p_low, p_high = _band((p,), ctx.half_cm)
            new_low, new_high = max(low, p_low), min(high, p_high)
            # With declared rails, a unit joins only while a rail stays in the band: a tall
            # neighbour must not cost the others the rail they share.
            if new_low <= new_high + TOLERANCE_CM and (
                not heights
                or any(new_low - TOLERANCE_CM <= h <= new_high + TOLERANCE_CM for h in heights)
            ):
                group.append(p)
                low, high = new_low, new_high
        if not group:  # the rearmost unit alone has no band (or no rail in it): it gets none
            first = order[start]
            done.add(first.label)
            alone = _bar_of(ctx, [first.label], rules)
            why[first.label] = (
                alone
                if isinstance(alone, str)
                else "no rail height reaches it at or above its centre of gravity"
            )
            continue
        # At most as many units as an equipment item names, as the engine splits them.
        labels = [p.label for p in group[:_MAX_UNITS]]
        bar = _bar_of(ctx, labels, rules)
        if isinstance(bar, str):
            for label in labels:
                why[label] = bar
        else:
            bars.append(bar)
        done.update(labels)
    return BarDerivation(tuple(bars), why, missing, ctx.voids, (ctx, trigger, missing))


def _cm(value: float) -> str:
    return f"{value:.1f}" if value != round(value) else f"{value:.0f}"


def _band_text(bar: LockingBar) -> str:
    """The band rounded inwards, never wider than checked; one decimal if that inverts it."""
    low, high = math.ceil(bar.low_cm - 1e-9), math.floor(bar.high_cm + 1e-9)
    if low > high:
        low_1 = math.ceil(bar.low_cm * 10 - 1e-9) / 10
        high_1 = math.floor(bar.high_cm * 10 + 1e-9) / 10
        if low_1 > high_1:  # narrower than 0.1 cm: one height, never an inverted range
            return f"{_cm(low_1)} and {_cm(low_1)}"
        return f"{_cm(low_1)} and {_cm(high_1)}"
    return f"{low} and {high}"


def _rail_text(bar: LockingBar) -> str:
    if bar.rail_cm is not None:
        return (f"in the side-wall rails at {bar.rail_cm:g} cm (the highest rail between "
                f"{_band_text(bar)} cm)")  # fmt: skip
    return (
        f"in a side-wall rail between {_band_text(bar)} cm above the floor, if there is one "
        "(rail heights not declared, DM-03); otherwise timber bracing"
    )


def _required_text(bar: LockingBar) -> str:
    """The required action, naming the units while it fits in a message (T17)."""
    text = _required_text_with(bar, _named)
    if len(text) <= _MESSAGE_MAX:
        return text
    # Long identifiers: the units are counted; ``unit_ids`` keeps them all.
    counted = _required_text_with(bar, lambda ids: f"{len(ids)} units (see the listed bar)")
    if len(counted) <= _MESSAGE_MAX:
        return counted
    # Last resort: without the centre-of-gravity sentence (the bar keeps the flag itself).
    return _required_text_with(
        bar, lambda ids: f"{len(ids)} units (see the listed bar)", centre=False
    )[:_MESSAGE_MAX]


def _required_text_with(bar: LockingBar, name: Callable[[Sequence[str]], str],
                        centre: bool = True) -> str:  # fmt: skip
    # Rounded up: the printed force is never below the computed one (ADR-0084 section 8).
    force = ("the force it must take cannot be sized: the rule set lacks "
             "accelerations.rearward_g (DM-03)" if bar.force_n is None else
             f"together, the bars set here must take {math.ceil(bar.force_n / 10 - 1e-9)} daN: "
             "the rated blocking capacity (BC) on their labels must add up to at least that "
             "(if one bar is rated lower, set more bars in other rails at this position or lash "
             "the row directly); check the rail's rating")  # fmt: skip
    board = (" Put a spreader board between the bar and the rear faces: the packaging does not "
             "take a line load." if bar.spreader_board else "")  # fmt: skip
    note = (f" The centre of gravity of {name(bar.assumed_centre)} is not declared and is "
            "taken at mid-height (DM-03): set the bar at the upper end of the band."
            if bar.assumed_centre and centre else "")  # fmt: skip
    return (f"Set a locking bar {_rail_text(bar)}, against the rear faces of "
            f"{name(bar.unit_ids)} at {bar.x_cm:.0f} cm from the headboard, after step "
            f"{bar.after_rank}: inserted fully at both ends and locked, with no play; {force}. "
            f"No capacity is claimed by this plan.{board}{note} Re-check after the first "
            f"kilometres (AR-06, AR-03, AR-07).")  # fmt: skip


def _violation(code: ViolationCode, message: str, unit_ids: tuple[str, ...] = (), *,
               severity: Severity = Severity.ERROR, **values: object) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids, **values})  # fmt: skip


def _listed(ctx: _Context, why: Mapping[str, str], missing: str | None,
            unit_ids: Sequence[str], rules: RuleSet) -> LockingBar | str:  # fmt: skip
    if missing is not None:
        return missing
    for uid in unit_ids:
        if uid not in ctx.voids:
            return f"{uid} has no void towards the doors above {ctx.single_cm:g} cm"
        # Only the trigger's reasons are in ``why`` (from _context): a unit the derived grouping
        # left out for its band or fit may still suit the listed grouping, which _bar_of decides.
        if uid in why:
            return f"{uid}: {why[uid]}"
    return _bar_of(ctx, list(unit_ids), rules)


def listed_bar(plan: LoadPlan, rules: RuleSet, unit_ids: Sequence[str]) -> LockingBar | str:
    """The validator's reading of one listed bar, or why it cannot be used as listed.

    Args:
        plan: The plan.
        rules: The resolved rule set.
        unit_ids: The units the listed bar names.

    Returns:
        The bar with its band, rail and force, or the reason it is invalid.
    """
    ctx, why, missing = _context(plan, rules)
    return _listed(ctx, why, missing, unit_ids, rules)


def listed_bars(plan: LoadPlan, rules: RuleSet) -> tuple[LockingBar | str, ...]:
    """The validator's reading of every listed bar, in the list's order (for the display).

    Args:
        plan: The plan.
        rules: The resolved rule set.

    Returns:
        One bar or reason per listed ``locking_bar`` item.
    """
    ctx, why, missing = _context(plan, rules)
    return tuple(_listed(ctx, why, missing, item.unit_ids, rules) for item in plan.equipment
                 if item.kind is EquipmentKind.LOCKING_BAR)  # fmt: skip


def listed_valid_units(plan: LoadPlan, rules: RuleSet,
                       derivation: BarDerivation) -> frozenset[str]:  # fmt: skip
    """The units a valid listed bar bears on: the void message points to it (ADR-0084 §7).

    Args:
        plan: The plan.
        rules: The resolved rule set.
        derivation: :func:`required_locking_bars` of the plan.

    Returns:
        The units of every listed bar the validator can set, empty without one.
    """
    listed = [e for e in plan.equipment if e.kind is EquipmentKind.LOCKING_BAR]
    if not listed or derivation.reading is None:
        return frozenset()
    ctx, why, missing = derivation.reading
    return frozenset(uid for item in listed
                     if not isinstance(_listed(ctx, why, missing, item.unit_ids, rules), str)
                     for uid in item.unit_ids)  # fmt: skip


def check_locking_bars(plan: LoadPlan, rules: RuleSet,
                       derivation: BarDerivation | None = None) -> list[Violation]:  # fmt: skip
    """Compare the listed locking bars with the validator's own (AR-06, AR-03, ADR-0084).

    Args:
        plan: The plan.
        rules: The resolved rule set.
        derivation: :func:`required_locking_bars` of the plan, if already computed.

    Returns:
        ``equipment`` errors for a unit that needs a bar and is named by no valid listed bar
        and for a listed bar that cannot be used as listed; a ``locking_bar_required`` warning
        per valid listed bar with its rail, force and conditions, and one when the vehicle
        carries fewer bars than the plan uses.
    """
    derived = derivation if derivation is not None else required_locking_bars(plan, rules)
    listed = [e for e in plan.equipment if e.kind is EquipmentKind.LOCKING_BAR]
    found: list[Violation] = []
    covered: set[str] = set()
    if not listed:
        readings: tuple[LockingBar | str, ...] = ()
    elif derived.reading is not None:
        ctx, why, missing = derived.reading
        readings = tuple(_listed(ctx, why, missing, item.unit_ids, rules) for item in listed)
    else:
        readings = listed_bars(plan, rules)
    for item, bar in zip(listed, readings, strict=True):
        if isinstance(bar, str):
            found.append(_violation(ViolationCode.EQUIPMENT,
                                    f"the locking bar listed behind {_named(item.unit_ids)} "
                                    f"cannot be used as listed: {bar} ({_REFS})",
                                    item.unit_ids))  # fmt: skip
            continue
        covered.update(item.unit_ids)
        found.append(_violation(ViolationCode.LOCKING_BAR_REQUIRED, _required_text(bar),
                                bar.unit_ids, severity=Severity.WARNING,
                                measured=bar.force_n,
                                unit_of_measure=None if bar.force_n is None else "N"))  # fmt: skip
    for bar in derived.bars:
        uncovered = tuple(u for u in bar.unit_ids if u not in covered)
        if uncovered:
            voids = _named([f"{derived.voids[u]:.0f}" for u in uncovered])
            found.append(_violation(ViolationCode.EQUIPMENT,
                                    f"no locking bar listed behind {_named(uncovered)}: a void "
                                    f"of {voids} cm towards the doors on a vehicle with rails, "
                                    f"and a bar fits ({_REFS})", uncovered))  # fmt: skip
    used = sum(1 for bar in readings if not isinstance(bar, str))
    on_board = plan.vehicle.equipment.locking_bar_count
    if used > on_board:
        # Counted per bar position: a position whose force exceeds one bar's rating needs more.
        text = (f"no locking bars declared on board: bring at least {used}, one per position"
                if on_board == 0 else
                f"the plan sets locking bars at {used} positions; the vehicle declares "
                f"{on_board}: bring at least {used - on_board} more")  # fmt: skip
        found.append(_violation(ViolationCode.LOCKING_BAR_REQUIRED, f"{text} ({_REFS}, AR-07)",
                                severity=Severity.WARNING, measured=float(used),
                                limit=float(on_board), unit_of_measure="bars"))  # fmt: skip
    return found
