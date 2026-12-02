"""Geometric value types in the vehicle coordinate system (CLAUDE.md section 8).

The coordinate system is fixed for the whole project:

- ``x``: length, from the front wall (headboard) toward the doors;
- ``y``: width, from the left wall in the driving direction;
- ``z``: height, from the floor.

All values are in cm. A :class:`Box` is axis-aligned and described by its corner closest to the
origin (front, left, bottom) and its size along x, y and z.

This module holds value types only. Rules such as "boxes must not overlap" or "a box must stay
inside the body" are implemented separately by the engine and by the validator (ADR-0004), so
that both implementations cannot share one bug through this shared package.
"""

from __future__ import annotations

from tlo_domain.base import DomainModel, FiniteCm, PositiveCm

__all__ = ["Box", "Dimensions", "Point3"]


class Point3(DomainModel):
    """A point (or an offset) in the vehicle coordinate system, in cm.

    Example:
        >>> Point3(x_cm=0, y_cm=0, z_cm=0) == Point3.origin()
        True
    """

    x_cm: FiniteCm
    y_cm: FiniteCm
    z_cm: FiniteCm

    @classmethod
    def origin(cls) -> Point3:
        """Return the origin: the bottom left corner of the headboard."""
        return cls(x_cm=0.0, y_cm=0.0, z_cm=0.0)

    def as_tuple(self) -> tuple[float, float, float]:
        """Return ``(x_cm, y_cm, z_cm)``."""
        return (self.x_cm, self.y_cm, self.z_cm)


class Dimensions(DomainModel):
    """Outer size of an item or a space along x, y and z, in cm (all strictly positive).

    In an item's own frame, before any rotation, ``length_cm`` lies along x, ``width_cm`` along y
    and ``height_cm`` along z. :mod:`tlo_domain.orientation` turns an item to other orientations.

    Example:
        >>> Dimensions(length_cm=120, width_cm=80, height_cm=150).volume_cm3
        1440000.0
    """

    length_cm: PositiveCm
    width_cm: PositiveCm
    height_cm: PositiveCm

    @property
    def volume_cm3(self) -> float:
        """Volume in cm³."""
        return self.length_cm * self.width_cm * self.height_cm

    @property
    def footprint_cm2(self) -> float:
        """Floor area (length x width) in cm²."""
        return self.length_cm * self.width_cm

    def as_tuple(self) -> tuple[float, float, float]:
        """Return ``(length_cm, width_cm, height_cm)``."""
        return (self.length_cm, self.width_cm, self.height_cm)


class Box(DomainModel):
    """An axis-aligned box: its minimum corner and its size, in cm.

    Example:
        >>> box = Box(
        ...     origin=Point3(x_cm=10, y_cm=0, z_cm=0),
        ...     size=Dimensions(length_cm=120, width_cm=80, height_cm=100),
        ... )
        >>> box.max_corner.as_tuple()
        (130.0, 80.0, 100.0)
    """

    origin: Point3
    size: Dimensions

    @property
    def max_corner(self) -> Point3:
        """Corner opposite to :attr:`origin` (largest x, y and z)."""
        return Point3(
            x_cm=self.origin.x_cm + self.size.length_cm,
            y_cm=self.origin.y_cm + self.size.width_cm,
            z_cm=self.origin.z_cm + self.size.height_cm,
        )

    @property
    def center(self) -> Point3:
        """Geometric centre of the box (the centre of gravity of a homogeneous item)."""
        return Point3(
            x_cm=self.origin.x_cm + self.size.length_cm / 2,
            y_cm=self.origin.y_cm + self.size.width_cm / 2,
            z_cm=self.origin.z_cm + self.size.height_cm / 2,
        )

    @property
    def volume_cm3(self) -> float:
        """Volume in cm³."""
        return self.size.volume_cm3
