"""Tests of the indicative lashing formulas (AR-05, ADR-0078).

Hand-computed reference cases C1 to C5 of ADR-0078 (g = 9.80665 m/s², forces at 1 %, exact
integer boundaries), and property tests of the monotonicity ADR-0075 asks for.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_validator.lashing import (
    direct_lashing_capacity_n,
    friction_lashing_count,
    friction_lashing_raw,
    tipping_lashing_count,
    tipping_lashing_raw,
)

G = 9.80665


@pytest.mark.req("AR-05")
def test_c1_sideways_sliding_takes_the_larger_reading() -> None:
    # A: 0.2 x 19 613.3 x 1.1 / 2400 = 1.80 -> 2; B: 0.275 x 19 613.3 x 1.1 / 1800 = 3.30 -> 4.
    assert friction_lashing_raw(2000, 0.5, 0.3, 1.0, 1.1, 2.0, 90, 4000) == pytest.approx(
        1.7979, rel=1e-3)  # fmt: skip
    assert friction_lashing_raw(2000, 0.5, 0.225, 1.0, 1.1, 2.0, 90, 4000) == pytest.approx(
        3.2961, rel=1e-3)  # fmt: skip
    assert friction_lashing_count(2000, 0.5, 0.3, 0.75, 1.0, 1.1, 2.0, 90, 4000) == 4


@pytest.mark.req("AR-05")
def test_c2_forward_at_sixty_degrees() -> None:
    assert friction_lashing_raw(1000, 0.8, 0.25, 1.0, 1.25, 2.0, 60, 2500) == pytest.approx(
        6.2281, rel=1e-3)  # fmt: skip
    assert friction_lashing_count(1000, 0.8, 0.25, 0.75, 1.0, 1.25, 2.0, 60, 2500) == 10


@pytest.mark.req("AR-05")
def test_c3_friction_above_the_coefficient_still_needs_a_strap_in_reading_b() -> None:
    assert friction_lashing_raw(2000, 0.5, 0.6, 1.0, 1.1, 2.0, 90, 4000) == 0.0
    assert friction_lashing_count(2000, 0.5, 0.6, 0.75, 1.0, 1.1, 2.0, 90, 4000) == 1


@pytest.mark.req("AR-05")
def test_c4_an_exact_whole_number_is_not_rounded_up() -> None:
    boundary = 2 * 2.0 * 0.3 * 4000 / ((0.5 - 0.3) * G * 1.1)  # about 2224.84 kg
    # f_mu 1: readings A and B are the same; the public count does the rounding.
    assert friction_lashing_count(boundary, 0.5, 0.3, 1.0, 1.0, 1.1, 2.0, 90, 4000) == 2
    more = boundary * (1 + 1e-6)
    assert friction_lashing_count(more, 0.5, 0.3, 1.0, 1.0, 1.1, 2.0, 90, 4000) == 3


@pytest.mark.req("AR-05")
def test_c5_sideways_tipping() -> None:
    assert tipping_lashing_raw(500, 0.6, 1.0, 40, 100, 80, 1.1, 2.0, 90, 2500) == pytest.approx(
        0.5394, rel=1e-3)  # fmt: skip
    assert tipping_lashing_count(500, 0.6, 1.0, 40, 100, 80, 1.1, 2.0, 90, 2500) == 1
    assert tipping_lashing_count(500, 0.6, 1.0, 40, 150, 80, 1.1, 2.0, 90, 2500) == 2
    assert tipping_lashing_count(500, 0.6, 1.0, 60, 100, 120, 1.1, 2.0, 90, 2500) == 0


@pytest.mark.req("AR-05")
def test_no_friction_or_no_downward_force_cannot_be_held_by_friction_lashing() -> None:
    assert friction_lashing_count(500, 0.8, 0.0, 0.75, 1.0, 1.25, 2.0, 60, 2500) is None
    assert friction_lashing_count(500, 0.8, 0.3, 0.75, 1.0, 1.25, 2.0, 0, 2500) is None


@pytest.mark.req("AR-05")
def test_direct_lashing_capacity() -> None:
    # 1000 kg forward, c 0.8, mu 0.3, f_mu 0.75, 2 lashings at 30 and 20 degrees.
    demand = 1000 * G * (0.8 - 0.75 * 0.3)
    hold = 2 * 2 * (0.75 * 0.3 * 0.5 + math.cos(math.radians(30)) * math.cos(math.radians(20)))
    assert direct_lashing_capacity_n(1000, 0.8, 0.3, 0.75, 1.0, 2, 30, 20) == pytest.approx(
        demand / hold)  # fmt: skip
    assert direct_lashing_capacity_n(1000, 0.3, 0.6, 0.75, 1.0, 2, 30, 20) == 0.0
    with pytest.raises(ValueError, match="at least one"):
        direct_lashing_capacity_n(1000, 0.8, 0.3, 0.75, 1.0, 0, 30, 20)


@pytest.mark.req("AR-05")
@given(mass=st.floats(1, 30_000), c=st.floats(0.1, 1.2), mu=st.floats(0.05, 1.0),
       f_mu=st.floats(0.5, 1.0), c_z=st.floats(0.5, 1.0), fs=st.floats(1.0, 2.0),
       k=st.floats(1.0, 2.0), alpha=st.floats(5, 90), stf=st.floats(500, 10_000),
       factor=st.floats(1.0, 2.0))  # fmt: skip
def test_the_count_never_falls_when_the_demand_rises_or_the_holding_falls(
    mass: float,
    c: float,
    mu: float,
    f_mu: float,
    c_z: float,
    fs: float,
    k: float,
    alpha: float,
    stf: float,
    factor: float,
) -> None:
    def n(**changed: float) -> int:
        args = {"mass_kg": mass, "c": c, "mu": mu, "f_mu": f_mu, "c_z": c_z, "fs": fs, "k": k,
                "alpha_deg": alpha, "stf_n": stf} | changed  # fmt: skip
        count = friction_lashing_count(**args)
        assert count is not None
        return count

    base = n()
    assert base >= 0
    assert n(mass_kg=mass * factor) >= base
    assert n(c=c * factor) >= base
    assert n(fs=min(2.0, fs * factor)) >= base
    assert n(k=k / factor) >= base
    assert n(mu=mu / factor) >= base
    assert n(f_mu=f_mu / factor) >= base
    assert n(stf_n=stf / factor) >= base
    assert n(alpha_deg=alpha / factor) >= base
    assert n(c_z=c_z / factor) >= base


@pytest.mark.req("AR-05")
@given(mass=st.floats(1, 30_000), c=st.floats(0.1, 1.2), mu=st.floats(0.05, 1.0),
       stf=st.floats(500, 10_000))  # fmt: skip
def test_doubling_the_tension_halves_the_raw_count(mass: float, c: float, mu: float,
                                                   stf: float) -> None:  # fmt: skip
    one = friction_lashing_raw(mass, c, mu, 1.0, 1.25, 2.0, 60, stf)
    assert friction_lashing_raw(mass, c, mu, 1.0, 1.25, 2.0, 60, 2 * stf) == pytest.approx(
        one / 2)  # fmt: skip
