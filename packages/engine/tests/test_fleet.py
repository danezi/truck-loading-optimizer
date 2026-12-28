"""Tests for tlo_engine.fleet (plan step P2.26; CA-03, CA-02, LI-04, SA-06, OP-05; ADR-0057).

Acceptance criteria: every vehicle plan of a split passes the independent validator; the same
input and seed give byte-identical results.
"""

from __future__ import annotations

import copy
import json
from collections import Counter
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, VAN, box, errors
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.load_list import LoadList, Priority
from tlo_domain.plan import UnplacedReason
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, fleet
from tlo_engine.fleet import (
    MAX_FLEET_VEHICLES,
    FleetObjective,
    FleetSplit,
    FleetVehicle,
    KeepTogether,
    UnassignedReason,
    split_load,
)

CRATE = {"type": "wooden_crate"}


def van(length: float, name: str) -> Vehicle:
    data: dict[str, Any] = copy.deepcopy(VAN)
    data["name"] = name
    data["interior"]["length_cm"] = length
    data["supports"][1]["x_cm"] = min(data["supports"][1]["x_cm"], length - 50)
    return Vehicle.model_validate(data)


SMALL, MEDIUM, LARGE = van(200, "Small van"), van(300, "Medium van"), van(420, "Large van")


def crate(mass: float = 40) -> dict[str, Any]:
    return box((100, 80, 80), mass, packaging=CRATE)


def listing(lines: list[dict[str, Any]], stops: int = 0) -> LoadList:
    data: dict[str, Any] = {"name": "round", "lines": [{"id": f"L{i}", **line}
                                                     for i, line in enumerate(lines)]}  # fmt: skip
    if stops:
        data["stops"] = [{"id": f"S{s}", "sequence": s} for s in range(1, stops + 1)]
    return LoadList.model_validate(data)


def split(load_list: LoadList, fleet: list[FleetVehicle], **extra: Any) -> FleetSplit:
    return split_load(load_list, fleet, RULES, COMPAT, ADR, seed=3, **extra)


def check_partition(load_list: LoadList, result: FleetSplit) -> None:
    """Every original unit is in exactly one vehicle or unassigned, as itself; plans are clean."""
    carried = [u for load in result.loads for u in load.source_unit_ids]
    original = {u.id: u for u in load_list.expand()}
    assert Counter(carried + [u.unit_id for u in result.unassigned]) == Counter(list(original))
    for load in result.loads:
        assert load.plan.unplaced == ()
        own = load.plan.load_list.expand()
        assert len(load.source_unit_ids) == len(own)
        for unit, source in zip(own, load.source_unit_ids, strict=True):
            first = original[source]
            assert (unit.line_id, unit.article, unit.stop_id, unit.priority) == (
                first.line_id,
                first.article,
                first.stop_id,
                first.priority,
            )
        assert errors(load.plan) == []
    mandatory = sum(1 for u in result.unassigned
                    if original[u.unit_id].priority is Priority.MANDATORY)  # fmt: skip
    assert result.mandatory_unassigned == mandatory
    assert result.complete is (mandatory == 0)
    ids = [load.vehicle_id for load in result.loads]
    assert len(set(ids)) == len(ids)


# -- inputs ------------------------------------------------------------------------------------


@pytest.mark.req("CA-03")
def test_the_fleet_is_checked_at_the_boundary() -> None:
    load = listing([{"article": crate()}])
    with pytest.raises(ValueError, match="empty"):
        split(load, [])
    with pytest.raises(ValueError, match="unique"):
        split(load, [FleetVehicle("a", SMALL), FleetVehicle("a", LARGE)])
    with pytest.raises(ValueError, match="every fleet vehicle or for none"):
        split(load, [FleetVehicle("a", SMALL, cost=10), FleetVehicle("b", LARGE)])
    with pytest.raises(ValueError, match="needs a cost"):
        split(load, [FleetVehicle("a", SMALL)], objective=FleetObjective.COST)
    with pytest.raises(ValueError, match="at most"):
        split(load, [FleetVehicle("a", SMALL, count=MAX_FLEET_VEHICLES + 1)])
    with pytest.raises(ValueError, match="clock"):
        split(load, [FleetVehicle("a", SMALL)], parameters=EngineParameters(time_budget_s=1))
    for bad in ({"count": 0}, {"cost": -1.0}, {"cost": float("nan")}):
        with pytest.raises(ValueError, match=r"count|cost"):
            FleetVehicle("a", SMALL, **bad)
    for name in ("", " ", "a#1", "x" * 65):
        with pytest.raises(ValueError, match="identifier"):
            FleetVehicle(name, SMALL)


