"""The six axis-aligned orientations of a box-shaped item.

A rectangular item can be placed in six ways with its faces parallel to the walls: each of its
three dimensions can lie along x, y or z. An :class:`Orientation` names the original dimension
that ends up along x, y and z, in that order: ``LWH`` is the item as described (length along
x, width along y, height along z), ``WLH`` is the same item turned by 90° on the floor, and
``HWL`` lies on its side with its original height along x.

Which orientations an item *may* take ("this side up", "do not lay flat") is a loading rule and
lives in the engine and the validator, not here. This module only does the geometry.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from tlo_domain.geometry import Dimensions

__all__ = ["Orientation", "distinct_orientations", "rotate"]


class Orientation(StrEnum):
    """Axis-aligned orientation: which original dimension lies along x, y and z.

    Letters: ``L`` length, ``W`` width, ``H`` height. The declaration order is the canonical
    order used everywhere (deterministic output, OP-05).
    """

    LWH = "LWH"
    WLH = "WLH"
    LHW = "LHW"
    HLW = "HLW"
    WHL = "WHL"
    HWL = "HWL"

    @property
    def axis_sources(self) -> tuple[int, int, int]:
        """Indices into ``(length, width, height)`` of the dimensions along x, y and z."""
        index = {"L": 0, "W": 1, "H": 2}
        return (index[self.value[0]], index[self.value[1]], index[self.value[2]])

    @property
    def keeps_height_vertical(self) -> bool:
        """True if the original height stays along z (up or down: see ``Rotation``)."""
        return self.value[2] == "H"


def rotate(dimensions: Dimensions, orientation: Orientation) -> Dimensions:
    """Return the size along x, y and z of an item placed in ``orientation``.

    Args:
        dimensions: Item size in its own frame (cm).
        orientation: Orientation to apply.

    Returns:
        The rotated size; the volume is unchanged.

    Example:
        >>> d = Dimensions(length_cm=60, width_cm=40, height_cm=30)
        >>> rotate(d, Orientation.HWL).as_tuple()
        (30.0, 40.0, 60.0)
    """
    values = dimensions.as_tuple()
    sx, sy, sz = Orientation(orientation).axis_sources
    return Dimensions(length_cm=values[sx], width_cm=values[sy], height_cm=values[sz])


def distinct_orientations(
    dimensions: Dimensions, allowed: Iterable[Orientation] | None = None
) -> tuple[tuple[Orientation, Dimensions], ...]:
    """List the orientations of an item that give different placed sizes.

    A cube has one distinct orientation, a box with a square base has three, a box with three
    different dimensions has six. Trying the same placed size twice would only waste search
    time, so duplicates are dropped; the first orientation (in canonical order) that produces
    each size is kept. Sizes are compared exactly.

    Args:
        dimensions: Item size in its own frame (cm).
        allowed: Orientations the item may take, decided by the loading rules; all six if
            ``None``. The order of ``allowed`` does not matter.

    Returns:
        ``(orientation, placed size)`` pairs in canonical order, without duplicate sizes
        (deterministic, OP-05).

    Raises:
        TypeError: If ``allowed`` is a single string instead of an iterable of orientations.
        ValueError: If an entry of ``allowed`` is not an orientation name.

    Example:
        >>> d = Dimensions(length_cm=40, width_cm=40, height_cm=30)
        >>> [o.value for o, _ in distinct_orientations(d)]
        ['LWH', 'LHW', 'HLW']
    """
    if isinstance(allowed, str):
        # A bare "LWH" would otherwise be read letter by letter.
        raise TypeError("allowed must be an iterable of Orientation values, not a str")
    permitted = set(Orientation) if allowed is None else {Orientation(o) for o in allowed}
    seen: set[tuple[float, float, float]] = set()
    result: list[tuple[Orientation, Dimensions]] = []
    for orientation in Orientation:
        if orientation not in permitted:
            continue
        placed = rotate(dimensions, orientation)
        key = placed.as_tuple()
        if key not in seen:
            seen.add(key)
            result.append((orientation, placed))
    return tuple(result)
