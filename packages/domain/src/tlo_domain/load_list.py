"""Load lists: lines, stops, priorities and their expansion into expanded units.

Requirements: LI-01, LI-04, LI-05, SA-06, SA-07, MA-08, ST-05.

A :class:`LoadList` is what a user or an import delivers: free lines, each with an article, a
quantity and remarks (LI-01), grouped by stop, customer or room (LI-04), with a priority
(SA-06), optional position wishes (SA-07), customer requirements (MA-08: loading direction and
accessibility, hard rules, ADR-0065) and, for objects that can be dismantled, the parts of the
dismantled form (LI-05). A line's ``value`` is the declared value of one unit in the list's
``currency``.

The optimizer does not place lines but individual items. :meth:`LoadList.expand` turns the list
into :class:`ExpandedUnit` values (not to be confused with an article's shape) in a fixed order
with stable identifiers, so that the same list always gives the same units in the same order
(OP-05). A list expands to at most :data:`MAX_UNITS` units, so that a hostile or mistaken input
cannot exhaust memory.

Stops are numbered in delivery order: stop 1 is unloaded first, so it is loaded last, near the
doors. Sequence numbers may have gaps, and stops no line uses are allowed. Whether a plan
respects the order is a rule of the engine and the validator (LI-04, ADR-0004); this module
only guarantees that every unit names an existing stop.

The openings in use (ST-05, ADR-0067) say which sides of the vehicle can be opened: at loading
(``LoadList.loading_openings``) and at each stop (``Stop.openings``). Undeclared, only the rear
is used: a side or roof opening is used only where the list says it can be opened.
``LoadList.fork_side_reach_cm`` is how far from the side wall the site's forklift sets a unit
down (ST-03, ADR-0068); undeclared, a standard 120 cm fork arm is assumed.

Identifiers are case-sensitive (``S1`` and ``s1`` are two stops), at most 64 characters, and
never contain ``/``, which separates the parts of a unit identifier.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, Strict, field_validator, model_validator

from tlo_domain.article import Article
from tlo_domain.base import DomainModel, Flag, Label, PositiveN

__all__ = [
    "MAX_UNITS",
    "CustomerRequirements",
    "DismantledPart",
    "ExpandedUnit",
    "Face",
    "Facing",
    "LineVariant",
    "LoadLine",
    "LoadList",
    "LoadListExpansionError",
    "OpeningSide",
    "PositionWish",
    "Priority",
    "SecuringOptions",
    "Stop",
    "Toward",
    "TravelAxis",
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


class Face(StrEnum):
    """A vertical face of an article in its own frame (ADR-0009): the end of its L or W axis.

    ``+L`` is the face at the far end of the length axis as the article is described, ``-L`` the
    opposite one. The top and bottom faces (``±H``) are the business of the orientation rules
    (MA-04), not of a loading direction.
    """

    PLUS_L = "+L"
    MINUS_L = "-L"
    PLUS_W = "+W"
    MINUS_W = "-W"


class Toward(StrEnum):
    """A horizontal direction in the vehicle frame (CLAUDE.md §8).

    ``rear`` is +x (toward the rear end, where the rear doors are when there are any),
    ``front`` -x (the headboard), ``left`` -y and ``right`` +y in driving direction.
    """

    REAR = "rear"
    FRONT = "front"
    LEFT = "left"
    RIGHT = "right"


class TravelAxis(StrEnum):
    """An own horizontal axis of an article that must lie along the direction of travel (x)."""

    L = "L"
    W = "W"


class Facing(DomainModel):
    """A marked face that must point a given way: labels to the rear, fork pockets to a side."""

    face: Face
    toward: Toward


class CustomerRequirements(DomainModel):
    """What the customer requires for the units of a line (MA-08, ADR-0065). Hard rules.

    ``facing``: a face of the article must point ``toward`` a side of the vehicle (labels or
    barcodes to the rear for scanning, the operating side of a machine). ``travel_axis``: an
    own axis must lie along the direction of travel, either way round (long goods, panes on
    edge; keeping a pane on edge also needs ``this_side_up``). ``accessible``: the units must stay
    reachable during the trip without moving any other unit: nothing on top and a free way out
    to a rear or side opening (inspection, customs, sampling).

    A line with a loading direction is never loaded dismantled: the parts have their own axes.

    Example:
        >>> CustomerRequirements(facing=Facing(face=Face.PLUS_L, toward=Toward.REAR)).accessible
        False
    """

    facing: Facing | None = None
    travel_axis: TravelAxis | None = None
    accessible: Flag = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.facing is not None and self.travel_axis is not None:
            along = self.facing.toward in (Toward.REAR, Toward.FRONT)
            same = self.facing.face.value[1] == self.travel_axis.value
            if along != same:
                raise ValueError(f"facing {self.facing.face} {self.facing.toward} contradicts "
                                 f"travel axis {self.travel_axis}")  # fmt: skip
        return self

    @property
    def directed(self) -> bool:
        """True when the requirements fix a loading direction (facing or travel axis)."""
        return self.facing is not None or self.travel_axis is not None


#: ISO 4217 currency code of the declared values, e.g. ``EUR``.
Currency = Annotated[str, Strict(), Field(pattern=r"^[A-Z]{3}$")]

#: An identifier: letters, digits and ``. _ : -``, at most 64 characters, never ``/``.
Identifier = Annotated[str, Strict(), Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]

Quantity = Annotated[int, Strict(), Field(ge=1, le=_MAX_QUANTITY)]
StopSequence = Annotated[int, Strict(), Field(ge=1, le=1000)]


class OpeningSide(StrEnum):
    """A side of the vehicle that can be opened (ST-05, ADR-0067).

    ``rear``, ``left`` and ``right`` name every opening on that wall; ``top`` names every roof
    opening. The names match the ways in and out of the validator (ADR-0061).
    """

    REAR = "rear"
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"


#: The fixed order of the sides: a set is stored in it, so the same sides always give the same
#: output, whatever order the input used (ADR-0005).
_SIDE_ORDER = tuple(OpeningSide)

#: The sides used where nothing is declared (ADR-0067): the rear only, the conservative choice.
REAR_ONLY: tuple[OpeningSide, ...] = (OpeningSide.REAR,)

#: A declared set of sides: at least one, at most the four, no duplicates.
OpeningSides = Annotated[tuple[OpeningSide, ...], Field(min_length=1, max_length=4)]


def _ordered(sides: tuple[OpeningSide, ...] | None) -> tuple[OpeningSide, ...] | None:
    """Refuse duplicates and store the sides in the fixed order (ADR-0005)."""
    if sides is None:
        return None
    if len(set(sides)) != len(sides):
        raise ValueError("each opening side may be named once")
    return tuple(s for s in _SIDE_ORDER if s in sides)


class Stop(DomainModel):
    """A delivery stop. ``sequence`` 1 is the first stop to be unloaded.

    ``openings`` are the sides that can be opened to unload at this stop (ST-05, ADR-0067);
    ``None`` means the rear only.
    """

    id: Identifier
    sequence: StopSequence
    name: Label | None = None
    openings: OpeningSides | None = None

    @field_validator("openings")
    @classmethod
    def _sides(cls, value: tuple[OpeningSide, ...] | None) -> tuple[OpeningSide, ...] | None:
        return _ordered(value)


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
    loaded or reported. ``value`` is the declared worth of one unit in the list's currency
    (MA-08), used only by the value objective (CA-04) and the totals; it never affects a safety
    rule. ``customer_requirements`` are hard rules (MA-08).
    """

    id: Identifier
    article: Article
    quantity: Quantity = 1
    stop_id: Identifier | None = None
    group: Label | None = None
    priority: Priority = Priority.MANDATORY
    value: UnitValue | None = None
    position_wishes: tuple[PositionWish, ...] = ()
    customer_requirements: CustomerRequirements | None = None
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
    value only when all its parts travel). A dismantled part keeps the line's accessibility but
    no loading direction (such a line is never dismantled).
    """

    id: Annotated[str, Strict(), Field(min_length=3, max_length=300)]
    line_id: Identifier
    article: Article
    stop_id: Identifier | None
    stop_sequence: StopSequence | None
    group: Label | None
    priority: Priority
    position_wishes: tuple[PositionWish, ...]
    customer_requirements: CustomerRequirements | None = None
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


class SecuringOptions(DomainModel):
    """How the user secures the load (AR-05, ADR-0079 section 1).

    ``top_over_lashing`` turns on the "secured by lashing" mode: a stack that would tip sideways
    may be held by top-over straps listed in the plan. The user turns it on only after
    confirming that straps of the stated values, edge protectors and tension indicators are on
    hand and that a trained person applies them. ``strap_stf_n`` and ``strap_lc_n`` are the
    user's straps (N); they count only where lower than the rule set (more straps), never for
    the anchors or the clamp force on the load. ``anti_slip_mats`` (only with the lashing mode)
    lets a floor unit be counted with the friction of an anti-slip mat that the plan then lists
    under it (AR-06, ADR-0082).
    """

    top_over_lashing: Flag = False
    strap_stf_n: PositiveN | None = None
    strap_lc_n: PositiveN | None = None
    # The user confirms anti-slip mats are on hand (ADR-0082 rule 1). Written only when true,
    # so that load lists and plans stored before P2.30 keep their bytes.
    anti_slip_mats: Flag = Field(default=False, exclude_if=lambda v: v is False)

    @model_validator(mode="after")
    def _tension_within_capacity(self) -> Self:
        """A strap's standard tension force cannot exceed its lashing capacity (EN 12195-2)."""
        if (
            self.strap_stf_n is not None
            and self.strap_lc_n is not None
            and self.strap_stf_n > self.strap_lc_n
        ):
            raise ValueError("strap_stf_n must not exceed strap_lc_n")
        if self.anti_slip_mats and not self.top_over_lashing:
            raise ValueError("anti-slip mats are counted only in the top-over lashing mode "
                             "(ADR-0082)")  # fmt: skip
        return self


