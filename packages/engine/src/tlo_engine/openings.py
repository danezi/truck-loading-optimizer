"""The openings in use at loading and at each stop, for the engine (ST-05, LI-04, ADR-0067).

A load list says which sides of the vehicle can be opened: at loading
(``LoadList.loading_openings``) and at each stop (``Stop.openings``); undeclared means the rear
only. The engine reads them once into :class:`OpeningsInUse` and filters the vehicle's
openings by side on its own (the validator has its own filter, ADR-0004):

- door passage, ways in, extreme points, reachability of free spaces and the door check of
  rental vans use the loading set;
- the delivery order of a unit of stop ``s`` (LI-04) uses the set of stop ``s``;
- units kept accessible (AD-04, MA-08) use the sides open at loading and at every stop, never
  the roof (ADR-0061): only a side usable everywhere on the tour can be counted on.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

from tlo_domain.load_list import LoadList, OpeningSide
from tlo_domain.plan import Severity, Violation, ViolationCode
from tlo_domain.vehicle import Opening, RoofOpening, Vehicle, Wall

__all__ = [
    "EVERY_SIDE",
    "OpeningsInUse",
    "in_use",
    "openings_notices",
    "sides_of",
]

#: Every side: for checks that do not depend on openings (the tipping coefficients).
EVERY_SIDE: Final = frozenset(OpeningSide)

_REAR_ONLY: Final = frozenset({OpeningSide.REAR})

_WALL_SIDE: Final = {Wall.REAR: OpeningSide.REAR, Wall.LEFT: OpeningSide.LEFT,
                     Wall.RIGHT: OpeningSide.RIGHT}  # fmt: skip


@dataclass(frozen=True)
class OpeningsInUse:
    """The sides that can be opened at loading, at each stop and everywhere (ADR-0067).

    ``stops`` maps a stop sequence to its sides; a sequence not in it uses the rear only.
    ``access`` is the set for units kept accessible: the loading set and every stop set of the
    list's lines, intersected.
    """

    loading: frozenset[OpeningSide]
    stops: Mapping[int, frozenset[OpeningSide]] = field(default_factory=dict)
    access: frozenset[OpeningSide] = _REAR_ONLY

    @classmethod
    def of(cls, load_list: LoadList) -> OpeningsInUse:
        """Read the sets of a load list (undeclared: the rear only).

        Example:
            >>> from tlo_domain.article import Article, BoxShape
            >>> from tlo_domain.geometry import Dimensions
            >>> from tlo_domain.load_list import LoadLine
            >>> box = Article(reference="B", designation="Box", gross_mass_kg=5,
            ...     shape=BoxShape(size=Dimensions(length_cm=40, width_cm=30, height_cm=30)))
            >>> sides = OpeningsInUse.of(LoadList(name="L", lines=(LoadLine(id="b", article=box),)))
            >>> sorted(sides.loading)
            [<OpeningSide.REAR: 'rear'>]
        """
        loading = frozenset(load_list.sides_at_loading())
        stops = {s.sequence: frozenset(load_list.sides_at_stop(s.id)) for s in load_list.stops}
        used = {line.stop_id for line in load_list.lines if line.stop_id is not None}
        access = loading
        for stop in load_list.stops:
            if stop.id in used:
                access &= stops[stop.sequence]
        return cls(loading, stops, access)

    @classmethod
    def every(cls) -> OpeningsInUse:
        """Every side everywhere: for checks that do not use the openings."""
        return cls(EVERY_SIDE, {}, EVERY_SIDE)

    def at_stop(self, sequence: int) -> frozenset[OpeningSide]:
        """The sides open to unload at the stop with this sequence (rear only if unknown)."""
        return self.stops.get(sequence, _REAR_ONLY)


def in_use(vehicle: Vehicle, sides: Iterable[OpeningSide]
           ) -> tuple[tuple[Opening, ...], tuple[RoofOpening, ...]]:  # fmt: skip
    """The vehicle's wall and roof openings on the given sides (ST-05, ADR-0067)."""
    wanted = frozenset(sides)
    walls = tuple(o for o in vehicle.openings if _WALL_SIDE[o.wall] in wanted)
    roofs = vehicle.roof_openings if OpeningSide.TOP in wanted else ()
    return walls, roofs