@pytest.mark.req("CA-03")
def test_the_objective_is_the_cost_only_when_every_vehicle_has_one() -> None:
    load = listing([{"article": crate()}])
    assert split(load, [FleetVehicle("a", SMALL)]).objective is FleetObjective.VEHICLE_COUNT
    costed = split(load, [FleetVehicle("a", SMALL, cost=50)])
    assert costed.objective is FleetObjective.COST
    assert costed.total_cost == 50
    counted = split(load, [FleetVehicle("a", SMALL, cost=50)],
                    objective=FleetObjective.VEHICLE_COUNT)  # fmt: skip
    assert counted.total_cost is None


# -- assignment --------------------------------------------------------------------------------


@pytest.mark.req("CA-03", "CA-02")
def test_a_load_for_one_vehicle_goes_into_the_smallest_that_takes_it() -> None:
    load = listing([{"article": crate(), "quantity": 2}])
    fleet = [FleetVehicle("large", LARGE), FleetVehicle("medium", MEDIUM),
             FleetVehicle("small", SMALL)]  # fmt: skip
    result = split(load, fleet)
    assert [x.vehicle_id for x in result.loads] == ["small#1"]
    assert result.unassigned == ()
    assert result.splits == ()
    assert result.complete
    check_partition(load, result)


@pytest.mark.req("CA-03")
def test_the_cheapest_vehicle_that_takes_it_all_is_kept() -> None:
    load = listing([{"article": crate(), "quantity": 2}])
    fleet = [FleetVehicle("large", LARGE, cost=100), FleetVehicle("small", SMALL, cost=90)]
    result = split(load, fleet)
    assert [x.fleet_id for x in result.loads] == ["small"]
    assert result.total_cost == 90


@pytest.mark.req("CA-03", "LI-04")
def test_stops_stay_together_when_each_fits_one_vehicle() -> None:
    load = listing([{"article": crate(), "quantity": 6, "stop_id": f"S{s}"}
                    for s in (1, 2, 3)], stops=3)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM, count=3)])
    assert result.splits == ()
    stops_per_vehicle = [{u.stop_id for u in x.plan.load_list.expand()} for x in result.loads]
    assert sorted(s for stops in stops_per_vehicle for s in stops) == ["S1", "S2", "S3"]
    check_partition(load, result)


@pytest.mark.req("CA-03", "LI-04")
def test_a_block_larger_than_any_vehicle_is_cut_and_reported() -> None:
    load = listing([{"article": crate(), "quantity": 30}])
    result = split(load, [FleetVehicle("van", MEDIUM, count=4)])
    assert result.vehicle_count >= 2
    assert len(result.splits) == 1
    assert result.splits[0].line_id == "L0"
    assert result.splits[0].vehicle_ids == tuple(x.vehicle_id for x in result.loads)
    check_partition(load, result)


@pytest.mark.req("CA-03", "OP-06")
def test_units_keep_their_original_identifiers_across_vehicles() -> None:
    load = listing([{"article": crate(), "quantity": 30}])
    result = split(load, [FleetVehicle("van", MEDIUM, count=4)])
    first, second = result.loads[0], result.loads[1]
    own = tuple(u.id for u in second.plan.load_list.expand())
    assert own[0] == "L0/1"  # the vehicle's own list numbers from 1 ...
    assert set(second.source_unit_ids).isdisjoint(first.source_unit_ids)  # ... the map does not
    assert second.source_unit_ids != own


