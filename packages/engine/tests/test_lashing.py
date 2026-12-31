"""The engine's lashing formulas against the validator's (AR-05, ADR-0004, ADR-0078)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_engine.lashing import straps_against_sliding, straps_against_tipping
from tlo_validator.lashing import (
    friction_lashing_count,
    friction_lashing_raw,
    tipping_lashing_count,
)


@pytest.mark.req("AR-05")
@given(mass=st.floats(0, 40_000), c=st.floats(0, 1.5), mu=st.floats(0.01, 1.0),
       f_mu=st.floats(0.5, 1.0), c_z=st.floats(0.5, 1.0), fs=st.floats(1.0, 2.0),
       k=st.floats(1.0, 2.0), alpha=st.floats(1, 90), stf=st.floats(500, 10_000))  # fmt: skip
def test_both_implementations_count_the_same_straps_against_sliding(
    mass: float,
    c: float,
    mu: float,
    f_mu: float,
    c_z: float,
    fs: float,
    k: float,
    alpha: float,
    stf: float,
) -> None:
    engine = straps_against_sliding(mass, c, mu, f_mu, c_z, fs, k, alpha, stf)
    validator = friction_lashing_count(mass, c, mu, f_mu, c_z, fs, k, alpha, stf)
    assert engine == validator or (
        # Different but equivalent arithmetic: a raw value within rounding of a whole number.
        engine is not None
        and validator is not None
        and abs(engine - validator) == 1
        and abs(max(engine, validator) - 1 - _raw(mass, c, mu, f_mu, c_z, fs, k, alpha, stf))
        < 1e-6 * max(engine, validator)
    )


def _raw(mass: float, c: float, mu: float, f_mu: float, c_z: float, fs: float, k: float,
         alpha: float, stf: float) -> float:  # fmt: skip
    return max(friction_lashing_raw(mass, c, mu, c_z, fs, k, alpha, stf),
               friction_lashing_raw(mass, c, f_mu * mu, c_z, fs, k, alpha, stf))  # fmt: skip


@pytest.mark.req("AR-05")
@given(mass=st.floats(0, 40_000), c=st.floats(0, 1.5), c_z=st.floats(0.5, 1.0),
       arm=st.floats(0, 200), height=st.floats(0, 300), width=st.floats(1, 250),
       fs=st.floats(1.0, 2.0), k=st.floats(1.0, 2.0), alpha=st.floats(1, 90),
       stf=st.floats(500, 10_000))  # fmt: skip
def test_both_implementations_count_the_same_straps_against_tipping(
    mass: float,
    c: float,
    c_z: float,
    arm: float,
    height: float,
    width: float,
    fs: float,
    k: float,
    alpha: float,
    stf: float,
) -> None:
    engine = straps_against_tipping(mass, c, c_z, arm, height, width, fs, k, alpha, stf)
    validator = tipping_lashing_count(mass, c, c_z, arm, height, width, fs, k, alpha, stf)
    if engine != validator:
        from tlo_validator.lashing import tipping_lashing_raw

        raw = tipping_lashing_raw(mass, c, c_z, arm, height, width, fs, k, alpha, stf)
        assert engine is not None
        assert validator is not None
        assert abs(engine - validator) == 1
        assert abs(round(raw) - raw) < 1e-6 * max(1.0, raw)


@pytest.mark.req("AR-05")
def test_the_engine_reproduces_the_reference_cases() -> None:
    assert straps_against_sliding(2000, 0.5, 0.3, 0.75, 1.0, 1.1, 2.0, 90, 4000) == 4  # C1
    assert straps_against_sliding(1000, 0.8, 0.25, 0.75, 1.0, 1.25, 2.0, 60, 2500) == 10  # C2
    assert straps_against_sliding(2000, 0.5, 0.6, 0.75, 1.0, 1.1, 2.0, 90, 4000) == 1  # C3
    assert straps_against_tipping(500, 0.6, 1.0, 40, 100, 80, 1.1, 2.0, 90, 2500) == 1  # C5
    assert straps_against_tipping(500, 0.6, 1.0, 40, 150, 80, 1.1, 2.0, 90, 2500) == 2
    assert straps_against_sliding(500, 0.8, 0.0, 0.75, 1.0, 1.25, 2.0, 60, 2500) is None


@pytest.mark.req("AR-05")
def test_an_exact_whole_number_of_straps_is_not_rounded_up() -> None:
    # (0.5 - 0.3) x m x g x 1.1 = 2 x 2 x 0.3 x 4000 at the boundary mass: exactly 2 straps.
    boundary = 2 * 2.0 * 0.3 * 4000 / ((0.5 - 0.3) * 9.80665 * 1.1)
    assert straps_against_sliding(boundary, 0.5, 0.3, 1.0, 1.0, 1.1, 2.0, 90, 4000) == 2
    more = boundary * (1 + 1e-6)
    assert straps_against_sliding(more, 0.5, 0.3, 1.0, 1.0, 1.1, 2.0, 90, 4000) == 3
