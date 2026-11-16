"""Annex II default emission factors as versioned, validated data.

The Commission can amend Annex II by delegated act (Art. 4(4)), so the table is
data, not code: each JSON file is one version, and every assessment records the
table id it used.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from storyteller.calc.modules.fueleu.enums import ConsumerType, FuelClass

MARKERS = {"TBM", "N/A", "-", "E", "RED"}
DEFAULT_TABLE = "annex_ii_2023_1805.json"

Column = Literal["lcv", "wtt", "cf_co2", "cf_ch4", "cf_n2o", "c_slip"]
COLUMN_NUMBER: dict[str, int] = {"lcv": 3, "wtt": 4, "cf_co2": 6, "cf_ch4": 7, "cf_n2o": 8, "c_slip": 9}


class FactorResolutionError(LookupError):
    """Annex II gives no usable default; a certified value (Art. 10) must be supplied."""


def _check_cell(v: str) -> str:
    if v in MARKERS:
        return v
    try:
        Decimal(v)
    except InvalidOperation as e:
        raise ValueError(f"Cell must be a decimal string or one of {sorted(MARKERS)}, got {v!r}") from e
    return v


def is_number(cell: str) -> bool:
    return cell not in MARKERS


class ConsumerRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    consumer: str  # a ConsumerType value or "ALL_ICE"
    cf_co2: str
    cf_ch4: str
    cf_n2o: str
    c_slip: str

    @field_validator("cf_co2", "cf_ch4", "cf_n2o", "c_slip")
    @classmethod
    def _cells(cls, v: str) -> str:
        return _check_cell(v)


class Pathway(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    fuel_class: FuelClass
    name: str
    lcv: str
    wtt: str
    consumers: tuple[ConsumerRow, ...]

    @field_validator("lcv", "wtt")
    @classmethod
    def _cells(cls, v: str) -> str:
        return _check_cell(v)


class GWP100(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str
    co2: Decimal
    ch4: Decimal
    n2o: Decimal


class Resolved(BaseModel):
    """A factor value plus where it came from."""

    model_config = ConfigDict(frozen=True)

    value: Decimal
    origin: Literal["annex_ii", "annex_ii_fallback_rule", "certified", "not_applicable"]
    note: str | None = None
    source: str | None = None


class EmissionFactorTable(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    source: str
    transcription_notes: tuple[str, ...] = ()
    gwp100: GWP100
    pathways: tuple[Pathway, ...]

    @field_validator("pathways")
    @classmethod
    def _unique_ids(cls, v: tuple[Pathway, ...]) -> tuple[Pathway, ...]:
        ids = [p.id for p in v]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"Duplicate pathway ids: {sorted(dupes)}")
        return v

    # -- lookup -------------------------------------------------------------
    def pathway(self, pathway_id: str) -> Pathway:
        for p in self.pathways:
            if p.id == pathway_id:
                return p
        raise KeyError(f"Unknown Annex II pathway {pathway_id!r}. Known: {[p.id for p in self.pathways]}")

    def consumer_row(self, pathway_id: str, consumer: ConsumerType) -> tuple[ConsumerRow, str | None]:
        """Pick the Annex II row for a pathway/consumer pair. Returns (row, note)."""
        p = self.pathway(pathway_id)
        by_name = {r.consumer: r for r in p.consumers}
        if consumer.value in by_name:
            return by_name[consumer.value], None
        if consumer.is_ice:
            for generic in ("ALL_ICE", "ICE"):
                if generic in by_name:
                    return by_name[generic], None
        if consumer in (ConsumerType.BOILER, ConsumerType.INCINERATOR) and "ALL_ICE" in by_name:
            return by_name["ALL_ICE"], (
                f"Annex II has no {consumer.value.lower()} row for {pathway_id}; "
                "the 'ALL ICEs' row was applied. Confirm against your monitoring plan."
            )
        raise FactorResolutionError(
            f"Annex II has no row for pathway {pathway_id!r} in consumer class {consumer.value!r} "
            f"(available: {sorted(by_name)}). Supply certified TtW factors (Art. 10(5))."
        )

    # -- the TBM / N/A rule -------------------------------------------------
    def _column_values(self, fuel_class: FuelClass, column: Column) -> list[Decimal]:
        vals: list[Decimal] = []
        for p in self.pathways:
            if p.fuel_class != fuel_class:
                continue
            cells = [getattr(p, column)] if column in ("lcv", "wtt") else [getattr(r, column) for r in p.consumers]
            vals.extend(Decimal(c) for c in cells if is_number(c))
        return vals

    def resolve(self, fuel_class: FuelClass, column: Column, cell: str, where: str) -> Resolved:
        """Turn a raw Annex II cell into a number, applying the Annex II fallback rules.

        - A number is used as is.
        - '-' (not applicable) means zero.
        - 'TBM' / 'N/A' in emission factor columns 4, 6, 7, 8: highest default value of the
          same fuel class in that column; if the class has none, the least favourable fossil
          value in that column.
        - 'TBM' / 'N/A' in column 9 (C_slip) and column 3 (LCV), and 'E' / 'RED' anywhere,
          need a certified value.
        """
        n = COLUMN_NUMBER[column]
        if is_number(cell):
            return Resolved(value=Decimal(cell), origin="annex_ii")
        if cell == "-":
            return Resolved(value=Decimal(0), origin="not_applicable", note=f"Annex II column {n} is '-' (not applicable) for {where}; zero used.")
        if cell in ("E", "RED"):
            raise FactorResolutionError(
                f"Annex II column {n} for {where} is '{cell}': the value is set by Directive (EU) 2018/2001 "
                "and must be supplied as a certified value (Art. 10)."
            )
        # TBM or N/A
        if column in ("c_slip", "lcv"):
            raise FactorResolutionError(
                f"Annex II column {n} for {where} is '{cell}' and has no default; supply a certified value (Art. 10)."
            )
        class_vals = self._column_values(fuel_class, column)
        if class_vals:
            v = max(class_vals)
            return Resolved(
                value=v,
                origin="annex_ii_fallback_rule",
                note=f"Annex II column {n} is '{cell}' for {where}; highest default value of the "
                f"{fuel_class.value} class in that column applied ({v}).",
            )
        fossil_vals = self._column_values(FuelClass.FOSSIL, column)
        v = max(fossil_vals)
        return Resolved(
            value=v,
            origin="annex_ii_fallback_rule",
            note=f"Annex II column {n} is '{cell}' for {where} and the {fuel_class.value} class has no "
            f"default in that column; least favourable fossil value applied ({v}).",
        )


def load_table(path: str | Path | None = None) -> EmissionFactorTable:
    """Load an Annex II table. Without ``path`` the bundled original 2023 table is used."""
    if path is None:
        return default_table()
    return EmissionFactorTable.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def default_table() -> EmissionFactorTable:
    raw = resources.files(__package__).joinpath(DEFAULT_TABLE).read_text(encoding="utf-8")
    return EmissionFactorTable.model_validate(json.loads(raw))
