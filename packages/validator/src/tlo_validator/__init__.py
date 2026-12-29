"""Independent load plan validator of the Truck Loading Optimizer.

Re-checks every plan with its own implementation of each hard constraint and never imports
``tlo_engine`` (N-version principle, spec OP-07 and QL-02). Checks: geometry, zones and doors
(:mod:`tlo_validator.geometry`); support, loading order, orientation and stacking
(:mod:`tlo_validator.stacking`); load propagation and crush (:mod:`tlo_validator.loads`);
floor pressure and forklift floor load (:mod:`tlo_validator.floor`); ergonomic placing height
(:mod:`tlo_validator.ergonomics`); air-flow clearances of a reefer (:mod:`tlo_validator.airflow`);
payload, axle loads, load curve and centre of gravity (:mod:`tlo_validator.axles`); delivery
order, dangerous goods, food separation, compatibility and temperature
(:mod:`tlo_validator.cargo`); tipping, wall blocking and voids (:mod:`tlo_validator.securing`);
free-space reports (:mod:`tlo_validator.free_space`); dismantled objects loaded only in part
(:mod:`tlo_validator.objects`).
"""

from tlo_domain import describe

from tlo_validator.airflow import check_airflow
from tlo_validator.axles import LoadState, check_axles, load_states
from tlo_validator.cargo import check_cargo
from tlo_validator.ergonomics import check_ergonomics
from tlo_validator.floor import check_floor
from tlo_validator.free_space import check_free_spaces
from tlo_validator.geometry import check_geometry
from tlo_validator.loads import LoadDistribution, check_loads, propagate_loads
from tlo_validator.objects import check_objects
from tlo_validator.securing import SecuringReport, check_securing
from tlo_validator.stacking import check_stacking

__all__ = [
    "LoadDistribution",
    "LoadState",
    "SecuringReport",
    "check_airflow",
    "check_axles",
    "check_cargo",
    "check_ergonomics",
    "check_floor",
    "check_free_spaces",
    "check_geometry",
    "check_loads",
    "check_objects",
    "check_securing",
    "check_stacking",
    "component_name",
    "load_states",
    "propagate_loads",
]
__version__ = "0.1.0"


def component_name() -> str:
    """Return the human-readable name of this component.

    Example:
        >>> component_name()
        'Truck Loading Optimizer validator (units: cm, kg, N)'
    """
    return describe("validator")
