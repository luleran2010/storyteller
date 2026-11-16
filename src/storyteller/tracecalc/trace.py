"""Calculation trace: every number the library produces is a ``CalcStep``.

A step records its value, unit, symbolic formula, legal reference and the ids
of the steps it was computed from. ``Trace`` holds all steps of one assessment
as a directed acyclic graph, so a report or story generator can walk from any
headline figure back to the raw inputs and the article that justifies each hop.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

StepKind = Literal["input", "constant", "factor", "calculated"]


class CalcStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(description="Unique, stable identifier, e.g. 'ghg_intensity.wtt'")
    label: str = Field(description="Human-readable name of the quantity")
    value: Decimal
    unit: str
    kind: StepKind
    formula: str | None = Field(default=None, description="Symbolic formula as written in the regulation")
    legal_ref: str | None = None
    source: str | None = Field(
        default=None, description="Where an input came from: document, section, certificate, bunker delivery note"
    )
    inputs: dict[str, Decimal] = Field(default_factory=dict, description="Values of the direct dependencies")
    depends_on: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def short(self) -> str:
        return f"{self.label} = {self.value.normalize():f} {self.unit}"


class Trace(BaseModel):
    """Ordered collection of calculation steps (insertion order is evaluation order)."""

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

        merged = Trace()
        for s in upstream:
            if s.id in keep:
                merged.steps[s.id] = s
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

    def explain(self, id: str, max_depth: int | None = None) -> str:
        """Render the dependency tree of a step as indented text."""
        lines: list[str] = []

        def walk(step_id: str, depth: int) -> None:
            s = self.steps[step_id]
            pad = "  " * depth
            line = f"{pad}- {s.short()}"
            if s.legal_ref:
                line += f"  [{s.legal_ref}]"
            if s.source:
                line += f"  {{source: {s.source}}}"
            lines.append(line)
            if s.formula:
                lines.append(f"{pad}    formula: {s.formula}")
            for n in s.notes:
                lines.append(f"{pad}    note: {n}")
            if max_depth is None or depth < max_depth:
                for dep in s.depends_on:
                    walk(dep, depth + 1)

        walk(id, 0)
        return "\n".join(lines)
