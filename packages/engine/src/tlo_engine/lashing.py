"""Indicative top-over lashing of EN 12195-1, the engine's own implementation (AR-05, ADR-0078).

Written apart from :mod:`tlo_validator.lashing` (ADR-0004): a property test compares the two.
The engine does not use these counts to place units yet; a "secured by lashing" mode needs its
own decision (plan step P2.86). Formulas from the European Best Practice Guidelines on Cargo
Securing for Road Transport (2014), reproducing EN 12195-1:2010 (secondary source, risk R1).
"""

from __future__ import annotations

from math import ceil, inf, isinf, radians, sin
from typing import Final

__all__ = ["straps_against_sliding", "straps_against_tipping"]

#: Standard gravity (m/s²).
G: Final = 9.80665


def _whole(raw: float) -> int:
    # A raw value a hair above a whole number from rounding stays that number.
    return 0 if raw <= 0 else ceil(raw - raw * 1e-9)


def straps_against_sliding(mass_kg: float, c: float, mu: float, f_mu: float, c_z: float,
                           fs: float, k: float, alpha_deg: float,
                           stf_n: float) -> int | None:  # fmt: skip
    """Top-over straps so that friction holds ``mass_kg`` against ``c`` (AR-05).

    Each strap presses the load down with ``k x STF x sin(alpha)``. Friction ``mu`` (reading A)
    or ``f_mu x mu`` (reading B) of that force and of ``c_z x m x g`` must cover ``fs`` times the
    force ``c x m x g``; the larger of the two readings counts (ADR-0075 point 2).

    Args:
        mass_kg: Mass above the interface (kg).
        c: Acceleration coefficient of the direction (dimensionless, in g).
        mu: Friction factor of the surface pair (dimensionless).
        f_mu: Factor on ``mu`` (dimensionless).
        c_z: Vertical acceleration coefficient (dimensionless, in g).
        fs: Safety factor of the direction (dimensionless).
        k: Tension transfer factor (dimensionless).
        alpha_deg: Vertical angle of the strap legs (degrees).
        stf_n: Standard tension force of one strap (N).

    Returns:
        The number of straps, or ``None`` when straps cannot press the load down usefully.
    """
    press = k * stf_n * sin(radians(alpha_deg))
    worst = 0.0
    for friction in (mu, f_mu * mu):
        shortfall = fs * c * mass_kg * G - fs * friction * c_z * mass_kg * G
        if shortfall <= 0:
            continue
        holding = friction * press
        worst = max(worst, shortfall / holding if holding > 0 else inf)
    return None if isinf(worst) else _whole(worst)


def straps_against_tipping(mass_kg: float, c: float, c_z: float, arm_cm: float,
                           height_cm: float, width_cm: float, fs: float, k: float,
                           alpha_deg: float, stf_n: float) -> int | None:  # fmt: skip
    """Top-over straps so that a block does not tip sideways (AR-05, ADR-0078 point 3).

    Moments about the tipping edge: the far leg of each strap restores ``(k / 2) x STF x
    sin(alpha) x width``; the tipping moment is ``fs x (c x h - c_z x b) x m x g``.

    Args:
        mass_kg: Mass of the block (kg).
        c: Sideways tipping coefficient (dimensionless, in g).
        c_z: Vertical acceleration coefficient (dimensionless, in g).
        arm_cm: Distance from the centre of gravity to the tipping edge (cm).
        height_cm: Height of the centre of gravity above the floor (cm).
        width_cm: Width of the support across the direction of tipping (cm).
        fs: Safety factor (dimensionless).
        k: Tension transfer factor (dimensionless).
        alpha_deg: Vertical angle of the strap legs (degrees).
        stf_n: Standard tension force of one strap (N).

    Returns:
        The number of straps, or ``None`` when straps give no restoring moment.
    """
    tipping = fs * mass_kg * G * (c * height_cm - c_z * arm_cm)
    if tipping <= 0:
        return 0
    restoring = (k / 2) * stf_n * sin(radians(alpha_deg)) * width_cm
    ratio = tipping / restoring if restoring > 0 else inf
    return None if isinf(ratio) else _whole(ratio)
