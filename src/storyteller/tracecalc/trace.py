"""Calculation trace: every number the system produces is a ``CalcStep``.

A step records its value, unit, symbolic formula, reference and the ids of the steps it was
computed from. ``Trace`` holds all steps of one calculation as a directed acyclic graph, so an
answer or narrative writer can walk from any headline figure back to the raw inputs and the
document that justifies each hop.

Generalised from the FuelEU library (plan 5.1):

- ``Evidence``: where an input was read (corpus path, locator, document status, quote).
- ``Alternative``: a competing value that lost, with the reason.
- ``Qualifiers``: the frame of a value (period, method, scope, basis, entity, project), derived
  by code. Trace-level qualifiers are defaults; a step may override single fields.

``legal_ref`` keeps its name but means "reference": a regulation article *or* a methodology
section ("Methodology note v3, section Reporting boundary and calculation method").
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

StepKind = Literal["input", "constant", "factor", "calculated"]
EvidenceStatus = Literal["current", "superseded", "expired", "unknown"]
Basis = Literal["reported", "calculated", "what_if", "assumption", "project_assumption", "default_factor"]
QUALIFIER_FIELDS = ("period", "method", "scope", "basis", "entity", "project")


class Evidence(BaseModel):
    """Where a value was read from."""

    model_config = ConfigDict(frozen=True)

    source: str = Field(description="Corpus-relative path")
    locator: str | None = Field(default=None, description="Section heading, sheet/cell, line range")
    status: EvidenceStatus = "unknown"
    doc_date: date | None = None
    quote: str | None = Field(default=None, description="Short verbatim snippet the value was read from")

    def label(self) -> str:
        return f"{self.source}#{self.locator}" if self.locator else self.source


class Alternative(BaseModel):
    """A competing value that was rejected, e.g. a questionnaire value overruled by a valid EPD."""

    model_config = ConfigDict(frozen=True)

    value: Decimal
    unit: str
    evidence: Evidence
    reason: str


class Qualifiers(BaseModel):
    """The frame of a value. Derived by code, never by the LLM.

    Only fields that were set explicitly (``model_fields_set``) override a parent's value, so a
    step can change one field (e.g. ``basis``) and inherit the rest from its trace.
    """

    model_config = ConfigDict(frozen=True)

    period: str | None = Field(default=None, description='"2025", "2025-Q3", "2025-YTD-Q3"')
    method: str | None = Field(default=None, description='Module + reference version, e.g. "cat11 v3"')
    scope: str | None = Field(default=None, description='Profile vocabulary: "scope1", "cat11", "fueleu", ...')
    basis: Basis = "calculated"
    entity: str | None = Field(default=None, description="Canonical entity id")
    project: str | None = Field(default=None, description="Set only for project-scope calculations")

    @model_serializer(mode="wrap")
    def _dump_explicit_only(self, handler: Any) -> dict[str, Any]:
        # Dump only explicit fields, so a JSON round trip keeps inheritance intact (an unset
        # step-level ``period`` must not come back as an explicit ``None``).
        return {k: v for k, v in handler(self).items() if k in self.model_fields_set}

    def explicit(self) -> dict[str, Any]:
        """Fields that were set explicitly (these override inherited values)."""
        return {f: getattr(self, f) for f in QUALIFIER_FIELDS if f in self.model_fields_set}

    def compact(self) -> dict[str, str]:
        """Non-empty fields, for display."""
        return {f: getattr(self, f) for f in QUALIFIER_FIELDS if getattr(self, f) is not None}

    def describe(self) -> str:
        return ", ".join(f"{k} {v}" for k, v in self.compact().items())


class CalcStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(description="Unique, stable identifier, e.g. 'ghg_intensity.wtt'")
    label: str = Field(description="Human-readable name of the quantity")
    value: Decimal
    unit: str
    kind: StepKind
    formula: str | None = Field(default=None, description="Symbolic formula as written in the reference")
    legal_ref: str | None = Field(default=None, description="Reference: regulation article or methodology section")
    source: str | None = Field(
        default=None, description="Where an input came from; defaults to the first evidence source"
    )
    inputs: dict[str, Decimal] = Field(default_factory=dict, description="Values of the direct dependencies")
    depends_on: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    alternatives: tuple[Alternative, ...] = ()
    qualifiers: Qualifiers | None = Field(default=None, description="Step-level override of the trace qualifiers")

    @model_validator(mode="before")
    @classmethod
    def _source_from_evidence(cls, data: Any) -> Any:
        # ``source`` stays for backward compatibility: it defaults to the first evidence source.
        if isinstance(data, dict) and not data.get("source") and data.get("evidence"):
            first = data["evidence"][0]
            data = {**data, "source": first["source"] if isinstance(first, dict) else first.source}
        return data

    def short(self) -> str:
        return f"{self.label} = {self.value.normalize():f} {self.unit}"


def derive_basis(step: CalcStep) -> Basis:
    """Basis implied by the kind of step (plan 5.1)."""
    if step.kind == "calculated":
        return "calculated"
    if step.kind in ("constant", "factor"):
        return "default_factor"
    return "reported" if (step.evidence or step.source) else "assumption"


class Trace(BaseModel):
    """Ordered collection of calculation steps (insertion order is evaluation order)."""

    id: str | None = Field(
        default=None, description="Assigned when the trace is stored, e.g. 'cat11_use_phase:3f9a1c0b7d2e'"
    )
    qualifiers: Qualifiers = Field(default_factory=Qualifiers, description="Trace-level defaults for every step")
    steps: dict[str, CalcStep] = Field(default_factory=dict)

    # -- building -----------------------------------------------------------
    def record(
        self,
        id: str,
        label: str,
        value: Decimal,
        unit: str,
        *,
        kind: StepKind = "calculated",
        formula: str | None = None,
        legal_ref: str | None = None,
        source: str | None = None,
        deps: Iterable[CalcStep] = (),
        notes: Iterable[str] = (),
        evidence: Iterable[Evidence] = (),
        alternatives: Iterable[Alternative] = (),
        qualifiers: Qualifiers | None = None,
    ) -> CalcStep:
        if id in self.steps:
            raise ValueError(f"Duplicate calculation step id: {id!r}")
        deps = tuple(deps)
        for d in deps:
            if d.id not in self.steps:
                raise ValueError(f"Step {id!r} depends on unrecorded step {d.id!r}")
        step = CalcStep(
            id=id,
            label=label,
            value=Decimal(value),
            unit=unit,
            kind=kind,
            formula=formula,
            legal_ref=legal_ref,
            source=source,
            inputs={d.id: d.value for d in deps},
            depends_on=tuple(d.id for d in deps),
            notes=tuple(notes),
            evidence=tuple(evidence),
            alternatives=tuple(alternatives),
            qualifiers=qualifiers,
        )
        self.steps[id] = step
        return step

    # -- querying -----------------------------------------------------------
    def __getitem__(self, id: str) -> CalcStep:
        return self.steps[id]

    def __contains__(self, id: object) -> bool:
        return id in self.steps

    def __iter__(self):  # type: ignore[override]
        return iter(self.steps.values())

    def __len__(self) -> int:
        return len(self.steps)

    def link_upstream(
        self,
        upstream: Trace,
        links: Mapping[str, str],
        *,
        include: Literal["all", "lineage"] = "all",
        tolerance: Decimal = Decimal(0),
    ) -> Trace:
        """Return a new trace with ``upstream`` placed in front of this one.

        ``links`` maps a step of this trace that entered as a plain value (an input or factor
        with no dependencies) to the upstream step it was taken from. Each linked step then
        depends on that upstream step, so the graph runs from the upstream data (an engineering
        report, a measurement campaign, a bunker delivery note) through to this trace's results.

        Values and units must match (within ``tolerance``); step ids must not collide.
        ``include="lineage"`` keeps only the upstream steps the links actually need.
        The merged trace keeps this trace's id and qualifiers; upstream steps keep exactly their
        own frame (their effective qualifiers are copied onto them with every field explicit).
        """
        for down_id, up_id in links.items():
            if down_id not in self.steps:
                raise KeyError(f"Linked step {down_id!r} is not in this trace")
            if up_id not in upstream.steps:
                raise KeyError(f"Upstream step {up_id!r} is not in the upstream trace")
            down, up = self.steps[down_id], upstream.steps[up_id]
            if down.depends_on:
                raise ValueError(f"Step {down_id!r} is already calculated from other steps; only plain inputs can be linked")
            if down.unit != up.unit:
                raise ValueError(f"Unit mismatch linking {down_id!r} ({down.unit}) to {up_id!r} ({up.unit})")
            if abs(down.value - up.value) > tolerance:
                raise ValueError(f"Value mismatch linking {down_id!r} ({down.value}) to {up_id!r} ({up.value})")

        if include == "all":
            keep = set(upstream.steps)
        else:
            keep = {s.id for up_id in set(links.values()) for s in upstream.lineage(up_id)}
        clash = keep & set(self.steps)
        if clash:
            raise ValueError(f"Step ids exist in both traces: {sorted(clash)[:5]}")

        merged = Trace(id=self.id, qualifiers=self.qualifiers)
        for s in upstream:
            if s.id in keep:
                # Freeze the upstream frame with every field explicit (unset ones as None), so an
                # upstream step never inherits this trace's method, scope or project.
                eq = upstream.effective_qualifiers(s)
                frozen = Qualifiers(**{f: getattr(eq, f) for f in QUALIFIER_FIELDS})
                merged.steps[s.id] = s.model_copy(update={"qualifiers": frozen})
        for s in self:
            if s.id in links:
                up = upstream.steps[links[s.id]]
                s = s.model_copy(update={
                    "depends_on": (up.id,),
                    "inputs": {up.id: up.value},
                    "formula": s.formula or f"= {up.id}",
                    "notes": (*s.notes, f"Taken from upstream step {up.id}"),
                })
            merged.steps[s.id] = s
        return merged

    def lineage(self, id: str) -> list[CalcStep]:
        """All steps that ``id`` depends on (transitively), plus ``id``, in evaluation order."""
        needed: set[str] = set()
        stack = [id]
        while stack:
            cur = stack.pop()
            if cur in needed:
                continue
            needed.add(cur)
            stack.extend(self.steps[cur].depends_on)
        return [s for s in self.steps.values() if s.id in needed]

    def effective_qualifiers(self, step: str | CalcStep) -> Qualifiers:
        """Trace qualifiers, overridden by the step's explicit ones; basis per plan 5.1.

        Basis: ``what_if`` for every step of a what-if trace; else the step's explicit basis;
        else derived from the kind (input with evidence or source -> reported, input without ->
        assumption, factor/constant -> default_factor, calculated -> calculated). An input or
        factor linked to one upstream step takes that step's basis.
        """
        s = self.steps[step] if isinstance(step, str) else step
        data = self.qualifiers.explicit()
        if s.kind != "calculated" and len(s.depends_on) == 1:
            # A plain value linked to an upstream step (link_upstream) passes its basis through.
            data["basis"] = self.effective_qualifiers(s.depends_on[0]).basis
        else:
            data["basis"] = derive_basis(s)
        if s.qualifiers is not None:
            data.update(s.qualifiers.explicit())
        if self.qualifiers.basis == "what_if":
            data["basis"] = "what_if"
        return Qualifiers(**data)

    def citations(self, id: str) -> list[Evidence]:
        """Distinct evidence (by source and locator) in a step's lineage, in evaluation order.

        Rejected alternatives are not citations; steps with only a legacy ``source`` string are skipped.
        """
        seen: set[tuple[str, str | None]] = set()
        out: list[Evidence] = []
        for s in self.lineage(id):
            for e in s.evidence:
                key = (e.source, e.locator)
                if key not in seen:
                    seen.add(key)
                    out.append(e)
        return out

    # -- persistence ----------------------------------------------------------
    def to_json(self, **kw: Any) -> str:
        """JSON with Decimals as strings, so a round trip is exact."""
        return self.model_dump_json(**kw)

    @classmethod
    def from_json(cls, data: str | bytes) -> Trace:
        return cls.model_validate_json(data)

    # -- rendering --------------------------------------------------------------
    def explain(self, id: str, max_depth: int | None = None, *, frame: bool = False) -> str:
        """Render the dependency tree of a step as indented text.

        ``frame=True`` adds each step's effective qualifiers (used in writer and chat contexts).
        """
        lines: list[str] = []

        def walk(step_id: str, depth: int) -> None:
            s = self.steps[step_id]
            pad = "  " * depth
            line = f"{pad}- {s.short()}"
            if s.legal_ref:
                line += f"  [{s.legal_ref}]"
            if s.evidence:
                line += "  " + " ".join(f"{{source: {e.label()} ({e.status})}}" for e in s.evidence)
            elif s.source:
                line += f"  {{source: {s.source}}}"
            lines.append(line)
            if frame:
                lines.append(f"{pad}    frame: {self.effective_qualifiers(s).describe()}")
            if s.formula:
                lines.append(f"{pad}    formula: {s.formula}")
            for n in s.notes:
                lines.append(f"{pad}    note: {n}")
            for a in s.alternatives:
                lines.append(
                    f"{pad}    rejected: {a.value.normalize():f} {a.unit} from {a.evidence.label()} "
                    f"({a.evidence.status}): {a.reason}"
                )
            if max_depth is None or depth < max_depth:
                for dep in s.depends_on:
                    walk(dep, depth + 1)

        walk(id, 0)
        return "\n".join(lines)
