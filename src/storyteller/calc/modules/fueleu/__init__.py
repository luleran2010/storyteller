"""Traceable FuelEU Maritime calculations (Regulation (EU) 2023/1805)."""

from storyteller.calc.modules.fueleu.assess import ComplianceResult, assess
from storyteller.calc.modules.fueleu.enums import ConsumerType, EnergyScope, FuelClass
from storyteller.calc.modules.fueleu.factors import EmissionFactorTable, FactorResolutionError, default_table, load_table
from storyteller.calc.modules.fueleu.models import (
    CertifiedTtW,
    CertifiedWtT,
    ConsumerUnit,
    Fuel,
    FuelConsumption,
    OPSConnection,
    ReportingInput,
    Ship,
    WindAssist,
)
from storyteller.calc.modules.fueleu.flexibility import CarryForward, FlexibilityError, Settlement, no_port_call_penalty, settle
from storyteller.calc.modules.fueleu.pooling import Pool, PooledResult, PoolMember, check_one_pool_per_ship, greedy_allocation
from storyteller.tracecalc.trace import CalcStep, Trace

__all__ = [
    "CarryForward",
    "FlexibilityError",
    "Pool",
    "PoolMember",
    "PooledResult",
    "Settlement",
    "check_one_pool_per_ship",
    "greedy_allocation",
    "no_port_call_penalty",
    "settle",
    "CalcStep",
    "CertifiedTtW",
    "CertifiedWtT",
    "ComplianceResult",
    "ConsumerType",
    "ConsumerUnit",
    "EmissionFactorTable",
    "EnergyScope",
    "FactorResolutionError",
    "Fuel",
    "FuelClass",
    "FuelConsumption",
    "OPSConnection",
    "ReportingInput",
    "Ship",
    "Trace",
    "WindAssist",
    "assess",
    "default_table",
    "load_table",
]
