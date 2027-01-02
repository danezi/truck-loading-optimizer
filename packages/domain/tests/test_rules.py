"""Tests for tlo_domain.rules (plan step P1.06).

Acceptance criteria: selecting several countries yields the strictest limit for every value
(property test); every numeric default cites its source and unverified values are flagged.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain import rules as r

SECTIONS: dict[str, type[Any]] = {
    "weights": r.LegalWeights,
    "accelerations": r.AccelerationCoefficients,
    "packaging": r.PackagingFactors,
    "stowage": r.StowageParameters,
    "securing": r.SecuringFactors,
    "densities": r.DensityBands,
    "ergonomics": r.ErgonomicLimits,
}


#: The height bands of the ergonomic limits, lightest first (ADR-0060).
BANDS = [n for n in r.ErgonomicLimits.model_fields if n.startswith("max_hand_height")]


def value(number: float, source: str = "test source") -> r.SourcedValue:
    return r.SourcedValue(value=number, source=source)


@st.composite
def rule_sets(draw: st.DrawFn, index: int = 0) -> r.RuleSet:
    """A rule set with random, in-range values in random fields."""
    sections: dict[str, dict[str, Any]] = {}
    for section_name, section in SECTIONS.items():
        fields = {}
        if section is r.DensityBands:
            for name in section.model_fields:
                if name.endswith("_low_kg_per_m3") and draw(st.booleans()):
                    pair = sorted(draw(st.lists(st.floats(1, 25_000), min_size=2, max_size=2)))
                    fields[name] = value(pair[0], f"set {index}")
                    high_name = name.replace("_low_", "_high_")
                    fields[high_name] = value(pair[1], f"set {index}")
            sections[section_name] = fields
            continue
        if section is r.ErgonomicLimits:
            # Heights never rise with the mass within a set (ADR-0060).
            heights = sorted(draw(st.lists(st.floats(1, 175), min_size=4, max_size=4)),
                             reverse=True)  # fmt: skip
            for name, height in zip(r.ErgonomicLimits.model_fields, [None, *heights], strict=True):
                if draw(st.booleans()):
                    number = draw(st.floats(1, 50)) if height is None else height
                    fields[name] = value(number, f"set {index}")
            sections[section_name] = fields
            continue
        for name in section.model_fields:
            if draw(st.booleans()):
                spec = section.spec_of(name)
                high = min(spec.high, 50_000.0)
                number = draw(st.floats(min_value=spec.low, max_value=high,
                                        exclude_min=spec.low_open))  # fmt: skip
                fields[name] = value(number, f"set {index}")
        sections[section_name] = fields
    return r.RuleSet(id=f"S{index}", version="2026.1", valid_from=dt.date(2026, 1, 1),
                     kind="law", jurisdiction="EU", title=f"Set {index}", **sections)  # fmt: skip


@pytest.mark.req("RG-02", "AR-01", "EM-02")
@given(data=st.data())
def test_strictest_takes_the_most_conservative_value_everywhere(data: st.DataObject) -> None:
    count = data.draw(st.integers(min_value=1, max_value=4))
    sets = [data.draw(rule_sets(i)) for i in range(count)]
    combined = r.strictest(sets)
    for section_name, section in SECTIONS.items():
        for name in section.model_fields:
            present = [v.value for s in sets if (v := getattr(getattr(s, section_name), name))]
            got = getattr(getattr(combined, section_name), name)
            if name in BANDS:
                # A heavier band also keeps a lighter band's lower height (ADR-0060).
                lighter = BANDS[: BANDS.index(name) + 1]
                reachable = [v.value for s in sets for n in lighter
                             if (v := getattr(s.ergonomics, n)) is not None]  # fmt: skip
                assert (got is None) is (not present)
                if got is not None:
                    assert got.value == min(reachable)
                continue
            if not present:
                assert got is None
                continue
            pick = min if section.stricter_of(name) is r.Stricter.LOWER else max
            assert got.value == pick(present)


@pytest.mark.req("RG-02", "OP-05")
@given(data=st.data())
def test_strictest_is_deterministic_idempotent_and_keeps_the_first_source_on_ties(
    data: st.DataObject,
) -> None:
    sets = [data.draw(rule_sets(i)) for i in range(3)]
    combined = r.strictest(sets)
    assert combined.model_dump_json() == r.strictest(sets).model_dump_json()
    assert r.strictest([combined, combined]).values() == combined.values()
    twin = sets[0].model_copy(update={"id": "TWIN"})
    for name, v in r.strictest([sets[0], twin]).values().items():
        assert v.source == "set 0", name


def test_conservative_directions() -> None:
    higher = {"min_drive_axle_share", "min_steering_axle_share", "forward_g", "rearward_g",
              "sideways_g", "sideways_tipping_g", "vertical_dynamic_factor", "safety_factor",
              "min_support_ratio", "min_coupling_load_share",
              "min_coupling_load_cap_kg", "anti_slip_mat_thickness_cm",
              "locking_bar_section_cm"}  # fmt: skip
    for section in SECTIONS.values():
        for name in section.model_fields:
            in_higher = name in higher or name.endswith("_high_kg_per_m3")
            expected = r.Stricter.HIGHER if in_higher else r.Stricter.LOWER
            assert section.stricter_of(name) is expected, name


@pytest.mark.req("RG-02")
def test_strictest_needs_valid_rule_sets() -> None:
    shipped = r.load_default_rule_sets()
    with pytest.raises(r.RuleSetError, match="at least one"):
        r.strictest([])
    assert r.strictest([shipped["DE"]]) is shipped["DE"]
    later = shipped["DE"].model_copy(update={"valid_from": dt.date(2027, 1, 1)})
    with pytest.raises(r.RuleSetError, match="not valid on 2026-06-01"):
        r.strictest([shipped["EU-96-53"], later], on=dt.date(2026, 6, 1))
    assert r.strictest([shipped["EU-96-53"]], on=dt.date(2026, 6, 1))


def test_strictest_metadata() -> None:
    shipped = r.load_default_rule_sets()
    a = shipped["DE"].model_copy(update={"version": "2026.9"})
    b = shipped["FR"].model_copy(update={"version": "2026.10"})
    combined = r.strictest([a, b, shipped["EN-12195-1"]])
    assert combined.version == "2026.10"
    assert combined.jurisdiction == "MULTI"  # DE and FR; the standard has no jurisdiction
    assert combined.kind is r.RuleSetKind.LAW
    assert r.strictest([shipped["DE"], shipped["VDI-2700"]]).jurisdiction == "DE"


# --- Shipped rule sets ---------------------------------------------------------------------


@pytest.mark.req("RG-02", "AR-01", "EM-02")
def test_shipped_rule_sets_load_and_cite_their_sources() -> None:
    shipped = r.load_default_rule_sets()
    assert set(shipped) == {"EU-96-53", "DE", "FR", "EN-12195-1", "EN-12642", "ISO-1496",
                            "VDI-2700", "FORWARD-1G", "TLO-DEFAULTS"}  # fmt: skip
    for rule_set in shipped.values():
        assert rule_set.values(), rule_set.id
        for name, v in rule_set.values().items():
            assert len(v.source) >= 20, f"{rule_set.id}.{name} needs a real source"
            # Nothing is verified against official texts yet (Phase 0 gate, risk R1).
            assert not v.verified
            assert name in rule_set.unverified()


@pytest.mark.req("RG-01", "RG-02")
def test_crossing_france_and_the_eu_keeps_the_international_limits() -> None:
    shipped = r.load_default_rule_sets()
    combined = r.strictest([shipped["EU-96-53"], shipped["FR"]]).weights
    picked = {
        "max_articulated_5_6_axles_kg": 40_000,
        "max_drive_axle_kg": 11_500,
        "max_trailer_tridem_spacing_130_140_kg": 24_000,
    }
    for name, expected in picked.items():
        got = getattr(combined, name)
        assert got is not None
        assert got.value == expected, name
    alone = shipped["FR"].weights.max_articulated_5_6_axles_kg
    assert alone is not None
    assert alone.value == 44_000  # national French transport


@pytest.mark.req("AR-01")
def test_choosing_acceleration_sets() -> None:
    shipped = r.load_default_rule_sets()
    sets = [shipped[k] for k in ("EU-96-53", "DE", "FR", "FORWARD-1G", "EN-12195-1")]
    acc = r.strictest(sets).accelerations
    assert acc.forward_g is not None
    assert acc.sideways_tipping_g is not None
    assert (acc.forward_g.value, acc.sideways_tipping_g.value) == (1.0, 0.6)
    # VDI 2700 alone has no tipping value: the tipping rule must report the gap (P1.15).
    assert shipped["VDI-2700"].accelerations.sideways_tipping_g is None


def test_axle_limits_are_split_by_spacing_band() -> None:
    weights = r.load_default_rule_sets()["EU-96-53"].weights
    bands = [weights.max_trailer_tandem_spacing_under_100_kg,
             weights.max_trailer_tandem_spacing_100_130_kg,
             weights.max_trailer_tandem_spacing_130_180_kg,
             weights.max_trailer_tandem_spacing_180_plus_kg]  # fmt: skip
    assert [b.value for b in bands if b is not None] == [11_000, 16_000, 18_000, 20_000]


def test_shipped_files_are_valid_json_with_stable_ids() -> None:
    from importlib import resources

    folder = resources.files("tlo_domain") / "data" / "rule_sets"
    names = sorted(e.name for e in folder.iterdir() if e.name.endswith(".json"))
    assert len(names) == 9
    for name in names:
        data = json.loads((folder / name).read_text(encoding="utf-8"))
        assert data["version"].startswith("2026.")


# --- Parsing, bounds and overrides ---------------------------------------------------------

BASE = {"id": "X", "version": "2026.1", "valid_from": "2026-01-01", "kind": "law",
        "jurisdiction": "DE", "title": "X"}  # fmt: skip


def sourced(number: float) -> dict[str, Any]:
    return {"value": number, "source": "x"}


@pytest.mark.req("RG-02", "EM-02")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"valid_from": 20260101}, "YYYY-MM-DD"),
        ({"valid_from": "01.01.2026"}, "YYYY-MM-DD"),
        ({"valid_from": "2026-01-01T00:00:00"}, "YYYY-MM-DD"),
        ({"valid_until": "2025-12-31"}, "before valid_from"),
        ({"version": "1.0"}, "pattern"),
        ({"jurisdiction": "Germany"}, "pattern"),
        ({"kind": "rumour"}, "kind"),
        ({"stowage": {"min_support_ratio": sourced(80)}}, "outside its range"),
        ({"stowage": {"min_support_ratio": sourced(0.5)}}, "outside its range"),
        ({"packaging": {"safety_factor": sourced(0)}}, "outside its range"),
        ({"packaging": {"safety_factor": sourced(0.99)}}, "outside its range"),
        ({"packaging": {"k_duration": sourced(0)}}, "outside its range"),
        ({"packaging": {"k_duration": sourced(1.0001)}}, "outside its range"),
        ({"accelerations": {"forward_g": sourced(0)}}, "outside its range"),
        ({"accelerations": {"vertical_dynamic_factor": sourced(0.9)}}, "outside its range"),
        ({"weights": {"max_axle_kg": sourced(1)}}, "Extra inputs"),
        ({"weights": {"max_drive_axle_kg": {"value": 11500}}}, "source"),
        ({"weights": {"max_drive_axle_kg": sourced(-1)}}, "greater than"),
    ],
)
def test_invalid_rule_sets_are_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(r.RuleSetError, match=message):
        r.parse_rule_set(json.dumps({**BASE, **change}))


@pytest.mark.req("EM-02")
def test_boundary_values_are_accepted() -> None:
    data = {**BASE, "packaging": {"safety_factor": sourced(1), "k_duration": sourced(1)},
            "stowage": {"min_support_ratio": sourced(0.7)}}  # fmt: skip
    assert r.parse_rule_set(json.dumps(data))


@pytest.mark.req("EM-02")
def test_clients_tune_packaging_within_bounds_and_overrides_are_marked() -> None:
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"]
    tuned = r.with_overrides(
        defaults,
        {
            "packaging.safety_factor": value(1.5, "contract 12"),
            "stowage.min_support_ratio": value(0.75, "contract 12"),
        },
    )
    assert tuned.packaging.safety_factor == value(1.5, "client override: contract 12")
    assert tuned.stowage.min_support_ratio == value(0.75, "client override: contract 12")
    assert tuned.packaging.k_duration == defaults.packaging.k_duration
    with pytest.raises(r.RuleSetError, match="outside its range"):
        r.with_overrides(defaults, {"packaging.safety_factor": value(0.5)})
    with pytest.raises(r.RuleSetError, match="outside its range"):
        r.with_overrides(defaults, {"stowage.min_support_ratio": value(0.6)})


@pytest.mark.req("RG-01", "AR-01", "EM-02")
@pytest.mark.parametrize(
    ("set_id", "key", "stricter", "looser"),
    [
        ("EU-96-53", "weights.max_drive_axle_kg", 11_000, 12_000),
        ("EU-96-53", "weights.min_drive_axle_share", 0.3, 0.2),
        ("EN-12195-1", "accelerations.forward_g", 1.0, 0.3),
        ("EN-12195-1", "securing.friction_safety_factor", 0.7, 0.9),
        ("TLO-DEFAULTS", "stowage.max_gap_cm", 5, 20),
    ],
)
def test_fixed_values_may_only_become_stricter(
    set_id: str, key: str, stricter: float, looser: float
) -> None:
    rule_set = r.load_default_rule_sets()[set_id]
    section, _, field = key.partition(".")
    tightened = r.with_overrides(rule_set, {key: value(stricter, "client")})
    assert getattr(getattr(tightened, section), field).value == stricter
    with pytest.raises(r.RuleSetError, match="only become stricter"):
        r.with_overrides(rule_set, {key: value(looser, "client")})


@pytest.mark.req("EM-02")
@given(data=st.data())
def test_overrides_never_relax_a_fixed_value(data: st.DataObject) -> None:
    base = data.draw(rule_sets(0))
    section_name = data.draw(st.sampled_from(sorted(SECTIONS)))
    section = SECTIONS[section_name]
    name = data.draw(st.sampled_from(sorted(section.model_fields)))
    spec = section.spec_of(name)
    number = data.draw(st.floats(min_value=spec.low, max_value=min(spec.high, 50_000.0),
                                 exclude_min=spec.low_open))  # fmt: skip
    current = getattr(getattr(base, section_name), name)
    key = f"{section_name}.{name}"
    fixed = spec.policy is r.Policy.FIXED
    if fixed and current is None:
        with pytest.raises(r.RuleSetError, match="not defined by the selected rule sets"):
            r.with_overrides(base, {key: value(number)})
        return
    relaxes = (
        fixed
        and current is not None
        and (
            number > current.value if spec.stricter is r.Stricter.LOWER else number < current.value
        )
    )
    if relaxes:
        with pytest.raises(r.RuleSetError, match="only become stricter"):
            r.with_overrides(base, {key: value(number)})
        return
    if name in BANDS:
        heights = [number if n == name else getattr(base.ergonomics, n) for n in BANDS]
        known = [h if isinstance(h, float) else h.value for h in heights if h is not None]
        if any(b > a for a, b in itertools.pairwise(known)):
            with pytest.raises(r.RuleSetError, match="heavier units go lower"):
                r.with_overrides(base, {key: value(number)})
            return
    new = getattr(getattr(r.with_overrides(base, {key: value(number)}), section_name), name)
    assert new.value == number
    assert new.source.startswith(r.OVERRIDE_PREFIX)
    assert not new.verified


@pytest.mark.req("EM-02")
@pytest.mark.parametrize("key", ["packaging.k_magic", "nonsense", "weights."])
def test_unknown_override_keys_are_rejected(key: str) -> None:
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"]
    with pytest.raises(r.RuleSetError, match="unknown"):
        r.with_overrides(defaults, {key: value(1)})


@pytest.mark.req("EM-02", "AR-01")
def test_a_fixed_value_no_set_defines_cannot_be_set_by_a_client() -> None:
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"]  # no acceleration set selected
    with pytest.raises(r.RuleSetError, match="not defined by the selected rule sets"):
        r.with_overrides(defaults, {"accelerations.forward_g": value(0.01)})


@pytest.mark.req("EM-02")
def test_overrides_are_never_verified_and_sources_are_not_cut() -> None:
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"]
    claimed = r.SourcedValue(value=1.5, source="contract", verified=True)
    tuned = r.with_overrides(defaults, {"packaging.safety_factor": claimed})
    assert tuned.packaging.safety_factor is not None
    assert not tuned.packaging.safety_factor.verified
    long_source = value(1.5, "x" * 490)
    with pytest.raises(r.RuleSetError, match="longer than 500"):
        r.with_overrides(defaults, {"packaging.safety_factor": long_source})


@pytest.mark.req("QL-03", "RG-02")
def test_a_combination_records_every_component_with_a_short_stable_id() -> None:
    shipped = r.load_default_rule_sets()
    sets = list(shipped.values())
    combined = r.strictest(sets)
    assert len(combined.id) <= 64
    assert combined.id == r.strictest(sets).id
    assert combined.components == tuple(f"{s.id}@{s.version}" for s in sets)
    nested = r.strictest([r.strictest(sets[:3]), *sets[3:]])
    assert nested.components == combined.components
    assert nested.id == combined.id


@pytest.mark.req("RG-02")
def test_sets_without_a_common_validity_period_are_refused() -> None:
    shipped = r.load_default_rule_sets()
    old = shipped["DE"].model_copy(update={"valid_from": dt.date(2020, 1, 1),
                                          "valid_until": dt.date(2020, 12, 31)})  # fmt: skip
    with pytest.raises(r.RuleSetError, match="no common validity period"):
        r.strictest([old, shipped["FR"]])


def test_validity_is_inclusive() -> None:
    rule_set = r.load_default_rule_sets()["DE"].model_copy(
        update={"valid_until": dt.date(2026, 12, 31)}
    )
    assert rule_set.is_valid_on(dt.date(2026, 1, 1))
    assert rule_set.is_valid_on(dt.date(2026, 12, 31))
    assert not rule_set.is_valid_on(dt.date(2027, 1, 1))
    assert not rule_set.is_valid_on(dt.date(2025, 12, 31))


def test_jurisdiction_and_kind_of_combinations_do_not_depend_on_order() -> None:
    shipped = r.load_default_rule_sets()
    standard, project = shipped["EN-12195-1"], shipped["TLO-DEFAULTS"]
    for pair in ([standard, project], [project, standard]):
        combined = r.strictest(pair)
        assert combined.jurisdiction == "ANY"
        assert combined.kind is r.RuleSetKind.STANDARD


def test_field_specifications_appear_namespaced_in_the_json_schema() -> None:
    schema = json.dumps(r.RuleSet.model_json_schema())
    assert "x-tlo-stricter" in schema
    assert '"stricter"' not in schema


@pytest.mark.req("DM-02")
def test_density_bands_need_both_ends_in_order() -> None:
    with pytest.raises(r.RuleSetError, match="both density values"):
        r.parse_rule_set(json.dumps({**BASE, "densities": {"glass_low_kg_per_m3": sourced(10)}}))
    with pytest.raises(r.RuleSetError, match="above its high value"):
        r.parse_rule_set(
            json.dumps(
                {
                    **BASE,
                    "densities": {
                        "glass_low_kg_per_m3": sourced(10),
                        "glass_high_kg_per_m3": sourced(5),
                    },
                }
            )
        )


@pytest.mark.req("ST-04")
def test_ergonomic_limits_fall_with_the_mass_and_stay_within_reach() -> None:
    rising = {**BASE, "ergonomics": {"max_hand_height_5_10kg_cm": sourced(120),
                                     "max_hand_height_10_15kg_cm": sourced(130)}}  # fmt: skip
    with pytest.raises(r.RuleSetError, match="heavier units go lower"):
        r.parse_rule_set(json.dumps(rising))
    too_high = {**BASE, "ergonomics": {"max_hand_height_up_to_5kg_cm": sourced(180)}}
    with pytest.raises(r.RuleSetError, match="outside its range"):
        r.parse_rule_set(json.dumps(too_high))
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"].ergonomics
    assert [getattr(defaults, n).value for n in r.ErgonomicLimits.model_fields] == [
        25,
        175,
        150,
        130,
        110,
    ]
    assert not any(getattr(defaults, n).verified for n in r.ErgonomicLimits.model_fields)


@pytest.mark.req("ST-04")
def test_a_site_sets_stricter_ergonomic_limits_as_marked_overrides() -> None:
    defaults = r.load_default_rule_sets()["TLO-DEFAULTS"]
    source = "occupational physician, site 4"
    site = r.with_overrides(defaults, {
        "ergonomics.manual_handling_max_kg": value(23, source),
        "ergonomics.max_hand_height_15_25kg_cm": value(100, source)})  # fmt: skip
    assert site.ergonomics.manual_handling_max_kg == value(
        23, "client override: occupational physician, site 4"
    )
    assert site.ergonomics.max_hand_height_15_25kg_cm is not None
    assert site.ergonomics.max_hand_height_15_25kg_cm.value == 100
    combined = r.strictest([defaults, site])
    assert (
        combined.ergonomics.max_hand_height_15_25kg_cm == site.ergonomics.max_hand_height_15_25kg_cm
    )


@pytest.mark.req("ST-04")
def test_combined_sets_never_let_a_heavier_band_go_higher() -> None:
    light = r.RuleSet(id="A", version="2026.1", valid_from=dt.date(2026, 1, 1), kind="law",
                      jurisdiction="EU", title="A",
                      ergonomics={"max_hand_height_up_to_5kg_cm": value(100)})  # fmt: skip
    heavy = r.RuleSet(id="B", version="2026.1", valid_from=dt.date(2026, 1, 1), kind="law",
                      jurisdiction="EU", title="B",
                      ergonomics={"max_hand_height_5_10kg_cm": value(150)})  # fmt: skip
    combined = r.strictest([light, heavy]).ergonomics
    clamped = combined.max_hand_height_5_10kg_cm
    assert clamped is not None
    assert clamped.value == 100
    assert clamped.source.startswith("clamped to a lighter band: ")