@pytest.mark.req("CA-03", "OP-06")
def test_units_no_vehicle_can_take_carry_the_reason_of_the_engine() -> None:
    load = listing([{"article": crate()}, {"article": box((500, 100, 100), 50)}])
    result = split(load, [FleetVehicle("small", SMALL), FleetVehicle("medium", MEDIUM)])
    assert result.vehicle_count == 1
    (left,) = result.unassigned
    assert left.unit_id == "L1/1"
    assert left.reason is UnassignedReason.REFUSED_BY_EVERY_VEHICLE
    assert left.engine_reason is UnplacedReason.DOES_NOT_FIT_VEHICLE
    assert not result.complete


@pytest.mark.req("CA-03", "OP-06")
def test_when_every_vehicle_is_used_the_rest_is_reported_as_fleet_exhausted() -> None:
    load = listing([{"article": crate(), "quantity": 40}])
    result = split(load, [FleetVehicle("small", SMALL)])
    assert result.vehicle_count == 1
    assert result.unassigned
    assert {u.reason for u in result.unassigned} == {UnassignedReason.FLEET_EXHAUSTED}
    check_partition(load, result)


@pytest.mark.req("SA-06", "CA-03")
def test_optional_units_never_open_a_vehicle() -> None:
    load = listing([{"article": crate(), "quantity": 2},
                    {"article": crate(), "quantity": 40, "priority": "optional",
                     "group": "spare"}])  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM, count=3)])
    assert result.vehicle_count == 1
    assert result.complete
    assert result.unassigned
    for left in result.unassigned:
        assert left.unit_id.startswith("L1/")
        assert left.engine_reason is not None
    check_partition(load, result)


@pytest.mark.req("SA-06", "CA-03")
def test_a_group_of_optional_units_alone_is_reported_as_optional_only() -> None:
    load = listing([{"article": crate(), "quantity": 2},
                    {"article": box((400, 170, 180), 30), "priority": "optional",
                     "group": "spare"}])  # fmt: skip
    result = split(load, [FleetVehicle("small", SMALL), FleetVehicle("large", LARGE)])
    assert [x.fleet_id for x in result.loads] == ["small"]
    (left,) = result.unassigned
    assert left.reason is UnassignedReason.OPTIONAL_ONLY
    check_partition(load, result)


@pytest.mark.req("AD-01", "CA-03")
def test_incompatible_dangerous_goods_travel_in_different_vehicles() -> None:
    def goods(un: str, adr_class: str, labels: list[str], code: str | None = None) -> Any:
        data: dict[str, Any] = {"un_number": un, "adr_class": adr_class, "labels": labels}
        if code:
            data["classification_code"] = code
        return box((60, 40, 40), 20, categories=(), dangerous_goods=data)

    load = listing([{"article": goods("1203", "3", ["3"])},
                    {"article": goods("0081", "1", ["1"], "1.1D")}])  # fmt: skip
    result = split(load, [FleetVehicle("van", SMALL, count=2)])
    assert result.vehicle_count == 2
    assert result.unassigned == ()
    check_partition(load, result)


@pytest.mark.req("CA-03", "OP-05")
def test_a_vehicle_used_up_is_never_used_twice_and_counts_are_respected() -> None:
    load = listing([{"article": crate(), "quantity": 60}])
    result = split(load, [FleetVehicle("medium", MEDIUM, count=2), FleetVehicle("small", SMALL)])
    used = Counter(x.fleet_id for x in result.loads)
    assert used["medium"] <= 2
    assert used["small"] <= 1
    check_partition(load, result)


# -- determinism -------------------------------------------------------------------------------


def dump(result: FleetSplit) -> str:
    return json.dumps({
        "loads": [[x.vehicle_id, x.source_unit_ids, x.plan.model_dump_json(), x.fill_rate]
                  for x in result.loads],
        "unassigned": [[u.unit_id, u.reason, u.engine_reason, u.detail]
                       for u in result.unassigned],
        "splits": [[s.stop_id, s.group, s.line_id, s.vehicle_ids] for s in result.splits],
        "cost": result.total_cost,
    })  # fmt: skip


