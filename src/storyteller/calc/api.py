"""Calculation module API (plan 5.5, 4b). Company-agnostic; the generator (section 6) produces this shape.

A module gets ``Sourced`` inputs (value + evidence + alternatives + basis) bound by the runner from
the fact store, records every input and every step in a ``Trace``, and returns headline steps.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict

from storyteller.tracecalc import Alternative, Basis, CalcStep, Evidence, Qualifiers, StepKind, Trace


class CalcModuleSpec(BaseModel):
    id: str
    name: str
    version: str                      # code version of the module
    reference_document: str           # document the formulas come from
    reference_version: str
    outputs: list[str]                # headline step ids
    scope: str                        # qualifier scope of the outputs


class Sourced(BaseModel):
    """A bound input: a value with the evidence it was read from and the frame it carries."""

    model_config = ConfigDict(frozen=True)

    key: str                          # fact key it was resolved from
    value: Decimal | str
    unit: str | None = None
    evidence: tuple[Evidence, ...] = ()
    alternatives: tuple[Alternative, ...] = ()
    basis: Basis = "reported"
    method: str | None = None
    project: str | None = None        # set when the value is a project assumption (phase 4)

    @property
    def d(self) -> Decimal:
        if isinstance(self.value, str):
            raise TypeError(f"{self.key} is a text value: {self.value!r}")
        return self.value


Curve = dict[Decimal, Sourced]          # load point -> value


class ModuleResult(BaseModel):
    headline: dict[str, CalcStep]
    trace: Trace


class CalcError(ValueError):
    """Inputs are missing or inconsistent; the message says which and why."""


class CalcModule(Protocol):
    spec: ClassVar[CalcModuleSpec]

    def compute(self, inputs: dict[str, Any], params: dict[str, Any]) -> ModuleResult: ...


_KIND_BASIS: dict[str, str] = {"input": "reported", "factor": "default_factor", "constant": "default_factor"}


def record_input(trace: Trace, id: str, label: str, src: Sourced, *, kind: StepKind = "input",
                 legal_ref: str | None = None, notes: tuple[str, ...] = ()) -> CalcStep:
    """Record a bound input; the step carries its evidence, rejected alternatives and basis."""
    q = None
    if src.basis != _KIND_BASIS.get(kind) or src.project or src.method:
        fields: dict[str, Any] = {"basis": src.basis}
        if src.project:
            fields["project"] = src.project
        if src.method:
            fields["method"] = src.method
        q = Qualifiers(**fields)
    return trace.record(id, label, src.d, src.unit or "-", kind=kind, legal_ref=legal_ref,
                        evidence=src.evidence, alternatives=src.alternatives, qualifiers=q,
                        notes=(f"fact {src.key}", *notes))
