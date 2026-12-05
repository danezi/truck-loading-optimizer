"""Load lists: lines, stops, priorities and their expansion into expanded units.

Requirements: LI-01, LI-04, LI-05, SA-06, SA-07.

A :class:`LoadList` is what a user or an import delivers: free lines, each with an article, a
quantity and remarks (LI-01), grouped by stop, customer or room (LI-04), with a priority
(SA-06), optional position wishes (SA-07) and, for objects that can be dismantled, the parts of
the dismantled form (LI-05).

The optimizer does not place lines but individual items. :meth:`LoadList.expand` turns the list
into :class:`ExpandedUnit` values (not to be confused with an article's shape) in a fixed order
with stable identifiers, so that the same list always gives the same units in the same order
(OP-05). A list expands to at most :data:`MAX_UNITS` units, so that a hostile or mistaken input
cannot exhaust memory.

Stops are numbered in delivery order: stop 1 is unloaded first, so it is loaded last, near the
doors. Sequence numbers may have gaps, and stops no line uses are allowed. Whether a plan
respects the order is a rule of the engine and the validator (LI-04, ADR-0004); this module
only guarantees that every unit names an existing stop.

Identifiers are case-sensitive (``S1`` and ``s1`` are two stops), at most 64 characters, and
never contain ``/``, which separates the parts of a unit identifier.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.article import Article
from tlo_domain.base import DomainModel, Label

__all__ = [
    "MAX_UNITS",
    "DismantledPart",
    "ExpandedUnit",
    "LineVariant",
    "LoadLine",
    "LoadList",
    "LoadListExpansionError",
    "PositionWish",
    "Priority",
    "Stop",
]

#: Largest number of units a list may expand to. The performance target is 500 items per plan
#: (NF-03); the cap leaves a wide margin while bounding memory and computing time.
MAX_UNITS = 10_000

#: Largest quantity on one line.
_MAX_QUANTITY = MAX_UNITS

#: Separator of the parts of a unit identifier.
_SEP = "/"


class LoadListExpansionError(ValueError):
    """Raised when a list cannot be expanded: unknown line, no dismantled form, too many units."""


class Priority(StrEnum):
    """How much a line must be loaded (SA-06).

    ``mandatory`` lines must all be loaded, or the plan is reported as incomplete; ``desired``
    lines are loaded before ``optional`` ones.
    """

    MANDATORY = "mandatory"
    DESIRED = "desired"
    OPTIONAL = "optional"


class PositionWish(StrEnum):
    """A desired position of the units of a line (SA-07). Wishes are soft constraints."""

    ON_FLOOR = "on_floor"
    ON_TOP = "on_top"
    NEAR_DOORS = "near_doors"
    LEFT_SIDE = "left_side"
    RIGHT_SIDE = "right_side"


#: Wishes that cannot hold for the same unit at the same time.
_CONFLICTING_WISHES = (
    frozenset({PositionWish.ON_FLOOR, PositionWish.ON_TOP}),
    frozenset({PositionWish.LEFT_SIDE, PositionWish.RIGHT_SIDE}),
)

#: An identifier: letters, digits and ``. _ : -``, at most 64 characters, never ``/``.
Identifier = Annotated[str, Strict(), Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]

Quantity = Annotated[int, Strict(), Field(ge=1, le=_MAX_QUANTITY)]
StopSequence = Annotated[int, Strict(), Field(ge=1, le=1000)]


class Stop(DomainModel):
    """A delivery stop. ``sequence`` 1 is the first stop to be unloaded."""

    id: Identifier
    sequence: StopSequence
    name: Label | None = None


class DismantledPart(DomainModel):
    """One part of the dismantled form of an object (LI-05), e.g. a bed frame side."""

    article: Article
    quantity: Annotated[int, Strict(), Field(ge=1, le=1000)] = 1


#: The value of one unit in the client's own currency (CA-04), never negative.
UnitValue = Annotated[float, Strict(), Field(ge=0, le=1e12, allow_inf_nan=False)]


class LineVariant(StrEnum):
    """Which form of a line is loaded (LI-05)."""

    ASSEMBLED = "assembled"
    DISMANTLED = "dismantled"


class LoadLine(DomainModel):
    """One line of a load list (LI-01): an article, a quantity and how to treat it.

    ``group`` is a free grouping such as a customer or a room (LI-04). ``dismantled_parts``
    describe the object taken apart; the engine decides whether dismantling is needed and says
    so (LI-05). The default priority is ``mandatory``: a line nobody marked as optional must be
    loaded or reported. ``value`` is the worth of one unit in the client's own currency, used
    only by the value objective (CA-04); it never affects a safety rule.
    """

    id: Identifier
    article: Article
    quantity: Quantity = 1
    stop_id: Identifier | None = None
    group: Label | None = None
    priority: Priority = Priority.MANDATORY
    value: UnitValue | None = None
    position_wishes: tuple[PositionWish, ...] = ()
    remarks: Annotated[str, Strict(), Field(max_length=1000)] | None = None
    dismantled_parts: tuple[DismantledPart, ...] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        wishes = set(self.position_wishes)
        if len(wishes) != len(self.position_wishes):
            raise ValueError(f"line {self.id}: position wishes must not repeat")
        for pair in _CONFLICTING_WISHES:
            if pair <= wishes:
                names = " and ".join(sorted(pair))
                raise ValueError(f"line {self.id}: position wishes {names} contradict each other")
        if self.dismantled_parts is not None and not self.dismantled_parts:
            raise ValueError(f"line {self.id}: a dismantled form needs at least one part")
        return self

    def unit_count(self, dismantled: bool) -> int:
        """Number of units this line expands to, assembled or dismantled."""
        if not dismantled or self.dismantled_parts is None:
            return self.quantity
        return self.quantity * sum(part.quantity for part in self.dismantled_parts)


class ExpandedUnit(DomainModel):
    """One physical item to place, produced by :meth:`LoadList.expand`.

    ``id`` is stable: ``<line>/<n>`` for the n-th unit of a line (1-based) and
    ``<line>/<n>/<part>/<m>`` for the m-th copy of part ``part`` of the n-th dismantled object.
    ``remarks`` carries the handling notes of the line to the step card. ``value`` is the line's
    value of one unit for an assembled unit; a dismantled part has none (the object is worth its
    value only when all its parts travel).
    """

    id: Annotated[str, Strict(), Field(min_length=3, max_length=300)]
    line_id: Identifier
    article: Article
    stop_id: Identifier | None
    stop_sequence: StopSequence | None
    group: Label | None
    priority: Priority
    position_wishes: tuple[PositionWish, ...]
    value: UnitValue | None = None
    remarks: Annotated[str, Strict(), Field(max_length=1000)] | None
    variant: LineVariant

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.stop_id is None) != (self.stop_sequence is None):
            raise ValueError(f"unit {self.id}: stop_id and stop_sequence go together")
        parts = self.id.split(_SEP)
        expected = 2 if self.variant is LineVariant.ASSEMBLED else 4
        if parts[0] != self.line_id or len(parts) != expected:
            raise ValueError(f"unit {self.id}: id does not match line {self.line_id} and variant")
        if not all(p.isdecimal() and not p.startswith("0") for p in parts[1:]):
            raise ValueError(f"unit {self.id}: unit numbers must be positive integers")
        return self


class LoadList(DomainModel):
    """A load list: stops and lines (LI-01, LI-04).

    Stops must have unique identifiers and unique sequence numbers. When the list has stops,
    every line must name one of them; a list without stops has a single destination. The
    assembled list may not exceed :data:`MAX_UNITS` units.

    Example:
        >>> from tlo_domain.article import BoxShape
        >>> from tlo_domain.geometry import Dimensions
        >>> box = Article(
        ...     reference="MB", designation="Moving box", gross_mass_kg=15,
        ...     shape=BoxShape(size=Dimensions(length_cm=60, width_cm=40, height_cm=40)),
        ... )
        >>> units = LoadList(name="Move", lines=(LoadLine(id="boxes", article=box, quantity=2),))
        >>> [u.id for u in units.expand()]
        ['boxes/1', 'boxes/2']
    """

    name: Label
    stops: tuple[Stop, ...] = Field(default=(), max_length=1000)
    lines: tuple[LoadLine, ...] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        stop_ids = [s.id for s in self.stops]
        if len(set(stop_ids)) != len(stop_ids):
            raise ValueError("stop identifiers must be unique")
        sequences = [s.sequence for s in self.stops]
        if len(set(sequences)) != len(sequences):
            raise ValueError("stop sequence numbers must be unique")
        line_ids = [line.id for line in self.lines]
        if len(set(line_ids)) != len(line_ids):
            raise ValueError("line identifiers must be unique")
        known = set(stop_ids)
        for line in self.lines:
            if line.stop_id is not None and line.stop_id not in known:
                raise ValueError(f"line {line.id} refers to an unknown stop {line.stop_id}")
            if self.stops and line.stop_id is None:
                raise ValueError(f"line {line.id} needs a stop: the list has stops")
        total = sum(line.quantity for line in self.lines)
        if total > MAX_UNITS:
            raise ValueError(f"the list has {total} units; at most {MAX_UNITS} are accepted")
        return self

    def ordered_stops(self) -> tuple[Stop, ...]:
        """Stops in delivery order (first to unload first)."""
        return tuple(sorted(self.stops, key=lambda s: s.sequence))

    def expand(self, dismantle: frozenset[str] = frozenset()) -> tuple[ExpandedUnit, ...]:
        """Turn the list into individual units, deterministically (OP-05).

        Units come in list order, line by line, unit by unit; the parts of a dismantled object
        follow each other in part order. The same list and the same ``dismantle`` set always
        give the same units with the same identifiers in the same order.

        Args:
            dismantle: Identifiers of lines to load in their dismantled form (LI-05).

        Returns:
            The expanded units.

        Raises:
            LoadListExpansionError: If ``dismantle`` names an unknown line or a line without a
                dismantled form, or if the result would exceed :data:`MAX_UNITS` units.
        """
        by_id = {line.id: line for line in self.lines}
        for line_id in sorted(dismantle):
            line = by_id.get(line_id)
            if line is None:
                raise LoadListExpansionError(f"cannot dismantle unknown line {line_id}")
            if line.dismantled_parts is None:
                raise LoadListExpansionError(f"line {line_id} has no dismantled form")
        # Count first, so that an oversized request fails before any unit is built.
        total = sum(line.unit_count(line.id in dismantle) for line in self.lines)
        if total > MAX_UNITS:
            raise LoadListExpansionError(
                f"the list would expand to {total} units; at most {MAX_UNITS} are accepted"
            )
        sequence = {s.id: s.sequence for s in self.stops}

        def unit(line: LoadLine, unit_id: str, item: Article, variant: LineVariant) -> ExpandedUnit:
            return ExpandedUnit(
                id=unit_id,
                line_id=line.id,
                article=item,
                stop_id=line.stop_id,
                stop_sequence=sequence[line.stop_id] if line.stop_id is not None else None,
                group=line.group,
                priority=line.priority,
                position_wishes=line.position_wishes,
                remarks=line.remarks,
                variant=variant,
                value=line.value if variant is LineVariant.ASSEMBLED else None,
            )

        units: list[ExpandedUnit] = []
        for line in self.lines:
            parts = line.dismantled_parts if line.id in dismantle else None
            for n in range(1, line.quantity + 1):
                base = f"{line.id}{_SEP}{n}"
                if parts is None:
                    units.append(unit(line, base, line.article, LineVariant.ASSEMBLED))
                    continue
                for p, part in enumerate(parts, start=1):
                    for m in range(1, part.quantity + 1):
                        part_id = f"{base}{_SEP}{p}{_SEP}{m}"
                        units.append(unit(line, part_id, part.article, LineVariant.DISMANTLED))
        return tuple(units)
