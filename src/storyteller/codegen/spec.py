"""Calculation specification (plan 6.1 A): what a regulation or methodology document defines, ready for review.

Formula language (parsed with Python's ast, so it is safe and deterministic to translate):
    + - * / **, numbers, quantity ids, and the functions
    interp(curve, x)    linear interpolation in a curve input (load point -> value); records both bracketing points
    lookup(table, key)  a value from a table input (key -> value), key being a text input such as a country
    sum(q)              the sum of a per-item quantity over all items (e.g. all sites)
    min(a, b), max(a, b)
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

Kind = Literal["input", "constant", "factor", "calculated"]


class Quantity(BaseModel):
    id: str
    label: str
    unit: str
    kind: Kind
    symbol: str | None = None
    formula: str | None = None            # calculated quantities only, over ids of other quantities
    value: Decimal | None = None          # constants
    reference: str | None = None          # section the definition comes from
    source_quote: str | None = None       # the sentence or equation it was taken from (verified verbatim)
    output: bool = False
    optional: bool = False
    default: Decimal | None = None        # used when an optional input is missing
    structure: Literal["scalar", "curve", "table", "text"] = "scalar"
    per: str | None = None                # item dimension (e.g. "site"): one value per item
    binding: str | None = None            # fact key template for the runner, e.g. "product.{product}.rated_mw"
    scope: str | None = None              # step-level qualifier scope (e.g. scope1 for a Scope 1 total)


class WorkedExample(BaseModel):
    name: str
    inputs: dict[str, Any]                # scalars, {point: value} curves, {key: value} tables, {item: {...}} items
    expected: dict[str, Decimal]
    tolerance_pct: Decimal = Decimal("0.5")
    source: str | None = None             # where the example is printed


class Property(BaseModel):
    kind: Literal["non_negative", "linear_in"]
    output: str
    input: str | None = None              # linear_in: doubling this input doubles the output


class Reference(BaseModel):
    document: str
    version: str
    date: str | None = None


class CalcSpec(BaseModel):
    module: str
    name: str
    reference: Reference
    scope: str
    version: str = "1.0"
    items: dict[str, str] = Field(default_factory=dict)   # item dimension -> request parameter holding the items
    params: dict[str, dict[str, Any]] = Field(default_factory=dict)   # request parameters (runner)
    quantities: list[Quantity]
    worked_examples: list[WorkedExample] = []
    properties: list[Property] = []
    open_questions: list[str] = []
    reviewed_by: str | None = None

    def q(self, id: str) -> Quantity:
        for x in self.quantities:
            if x.id == id:
                return x
        raise KeyError(id)

    @property
    def outputs(self) -> list[str]:
        return [x.id for x in self.quantities if x.output]


def load_spec(path: Path) -> CalcSpec:
    return CalcSpec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def dump_spec(spec: CalcSpec, path: Path) -> None:
    data = spec.model_dump(mode="json", exclude_none=True, exclude_defaults=False)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