@pytest.mark.req("OP-05", "CA-03")
def test_the_same_input_and_seed_give_byte_identical_results_whatever_the_fleet_order() -> None:
    load = listing([{"article": crate(), "quantity": 8, "stop_id": "S1"},
                    {"article": crate(30), "quantity": 9, "stop_id": "S2"},
                    {"article": box((60, 40, 40), 10), "quantity": 5, "stop_id": "S2",
                     "priority": "optional"}], stops=2)  # fmt: skip
    fleet = [FleetVehicle("medium", MEDIUM, count=2), FleetVehicle("small", SMALL),
             FleetVehicle("large", LARGE)]  # fmt: skip
    first = dump(split(load, fleet))
    assert dump(split(load, fleet)) == first
    assert dump(split(load, list(reversed(fleet)))) == first


@pytest.mark.req("LI-04")
@pytest.mark.parametrize(
    ("keep", "cut"),
    [(KeepTogether.STOP_AND_GROUP, False), (KeepTogether.STOP, True), (KeepTogether.LINE, False)],
)
def test_what_is_kept_together_follows_the_chosen_mode(keep: KeepTogether, cut: bool) -> None:
    # Two groups of one stop: each fits a van, both together do not (a van takes 6 crates).
    load = listing([{"article": crate(), "quantity": 4, "stop_id": "S1", "group": "a"},
                    {"article": crate(), "quantity": 4, "stop_id": "S1", "group": "b"}],
                   stops=1)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM, count=2)], keep_together=keep)
    assert result.keep_together is keep
    assert result.vehicle_count == 2
    assert bool(result.splits) is cut
    if cut:
        assert result.splits[0].stop_id == "S1"
    check_partition(load, result)


@pytest.mark.req("CA-03", "LI-04")
def test_the_room_left_takes_part_of_a_block_rather_than_leaving_it_out() -> None:
    # Pass 3: no van takes a third stop whole next to another, but the room left takes it.
    load = listing([{"article": crate(), "quantity": 5, "stop_id": "S1"},
                    {"article": crate(), "quantity": 5, "stop_id": "S2"},
                    {"article": crate(), "quantity": 2, "stop_id": "S3"}], stops=3)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM, count=2)])
    assert result.vehicle_count == 2
    assert result.unassigned == ()
    assert len(result.splits) == 1
    assert result.splits[0].vehicle_ids == ("van#1", "van#2")
    check_partition(load, result)


@pytest.mark.req("SA-06", "CA-03")
def test_mandatory_units_take_the_vehicle_before_desired_ones() -> None:
    load = listing([{"article": crate(), "quantity": 30, "stop_id": "S1"},
                    {"article": crate(), "quantity": 4, "stop_id": "S2", "priority": "desired"}],
                   stops=2)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM)])
    (only,) = result.loads
    assert {u.priority for u in only.plan.load_list.expand()} == {Priority.MANDATORY}
    assert {u.unit_id.split("/")[0] for u in result.unassigned} == {"L0", "L1"}
    check_partition(load, result)


@pytest.mark.req("SA-06", "CA-03")
def test_optional_units_never_keep_mandatory_units_out() -> None:
    # A and M fit one van together; the optional block O alone would fill most of it.
    load = listing([{"article": crate(), "quantity": 3, "stop_id": "S1"},
                    {"article": crate(), "quantity": 4, "stop_id": "S2", "priority": "optional"},
                    {"article": crate(), "quantity": 3, "stop_id": "S3"}], stops=3)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM)])
    (only,) = result.loads
    assert {u.line_id for u in only.plan.load_list.expand()} == {"L0", "L2"}
    assert result.complete
    assert {u.reason for u in result.unassigned} == {UnassignedReason.OPTIONAL_ONLY}
    check_partition(load, result)


