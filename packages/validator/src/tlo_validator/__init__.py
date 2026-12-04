"""Independent load plan validator of the Truck Loading Optimizer.

Re-checks every plan with its own implementation of each hard constraint and never imports
``tlo_engine`` (N-version principle, spec OP-07 and QL-02). Checks: geometry, zones and doors
(:mod:`tlo_validator.geometry`); support, loading order, orientation and stacking
(:mod:`tlo_validator.stacking`); load propagation and crush (:mod:`tlo_validator.loads`);
payload, axle loads, load curve and centre of gravity (:mod:`tlo_validator.axles`).
"""

from tlo_domain import describe

from tlo_validator.axles import LoadState, check_axles, load_states
from tlo_validator.geometry import check_geometry
from tlo_validator.loads import LoadDistribution, check_loads, propagate_loads
from tlo_validator.stacking import check_stacking

__all__ = [
    "LoadDistribution",
    "LoadState",
    "check_axles",
    "check_geometry",
    "check_loads",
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
