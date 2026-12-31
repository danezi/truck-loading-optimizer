"""Indicative lashing formulas of EN 12195-1 (AR-05, ADR-0078; ADR-0075 for the sources).

The validator's own implementation (ADR-0004); the engine holds a separate one that a property
test compares with this. EN 12195-1:2010 is a paid standard: the formulas are reproduced from
the European Best Practice Guidelines on Cargo Securing for Road Transport (2014) and the CTU
Code (2014, Annex 7), and every value comes from the rule sets, flagged unverified (risk R1).
Every count is indicative and must be checked by a trained person (AR-07).

Symbols (SI inside the formulas; lengths cancel out, so they stay in cm):

- ``m`` mass in kg (the high end of the band, ADR-0011), ``g`` standard gravity in m/s²;
- ``c`` the horizontal acceleration coefficient of the direction, ``c_z`` the vertical one;
- ``mu`` the friction factor of the pair of surfaces, ``f_mu`` the factor on it;
- ``fs`` the safety factor of friction lashing for the direction, ``k`` the tension transfer
  factor (2 when both legs carry the same tension), ``STF`` the standard tension force of one
  strap in N, ``alpha`` the vertical angle between the strap leg and the floor.
"""

from __future__ import annotations

import math
from typing import Final

__all__ = [
    "direct_lashing_capacity_n",
    "friction_lashing_count",
    "friction_lashing_raw",
    "tipping_lashing_count",
    "tipping_lashing_raw",
]

#: Standard gravity in m/s² (3rd CGPM, 1901), kg to N.
_G: Final = 9.80665

#: Relative slack before rounding up (rounding only: an exact 2.0 stays 2 straps).
_SLACK: Final = 1e-9


def _count(raw: float) -> int:
    """Whole straps for a raw value: rounded up, at least 0."""
    if raw <= 0:
        return 0
    return math.ceil(raw * (1 - _SLACK))


def friction_lashing_raw(mass_kg: float, c: float, mu: float, c_z: float, fs: float, k: float,
                         alpha_deg: float, stf_n: float) -> float:  # fmt: skip
    """Raw number of top-over straps against sliding, one reading of EN 12195-1.

    ``n = (c - mu x c_z) x m x g x fs / (k x mu x sin(alpha) x STF)`` (Guidelines 2014, friction
    lashing; EN 12195-1:2010 as reproduced there, AR-05). Returns ``inf`` when nothing presses
    the load down usefully (``mu``, ``alpha`` or ``STF`` zero) while it would slide.

    Args:
        mass_kg: Mass above the interface (kg).
        c: Horizontal acceleration coefficient of the direction.
        mu: Friction factor of the interface (already multiplied by ``f_mu`` for reading B).
        c_z: Vertical acceleration coefficient.
        fs: Safety factor of friction lashing for the direction.
        k: Tension transfer factor.
        alpha_deg: Vertical angle of the strap legs (degrees, 0 to 90).
        stf_n: Standard tension force of one strap (N).

    Returns:
        The raw count before rounding, 0 when friction alone holds the load.
    """
    demand = (c - mu * c_z) * mass_kg * _G * fs
    if demand <= 0:
        return 0.0
    hold = k * mu * math.sin(math.radians(alpha_deg)) * stf_n
    return demand / hold if hold > 0 else math.inf


def friction_lashing_count(mass_kg: float, c: float, mu: float, f_mu: float, c_z: float,
                           fs: float, k: float, alpha_deg: float,
                           stf_n: float) -> int | None:  # fmt: skip
    """Top-over straps against sliding: the larger of the two readings (ADR-0075 point 2).

    Reading A uses ``mu`` as it is; reading B multiplies it by ``f_mu`` first, since the
    secondary sources do not say whether ``f_mu`` applies to friction lashing. As ``f_mu <= 1``,
    B is never below A. Example (ADR-0078 case C1): 2000 kg sideways, ``c`` 0.5, ``mu`` 0.3,
    ``f_mu`` 0.75, ``fs`` 1.1, ``k`` 2, 90 degrees, STF 4000 N gives A 2 and B 4, so 4.

    Returns:
        The number of straps, or ``None`` when friction lashing cannot hold the load at all
        (no friction or no downward component of the strap force).
    """
    reading_a = friction_lashing_raw(mass_kg, c, mu, c_z, fs, k, alpha_deg, stf_n)
    reading_b = friction_lashing_raw(mass_kg, c, f_mu * mu, c_z, fs, k, alpha_deg, stf_n)
    raw = max(reading_a, reading_b)
    return None if math.isinf(raw) else _count(raw)