@pytest.mark.req("SA-06")
def test_a_list_of_optional_units_only_opens_no_vehicle() -> None:
    load = listing([{"article": crate(), "quantity": 3, "priority": "optional"}])
    result = split(load, [FleetVehicle("van", MEDIUM)])
    assert result.loads == ()
    assert result.complete
    assert {u.reason for u in result.unassigned} == {UnassignedReason.OPTIONAL_ONLY}


@pytest.mark.req("CA-03", "OP-06")
def test_reaching_the_plan_budget_stops_the_split_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fleet, "MAX_PLANS", 3)
    load = listing([{"article": crate(), "quantity": 5, "stop_id": f"S{s}"} for s in (1, 2, 3)],
                   stops=3)  # fmt: skip
    result = split(load, [FleetVehicle("van", MEDIUM, count=3)])
    assert result.budget_reached
    assert result.unassigned
    assert {u.reason for u in result.unassigned} == {UnassignedReason.BUDGET_REACHED}
    check_partition(load, result)


@pytest.mark.req("CA-03", "OP-01")
def test_the_time_limit_stops_the_split_and_says_so() -> None:
    load = listing([{"article": crate(), "quantity": 5, "stop_id": f"S{s}"} for s in (1, 2, 3)],
                   stops=3)  # fmt: skip
    ticks = iter(range(1000))

    # Each reading is one second later: the limit of 2.5 s lets two plans be built.
    def clock() -> float:
        return float(next(ticks))

    result = split(load, [FleetVehicle("van", MEDIUM, count=3)], clock=clock, time_limit_s=2.5)
    assert result.budget_reached
    assert {u.reason for u in result.unassigned} == {UnassignedReason.BUDGET_REACHED}
    check_partition(load, result)


def test_a_time_limit_needs_a_clock_and_a_positive_value() -> None:
    load = listing([{"article": crate()}])
    with pytest.raises(ValueError, match="needs a clock"):
        split(load, [FleetVehicle("van", MEDIUM)], time_limit_s=1.0)
    with pytest.raises(ValueError, match="above 0"):
        split(load, [FleetVehicle("van", MEDIUM)], clock=lambda: 0.0, time_limit_s=0.0)


def test_a_long_list_name_is_shortened_in_the_plan_names() -> None:
    load = listing([{"article": crate()}]).model_copy(update={"name": "n" * 120})
    (only,) = split(load, [FleetVehicle("v" * 64, SMALL)]).loads
    assert len(only.plan.name) == 120
    assert only.plan.name.endswith(" - " + "v" * 64 + "#1")


# -- properties --------------------------------------------------------------------------------


@pytest.mark.req("CA-03", "SA-06", "OP-05")
@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    quantities=st.lists(st.integers(1, 12), min_size=1, max_size=3),
    priorities=st.lists(
        st.sampled_from(["mandatory", "desired", "optional"]), min_size=3, max_size=3
    ),
    vans=st.integers(1, 3),
    smalls=st.integers(0, 2),
)
def test_a_split_partitions_the_units_and_every_plan_is_valid(
    quantities: list[int], priorities: list[str], vans: int, smalls: int
) -> None:
    stops = len(quantities)
    load = listing([{"article": crate(), "quantity": q, "stop_id": f"S{i + 1}",
                     "priority": priorities[i]}
                    for i, q in enumerate(quantities)], stops=stops)  # fmt: skip
    fleet = [FleetVehicle("medium", MEDIUM, count=vans)]
    if smalls:
        fleet.append(FleetVehicle("small", SMALL, count=smalls))
    result = split(load, fleet)
    check_partition(load, result)
    used = Counter(x.fleet_id for x in result.loads)
    assert all(used[v.id] <= v.count for v in fleet)
    for one in result.loads:
        assert any(u.priority is not Priority.OPTIONAL for u in one.plan.load_list.expand())
    carriers: dict[str | None, set[str]] = {}
    for one in result.loads:
        for unit in one.plan.load_list.expand():
            carriers.setdefault(unit.stop_id, set()).add(one.vehicle_id)
    cut = {s.stop_id for s in result.splits}
    assert {s for s, v in carriers.items() if len(v) > 1} == cut
