"""The 24 proper axis-aligned rotations of an item (ADR-0009).

An :class:`~tlo_domain.orientation.Orientation` says which original dimension lies along x, y
and z; that is enough to know the size of a placed box, but not its pose. Each permutation
matches four physically different rotations, which differ in where an off-centre centre of
gravity ends up (MA-06) and whether the item stands upside down (MA-04). A :class:`Rotation`
names one of the 24 proper rotations exactly: for the placed x, y and z axes in that order, a
sign and the source dimension. ``+L+W+H`` is the item as described, ``-W+L+H`` the item turned
by 90° on the floor, ``+L-W-H`` the item upside down.

A combination of signs and permutation is a proper rotation when the parity of the permutation
times the product of the signs is +1; mirror images do not exist as values. The value strings
are part of the plan format and never change (QL-03).

This module is pure geometry. Whether an item may take a rotation is a rule, implemented by the
engine and the validator (ADR-0004); the validator also maps points with its own transform.
"""

from __future__ import annotations

from enum import StrEnum

from tlo_domain.geometry import Dimensions, Point3
from tlo_domain.orientation import Orientation

__all__ = ["HeightAxis", "MirrorRotationError", "Rotation", "place_point"]

Sign = int


class MirrorRotationError(ValueError):
    """Raised when signs and a permutation describe a mirror image, not a rotation."""


class HeightAxis(StrEnum):
    """Where the item's original height axis points after the rotation."""

    UPRIGHT = "upright"
    UPSIDE_DOWN = "upside_down"
    LYING = "lying"


_INDEX = {"L": 0, "W": 1, "H": 2}
_ODD = frozenset({Orientation.WLH, Orientation.LHW, Orientation.HWL})


class Rotation(StrEnum):
    """One of the 24 proper axis-aligned rotations, in canonical order (ADR-0009).

    The order is by permutation (as in :class:`Orientation`), then z sign (``+`` first), then
    y sign (``+`` first); the first rotation of each permutation is its canonical rotation.
    """

    PL_PW_PH = "+L+W+H"
    ML_MW_PH = "-L-W+H"
    ML_PW_MH = "-L+W-H"
    PL_MW_MH = "+L-W-H"
    MW_PL_PH = "-W+L+H"
    PW_ML_PH = "+W-L+H"
    PW_PL_MH = "+W+L-H"
    MW_ML_MH = "-W-L-H"
    ML_PH_PW = "-L+H+W"
    PL_MH_PW = "+L-H+W"
    PL_PH_MW = "+L+H-W"
    ML_MH_MW = "-L-H-W"
    PH_PL_PW = "+H+L+W"
    MH_ML_PW = "-H-L+W"
    MH_PL_MW = "-H+L-W"
    PH_ML_MW = "+H-L-W"
    PW_PH_PL = "+W+H+L"
    MW_MH_PL = "-W-H+L"
    MW_PH_ML = "-W+H-L"
    PW_MH_ML = "+W-H-L"
    MH_PW_PL = "-H+W+L"
    PH_MW_PL = "+H-W+L"
    PH_PW_ML = "+H+W-L"
    MH_MW_ML = "-H-W-L"

    @property
    def orientation(self) -> Orientation:
        """The axis permutation: which original dimension lies along x, y and z."""
        return Orientation(self.value[1] + self.value[3] + self.value[5])

    @property
    def axis_signs(self) -> tuple[Sign, Sign, Sign]:
        """Signs of the placed x, y and z axes: +1 forwards, -1 backwards."""
        s = [1 if self.value[i] == "+" else -1 for i in (0, 2, 4)]
        return (s[0], s[1], s[2])

    @property
    def matrix(self) -> tuple[tuple[int, int, int], ...]:
        """3x3 integer matrix R with placed = R · original (rows: placed x, y, z)."""
        rows = []
        for sign, source in zip(self.axis_signs, self.orientation.axis_sources, strict=True):
            row = [0, 0, 0]
            row[source] = sign
            rows.append((row[0], row[1], row[2]))
        return tuple(rows)

    def stands_on(self, up: str) -> bool:
        """True if the own-frame axis ``up`` (``"L"``, ``"W"`` or ``"H"``) points up (+z).

        Use it with ``shape.up_axis()``: a drum described lying stands upright when its axis
        ``L`` points up, not ``H`` (ADR-0009).
        """
        return self.value[5] == up and self.value[4] == "+"

    @property
    def height_axis(self) -> HeightAxis:
        """Whether the original height points up, down, or lies horizontally."""
        if self.value[5] != "H":
            return HeightAxis.LYING
        return HeightAxis.UPRIGHT if self.value[4] == "+" else HeightAxis.UPSIDE_DOWN

    @property
    def is_canonical(self) -> bool:
        """True for the rotation the engine records when the pose does not matter."""
        return self is Rotation.canonical(self.orientation)

    @classmethod
    def canonical(cls, orientation: Orientation) -> Rotation:
        """The canonical rotation of a permutation: y and z signs positive."""
        wanted = Orientation(orientation)
        return next(r for r in cls if r.orientation == wanted)

    @classmethod
    def of(cls, orientation: Orientation, axis_signs: tuple[Sign, Sign, Sign]) -> Rotation:
        """The rotation with this permutation and these axis signs.

        Raises:
            MirrorRotationError: If the combination is a mirror image.
            ValueError: If ``axis_signs`` is not three values of +1 or -1.
        """
        values: tuple[object, ...] = tuple(axis_signs)  # checked at run time, not only typed
        if len(values) != 3 or any(s not in (1, -1) for s in values):
            raise ValueError(f"axis signs must be three values of +1 or -1, got {axis_signs}")
        parity = -1 if Orientation(orientation) in _ODD else 1
        if parity * axis_signs[0] * axis_signs[1] * axis_signs[2] != 1:
            raise MirrorRotationError(f"{orientation} with signs {axis_signs} is a mirror image")
        letters = Orientation(orientation).value
        value = "".join(
            ("+" if s == 1 else "-") + c for s, c in zip(axis_signs, letters, strict=True)
        )
        return cls(value)


def place_point(
    point: Point3, dimensions: Dimensions, rotation: Rotation
) -> tuple[float, float, float]:
    """Offset of a point of the item from the minimum corner of the placed box (cm, MA-06).

    ``point`` is given in the item's own frame, from the corner of its bounding box closest to
    the origin (as the centre of gravity and handling points of an article are). For placed axis
    j with source dimension s: the offset is ``p[s]`` when the sign is +1 and ``dims[s] - p[s]``
    when it is -1 (ADR-0009).

    Args:
        point: The point in the item's own frame; it must lie inside ``dimensions`` (the
            ``Article`` model guarantees this for its centre of gravity and points), otherwise
            offsets can be negative.
        dimensions: The item's bounding box in its own frame (cm).
        rotation: The placement's rotation.

    Returns:
        The offset ``(x, y, z)`` in cm from the minimum corner of the placed box.

    Example:
        >>> d = Dimensions(length_cm=200, width_cm=100, height_cm=50)
        >>> place_point(Point3(x_cm=150, y_cm=20, z_cm=10), d, Rotation.MW_PL_PH)
        (80.0, 150.0, 10.0)
    """
    p, dims = point.as_tuple(), dimensions.as_tuple()
    x, y, z = (
        p[s] if sign == 1 else dims[s] - p[s]
        for sign, s in zip(rotation.axis_signs, rotation.orientation.axis_sources, strict=True)
    )
    return (x, y, z)
