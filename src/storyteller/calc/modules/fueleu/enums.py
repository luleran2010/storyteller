from __future__ import annotations

from decimal import Decimal
from enum import StrEnum


class FuelClass(StrEnum):
    """Column 1 of Annex II."""

    FOSSIL = "fossil"
    BIOFUEL = "biofuel"
    RFNBO = "rfnbo"


class ConsumerType(StrEnum):
    """Fuel consumer unit classes (Annex I index j, Annex II column 5)."""

    ICE = "ICE"  # generic diesel/otto internal combustion engine
    LNG_OTTO_MS = "LNG_OTTO_MS"  # LNG Otto, dual fuel, medium speed
    LNG_OTTO_SS = "LNG_OTTO_SS"  # LNG Otto, dual fuel, slow speed
    LNG_DIESEL_SS = "LNG_DIESEL_SS"  # LNG Diesel, dual fuel, slow speed
    LBSI = "LBSI"  # lean-burn spark-ignited
    FUEL_CELL = "FUEL_CELL"
    BOILER = "BOILER"
    INCINERATOR = "INCINERATOR"

    @property
    def is_ice(self) -> bool:
        return self in {
            ConsumerType.ICE,
            ConsumerType.LNG_OTTO_MS,
            ConsumerType.LNG_OTTO_SS,
            ConsumerType.LNG_DIESEL_SS,
            ConsumerType.LBSI,
        }


class EnergyScope(StrEnum):
    """Which part of Article 2(1) a quantity of energy falls under."""

    AT_BERTH_EU = "at_berth_eu"  # Art. 2(1)(a): 100 %
    INTRA_EU = "intra_eu"  # Art. 2(1)(b): 100 %
    OUTERMOST_REGION = "outermost_region"  # Art. 2(1)(c): 50 %
    EXTRA_EU = "extra_eu"  # Art. 2(1)(d): 50 %

    @property
    def share(self) -> Decimal:
        return Decimal("1") if self in {EnergyScope.AT_BERTH_EU, EnergyScope.INTRA_EU} else Decimal("0.5")

    @property
    def legal_ref(self) -> str:
        point = {"at_berth_eu": "a", "intra_eu": "b", "outermost_region": "c", "extra_eu": "d"}[self.value]
        return f"Art. 2(1)({point})"
