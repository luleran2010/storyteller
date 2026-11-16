"""Input models: what the integrating system has to supply for one ship and one reporting period.

Validation runs against an Annex II table (the bundled one unless another is passed via
``ReportingInput.model_validate(data, context={"table": table})``), so regulatory input
errors surface as ordinary Pydantic ``ValidationError``s before any calculation runs.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from storyteller.calc.modules.fueleu.enums import ConsumerType, EnergyScope, FuelClass
from storyteller.calc.modules.fueleu.factors import EmissionFactorTable, default_table

PositiveDecimal = Annotated[Decimal, Field(gt=0)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0)]
Percent = Annotated[Decimal, Field(ge=0, le=100)]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ConsumerUnit(_Model):
    """A fuel consumer unit on board (Annex I index j)."""

    id: str = Field(description="Identifier used in the monitoring plan, e.g. 'ME1', 'AE2', 'BLR1'")
    type: ConsumerType
    description: str | None = None


class WindAssist(_Model):
    """Data for the wind-assisted propulsion reward factor (Annex I)."""

    p_wind_kw: NonNegativeDecimal = Field(description="Available effective wind power, f_eff × P_eff (MEPC.1/Circ.896)")
    p_prop_kw: PositiveDecimal = Field(description="Propulsion power P_ME (+ P_PTI,shaft where shaft motors are installed)")


class Ship(_Model):
    imo: str = Field(pattern=r"^\d{7}$")
    name: str
    gross_tonnage: PositiveDecimal | None = None
    consumer_units: tuple[ConsumerUnit, ...]
    wind_assist: WindAssist | None = None

    @field_validator("gross_tonnage")
    @classmethod
    def _in_scope(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= 5000:
            raise ValueError("Regulation (EU) 2023/1805 applies to ships above 5 000 GT (Art. 2(1))")
        return v

    @field_validator("consumer_units")
    @classmethod
    def _unique_consumers(cls, v: tuple[ConsumerUnit, ...]) -> tuple[ConsumerUnit, ...]:
        ids = [c.id for c in v]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Consumer unit ids must be unique, got {ids}")
        if not v:
            raise ValueError("At least one consumer unit is required")
        return v


class CertifiedWtT(_Model):
    """Fuel-level values that may diverge from Annex II defaults when certified (Art. 10(3)-(4))."""

    lcv_mj_per_g: PositiveDecimal | None = None
    wtt_gco2eq_per_mj: NonNegativeDecimal | None = Field(default=None, description="Certified WtT emission factor")
    e_value_gco2eq_per_mj: Decimal | None = Field(
        default=None,
        description="Biofuels only: E per Directive (EU) 2018/2001. WtT is derived as E - Cf_CO2 / LCV (Annex II col. 4(a))",
    )
    certificate_ref: str | None = None

    @model_validator(mode="after")
    def _one_wtt_source(self) -> CertifiedWtT:
        if self.wtt_gco2eq_per_mj is not None and self.e_value_gco2eq_per_mj is not None:
            raise ValueError("Give either wtt_gco2eq_per_mj or e_value_gco2eq_per_mj, not both")
        return self


class Fuel(_Model):
    """A fuel delivered to the ship in the reporting period (Annex I index i)."""

    id: str = Field(description="Your label, e.g. 'HFO' or 'bio-methanol batch 3'")
    pathway: str = Field(description="Annex II pathway id, e.g. 'HFO', 'LNG', 'E_METHANOL'")
    certified: CertifiedWtT | None = None
    apply_rfnbo_reward: bool = Field(default=True, description="Use RWD = 2 for RFNBO in 2025-2033 (Art. 5(1))")


class CertifiedTtW(_Model):
    """Consumer-level TtW factors certified by lab testing or direct measurement (Art. 10(5))."""

    cf_co2: NonNegativeDecimal | None = None
    cf_ch4: NonNegativeDecimal | None = None
    cf_n2o: NonNegativeDecimal | None = None
    c_slip_pct: Percent | None = None
    certificate_ref: str | None = None


class FuelConsumption(_Model):
    """Mass of fuel i consumed by consumer unit j (M_i,j), within one Article 2 scope."""

    id: str | None = Field(default=None, description="Optional stable id; defaults to the 1-based position")
    fuel_id: str
    consumer_id: str
    mass_t: NonNegativeDecimal
    scope: EnergyScope = EnergyScope.INTRA_EU
    certified_ttw: CertifiedTtW | None = None
    source: str | None = Field(default=None, description="Provenance, e.g. bunker delivery note or report section")


class OPSConnection(_Model):
    """Electricity delivered at berth through one OPS connection point (Annex I index k)."""

    id: str
    electricity_mj: NonNegativeDecimal
    wtt_gco2eq_per_mj: NonNegativeDecimal = Field(description="WtT factor of the electricity delivered (EU energy mix)")
    source: str | None = None


class ReportingInput(_Model):
    ship: Ship
    year: int = Field(ge=2025, le=2050, description="Reporting period (calendar year)")
    fuels: tuple[Fuel, ...]
    consumption: tuple[FuelConsumption, ...]
    ops: tuple[OPSConnection, ...] = ()
    consecutive_deficit_periods: int = Field(
        default=1, ge=1, description="n in Art. 23(2): consecutive periods with a deficit, including this one"
    )
    rfnbo_subtarget_applies: bool = Field(default=False, description="Whether the 2 % RFNBO subtarget of Art. 5(3) applies")
    rfnbo_price_difference_eur_per_t: NonNegativeDecimal | None = Field(
        default=None, description="Pd in Annex IV Part B(b), set by implementing act"
    )

    @model_validator(mode="after")
    def _cross_checks(self, info: ValidationInfo) -> ReportingInput:
        table: EmissionFactorTable = (info.context or {}).get("table") or default_table()

        fuel_ids = [f.id for f in self.fuels]
        if len(fuel_ids) != len(set(fuel_ids)):
            raise ValueError(f"Fuel ids must be unique, got {fuel_ids}")
        fuels = {f.id: f for f in self.fuels}
        consumers = {c.id for c in self.ship.consumer_units}

        for f in self.fuels:
            try:
                p = table.pathway(f.pathway)
            except KeyError as e:
                raise ValueError(str(e)) from None
            c = f.certified
            if c and p.fuel_class == FuelClass.FOSSIL and c.wtt_gco2eq_per_mj is not None:
                raise ValueError(f"Fuel {f.id!r}: WtT defaults for fossil fuels may not be diverged from (Art. 10(4))")
            if c and c.e_value_gco2eq_per_mj is not None and p.fuel_class != FuelClass.BIOFUEL:
                raise ValueError(f"Fuel {f.id!r}: an E value is only meaningful for biofuels (Annex II col. 4(a))")

        seen_ids: set[str] = set()
        for n, row in enumerate(self.consumption, start=1):
            rid = row.id or str(n)
            if rid in seen_ids:
                raise ValueError(f"Duplicate consumption id {rid!r}")
            seen_ids.add(rid)
            if row.fuel_id not in fuels:
                raise ValueError(f"Consumption {rid}: unknown fuel_id {row.fuel_id!r}")
            if row.consumer_id not in consumers:
                raise ValueError(f"Consumption {rid}: unknown consumer_id {row.consumer_id!r}")
            fc = table.pathway(fuels[row.fuel_id].pathway).fuel_class
            if row.certified_ttw and row.certified_ttw.cf_co2 is not None and fc == FuelClass.FOSSIL:
                raise ValueError(
                    f"Consumption {rid}: TtW CO2 factors for fossil fuels may not be diverged from (Art. 10(5))"
                )

        ops_ids = [o.id for o in self.ops]
        if len(ops_ids) != len(set(ops_ids)):
            raise ValueError(f"OPS connection ids must be unique, got {ops_ids}")

        if self.rfnbo_subtarget_applies:
            if self.year < 2034:
                raise ValueError("The RFNBO subtarget can only apply from 2034 (Art. 5(3))")
            if self.rfnbo_price_difference_eur_per_t is None:
                raise ValueError("rfnbo_price_difference_eur_per_t (Pd) is required when the RFNBO subtarget applies")
        return self

    def consumption_id(self, index: int) -> str:
        row = self.consumption[index]
        return row.id or str(index + 1)