def sides_of(vehicle: Vehicle) -> frozenset[OpeningSide]:
    """The sides on which the vehicle has at least one opening (ST-05)."""
    found = {_WALL_SIDE[o.wall] for o in vehicle.openings}
    if vehicle.roof_openings:
        found.add(OpeningSide.TOP)
    return frozenset(found)


def _names(sides: Iterable[OpeningSide], joiner: str = "or") -> str:
    """The sides in the fixed order: "left", "left or right", "rear, left or right"."""
    named = [s.value for s in OpeningSide if s in frozenset(sides)]
    return named[0] if len(named) == 1 else f"{', '.join(named[:-1])} {joiner} {named[-1]}"


def _keeps_accessible(load_list: LoadList) -> bool:
    """Whether a line may have to stay accessible: dangerous goods or a customer requirement."""
    return any(line.article.dangerous_goods is not None
               or (line.customer_requirements is not None
                   and line.customer_requirements.accessible)
               for line in load_list.lines)  # fmt: skip


def openings_notices(load_list: LoadList, vehicle: Vehicle) -> list[Violation]:
    """Warnings for assumed, unknown and unusable openings in use (ST-05, DM-03, ADR-0067).

    - One warning names every place that declares no openings (loading, stops with lines):
      only the rear is used there.
    - One warning per place that names a side the vehicle has no opening on: ignored.
    - One warning when no opening of the vehicle is open at loading: nothing can be loaded
      (the API refuses a single-vehicle plan; a fleet vehicle or a rental candidate loads
      nothing, and this says why instead of "too large").
    - One warning when no rear or side opening is open at loading and at every stop while a
      line has dangerous goods or must stay accessible (AD-04, MA-08): such units cannot be
      placed.

    Never silent: the plan says what it assumed.
    """
    present = sides_of(vehicle)
    used = {line.stop_id for line in load_list.lines if line.stop_id is not None}
    places: list[tuple[str, tuple[OpeningSide, ...] | None]] = [
        ("loading", load_list.loading_openings),
        *((f"stop {s.id}", s.openings) for s in load_list.ordered_stops() if s.id in used),
    ]
    found: list[str] = []
    undeclared = [name for name, sides in places if sides is None]
    if undeclared:
        named = undeclared[0] if len(undeclared) == 1 else (
            f"{', '.join(undeclared[:-1])} and {undeclared[-1]}")  # fmt: skip
        found.append(f"no openings declared for {named}: only the rear is used; declare the "
                     "side or roof openings that can be opened (ST-05)")  # fmt: skip
    for name, sides in places:
        missing = frozenset(sides or ()) - present
        if missing:
            found.append(f"the vehicle has no {_names(missing)} opening: ignored for {name} "
                         "(ST-05)")  # fmt: skip
    loading = frozenset(load_list.sides_at_loading())
    has = _names(present, "and") if present else "none"
    if not loading & present:
        found.append(f"no opening of the vehicle is open at loading (declared: "
                     f"{_names(loading, 'and')}; the vehicle has: {has}): nothing can be "
                     "loaded (ST-05)")  # fmt: skip
    walls = OpeningsInUse.of(load_list).access & present - {OpeningSide.TOP}
    if not walls and _keeps_accessible(load_list):
        found.append("no rear or side opening of the vehicle is open at loading and at every "
                     "stop: units to keep accessible cannot be placed "
                     "(AD-04, MA-08, ST-05)")  # fmt: skip
    return [Violation(code=ViolationCode.OPENINGS_ASSUMED, severity=Severity.WARNING,
                      message=text) for text in found]  # fmt: skip
