"""Shared domain models and units of the Truck Loading Optimizer.

This is the only package shared by the engine, the validator and the API (CLAUDE.md section 3).
Lengths are in cm, masses in kg and forces in N everywhere inside the system. The package holds
value types and conversions only, never loading rules (ADR-0004).
"""

from tlo_domain.about import PROJECT_NAME, UNITS, describe
from tlo_domain.base import DomainModel
from tlo_domain.geometry import Box, Dimensions, Point3
from tlo_domain.orientation import Orientation, distinct_orientations, rotate
from tlo_domain.units import (
    ForceUnit,
    LengthUnit,
    MassUnit,
    UnitConversionError,
    convert_force,
    convert_length,
    convert_mass,
    from_cm,
    from_kg,
    from_newton,
    to_cm,
    to_kg,
    to_newton,
)
from tlo_domain.vehicle import (
    BodyCertification,
    BodyType,
    Equipment,
    Floor,
    FloorMaterial,
    LashingPoint,
    LoadCurvePoint,
    Opening,
    OperatingMass,
    Support,
    SupportKind,
    TareSource,
    Tractor,
    Vehicle,
    VehicleKind,
    VehicleWeights,
    Wall,
    Zone,
    ZoneKind,
)

__all__ = [
    "PROJECT_NAME",
    "UNITS",
    "BodyCertification",
    "BodyType",
    "Box",
    "Dimensions",
    "DomainModel",
    "Equipment",
    "Floor",
    "FloorMaterial",
    "ForceUnit",
    "LashingPoint",
    "LengthUnit",
    "LoadCurvePoint",
    "MassUnit",
    "Opening",
    "OperatingMass",
    "Orientation",
    "Point3",
    "Support",
    "SupportKind",
    "TareSource",
    "Tractor",
    "UnitConversionError",
    "Vehicle",
    "VehicleKind",
    "VehicleWeights",
    "Wall",
    "Zone",
    "ZoneKind",
    "convert_force",
    "convert_length",
    "convert_mass",
    "describe",
    "distinct_orientations",
    "from_cm",
    "from_kg",
    "from_newton",
    "rotate",
    "to_cm",
    "to_kg",
    "to_newton",
]
__version__ = "0.1.0"
