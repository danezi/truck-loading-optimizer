"""Independent load plan validator of the Truck Loading Optimizer.

Re-checks every plan with its own implementation of each hard constraint and never imports
``tlo_engine`` (N-version principle, spec OP-07 and QL-02). Checks: geometry, zones and doors
(:mod:`tlo_validator.geometry`).
"""

from tlo_domain import describe

from tlo_validator.geometry import check_geometry

__all__ = ["check_geometry", "component_name"]
__version__ = "0.1.0"


def component_name() -> str:
    """Return the human-readable name of this component.

    Example:
        >>> component_name()
        'Truck Loading Optimizer validator (units: cm, kg, N)'
    """
    return describe("validator")