class LoadList(DomainModel):
    """A load list: stops and lines (LI-01, LI-04).

    Stops must have unique identifiers and unique sequence numbers. When the list has stops,
    every line must name one of them; a list without stops has a single destination. The
    assembled list may not exceed :data:`MAX_UNITS` units. ``loading_openings`` are the sides
    that can be opened at loading (ST-05, ADR-0067); ``None`` means the rear only.
    ``fork_side_reach_cm`` is how far from the inner face of a side wall the forklift at loading
    can set a unit down, fork length plus any push (ST-03, ADR-0068); ``None`` assumes 120 cm.
    ``securing`` holds the top-over lashing mode (ADR-0079); ``None`` means off.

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
    currency: Currency | None = None
    stops: tuple[Stop, ...] = Field(default=(), max_length=1000)
    lines: tuple[LoadLine, ...] = Field(min_length=1, max_length=2000)
    loading_openings: OpeningSides | None = None
    fork_side_reach_cm: (
        Annotated[float, Strict(), Field(gt=0, le=400, allow_inf_nan=False)] | None
    ) = None
    securing: SecuringOptions | None = None

    @field_validator("loading_openings")
    @classmethod
    def _sides(cls, value: tuple[OpeningSide, ...] | None) -> tuple[OpeningSide, ...] | None:
        return _ordered(value)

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

    def lashing_mode(self) -> bool:
        """True if the user turned on the top-over lashing mode (ADR-0079)."""
        return self.securing is not None and self.securing.top_over_lashing

    def sides_at_loading(self) -> tuple[OpeningSide, ...]:
        """The sides that can be opened at loading: as declared, else the rear only (ST-05)."""
        return self.loading_openings if self.loading_openings is not None else REAR_ONLY

    def sides_at_stop(self, stop_id: str) -> tuple[OpeningSide, ...]:
        """The sides that can be opened to unload at a stop: as declared, else the rear only.

        Raises:
            KeyError: If the list has no stop ``stop_id``.
        """
        stop = next((s for s in self.stops if s.id == stop_id), None)
        if stop is None:
            raise KeyError(stop_id)
        return stop.openings if stop.openings is not None else REAR_ONLY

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
            LoadListExpansionError: If ``dismantle`` names an unknown line, a line without a
                dismantled form or a line with a loading direction (MA-08), or if the result
                would exceed :data:`MAX_UNITS` units.
        """
        by_id = {line.id: line for line in self.lines}
        for line_id in sorted(dismantle):
            line = by_id.get(line_id)
            if line is None:
                raise LoadListExpansionError(f"cannot dismantle unknown line {line_id}")
            if line.dismantled_parts is None:
                raise LoadListExpansionError(f"line {line_id} has no dismantled form")
            wanted = line.customer_requirements
            if wanted is not None and wanted.directed:
                raise LoadListExpansionError(f"line {line_id} has a loading direction: it is "
                                             "never dismantled (MA-08)")  # fmt: skip
        # Count first, so that an oversized request fails before any unit is built.
        total = sum(line.unit_count(line.id in dismantle) for line in self.lines)
        if total > MAX_UNITS:
            raise LoadListExpansionError(
                f"the list would expand to {total} units; at most {MAX_UNITS} are accepted"
            )
        sequence = {s.id: s.sequence for s in self.stops}

        def unit(line: LoadLine, unit_id: str, item: Article, variant: LineVariant) -> ExpandedUnit:
            wanted = line.customer_requirements
            if wanted is not None and variant is LineVariant.DISMANTLED:
                wanted = CustomerRequirements(accessible=True) if wanted.accessible else None
            return ExpandedUnit(
                id=unit_id,
                line_id=line.id,
                article=item,
                stop_id=line.stop_id,
                stop_sequence=sequence[line.stop_id] if line.stop_id is not None else None,
                group=line.group,
                priority=line.priority,
                position_wishes=line.position_wishes,
                customer_requirements=wanted,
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