def tipping_lashing_raw(mass_kg: float, c: float, c_z: float, arm_cm: float, height_cm: float,
                        width_cm: float, fs: float, k: float, alpha_deg: float,
                        stf_n: float) -> float:  # fmt: skip
    """Raw number of top-over straps against sideways tipping (ADR-0078 point 3).

    ``n = 2 x (c x h - c_z x b) x m x g x fs / (k x STF x sin(alpha) x w)``: with equal tension
    in both legs, the far leg gives ``T x sin(alpha) x w`` of restoring moment about the tipping
    edge. The more conservative of the variants known to the domain review (the other one gives
    half the count); ``fs`` is applied because it is not known whether the standard does.

    Args:
        mass_kg: Mass of the stack (kg).
        c: Sideways tipping coefficient.
        c_z: Vertical acceleration coefficient.
        arm_cm: Horizontal distance from the centre of gravity to the tipping edge (cm).
        height_cm: Height of the centre of gravity above the floor (cm).
        width_cm: Width of the support across the direction of tipping (cm).
        fs: Safety factor for the direction.
        k: Tension transfer factor.
        alpha_deg: Vertical angle of the strap legs (degrees).
        stf_n: Standard tension force of one strap (N).

    Returns:
        The raw count before rounding, 0 when the stack stands by itself.
    """
    moment = (c * height_cm - c_z * arm_cm) * mass_kg * _G * fs
    if moment <= 0:
        return 0.0
    hold = k * stf_n * math.sin(math.radians(alpha_deg)) * width_cm / 2
    return moment / hold if hold > 0 else math.inf


def tipping_lashing_count(mass_kg: float, c: float, c_z: float, arm_cm: float, height_cm: float,
                          width_cm: float, fs: float, k: float, alpha_deg: float,
                          stf_n: float) -> int | None:  # fmt: skip
    """Top-over straps against sideways tipping, rounded up; ``None`` when they cannot hold it.

    Example (ADR-0078 case C5): 500 kg, ``w`` 80, ``b`` 40, ``h`` 100 cm, ``c`` 0.6, ``fs``
    1.1, ``k`` 2, STF 2500 N, 90 degrees gives 0.54, so 1 strap; with ``h`` 150 cm, 2.
    """
    raw = tipping_lashing_raw(mass_kg, c, c_z, arm_cm, height_cm, width_cm, fs, k, alpha_deg,
                              stf_n)  # fmt: skip
    return None if math.isinf(raw) else _count(raw)


def direct_lashing_capacity_n(mass_kg: float, c: float, mu: float, f_mu: float, c_z: float,
                              lashings: int, alpha_deg: float,
                              beta_deg: float) -> float:  # fmt: skip
    """Lashing capacity each direct lashing needs in one direction (N; ADR-0078 point 9).

    ``LC = m x g x (c - f_mu x mu x c_z) / (2 x n x (f_mu x mu x sin(alpha) + cos(alpha) x
    cos(beta)))`` per pair of diagonal lashings (Guidelines 2014, direct lashing, as recalled
    by the domain review; to verify). Not applied to plans: it needs the anchor points and the
    angles of each leg. Tested on its own inputs.

    Args:
        mass_kg: Mass of the unit (kg).
        c: Horizontal acceleration coefficient of the direction.
        mu: Friction factor of the pair of surfaces.
        f_mu: Factor on the friction factor.
        c_z: Vertical acceleration coefficient.
        lashings: Number of lashings working in the direction (at least 1).
        alpha_deg: Vertical angle of the lashings (degrees).
        beta_deg: Horizontal angle between the lashing and the direction (degrees).

    Returns:
        The required lashing capacity of each lashing in N; 0 when friction alone holds it,
        ``inf`` when the lashings give no holding component.

    Raises:
        ValueError: If ``lashings`` is below 1.
    """
    if lashings < 1:
        raise ValueError("at least one lashing is needed")
    demand = mass_kg * _G * (c - f_mu * mu * c_z)
    if demand <= 0:
        return 0.0
    alpha, beta = math.radians(alpha_deg), math.radians(beta_deg)
    hold = 2 * lashings * (f_mu * mu * math.sin(alpha) + math.cos(alpha) * math.cos(beta))
    return demand / hold if hold > 0 else math.inf
