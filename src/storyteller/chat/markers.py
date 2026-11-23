"""Citation markers (plan 5.8) and their resolution to values with qualifiers.

Marker grammar, written right after the number it backs:

    {{trace_id::step_id}}           the value of one step of a stored trace (trace ids look like module:hash)
    {{trace_a>trace_b::step_id}}    the change b - a of the same step between two traces
    {{trace_a>trace_b::step_id%}}   the relative change (b - a) / |a| x 100
    {{fact:key}}                    a resolved fact
    {{fact:key~2}}                  the 2nd rejected alternative of a fact (superseded, expired, overruled values)

Document quotes are cited as ``[path#locator]`` (handled by the writer's citation parsing).
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel

_ID = r"[A-Za-z0-9_.\-]+(?::[A-Za-z0-9_.\-]+)?"
MARKER = re.compile(
    r"\{\{\s*(?:fact:(?P<fact>[^{}~\s]+?)(?:~(?P<alt>\d+))?"
    rf"|(?P<a>{_ID})(?:\s*>\s*(?P<b>{_ID}))?\s*::\s*(?P<step>[^{{}}]+?))\s*\}}\}}"
)
Mode = Literal["value", "delta", "pct"]


class Resolved(BaseModel):
    """What a marker stands for: value, unit and the frame of the value."""

    marker: str
    kind: Literal["trace", "fact", "alternative"]
    value: Decimal
    unit: str
    label: str
    mode: Mode = "value"
    qualifiers: dict[str, str] = {}       # effective qualifiers (period, method, scope, basis, entity, project)
    status: str = "current"               # evidence status: current | superseded | expired | unknown
    sources: list[str] = []               # corpus paths behind the value
    step_kind: str | None = None          # input | factor | constant | calculated (trace steps)
    is_change: bool = False               # a change, ratio or share (delta/pct markers, change/share steps)
    notes: list[str] = []                 # the step's notes (assumptions, gaps), shown to writers with the value


class MarkerError(KeyError):
    pass


class Resolver(Protocol):
    def resolve(self, marker: str) -> Resolved: ...


def parse(marker: str) -> re.Match:
    m = MARKER.fullmatch(marker.strip())
    if not m:
        raise MarkerError(f"not a marker: {marker}")
    return m


_CHANGE_WORDS = re.compile(r"change|delta|difference|share|reduction|saving|increase|decrease", re.IGNORECASE)


class WorkspaceResolver:
    """Resolves markers against a workspace's stored traces and fact store."""

    def __init__(self, traces, facts, label=None, documents=None, claims=None):
        self.traces, self.facts = traces, facts
        self.label = label or (lambda key: key)      # fact key -> readable label
        self.documents = documents                   # path -> text of a current document (None if outdated/unknown)
        self.claims = claims                         # () -> approved claim texts (their numbers need no reference)
        self._cache: dict[str, object] = {}

    def _trace(self, trace_id: str):
        if trace_id not in self._cache:
            if self.traces.get_row(trace_id) is None:
                raise MarkerError(f"unknown trace {trace_id}")
            self._cache[trace_id] = self.traces.load(trace_id)
        return self._cache[trace_id]

    def document_text(self, path: str) -> str | None:
        return self.documents(path) if self.documents else None

    def claim_texts(self) -> list[str]:
        return self.claims() if self.claims else []

    def resolve(self, marker: str) -> Resolved:
        m = parse(marker)
        if m["fact"]:
            return self._fact(marker, m["fact"], int(m["alt"]) if m["alt"] else None)
        return self._step(marker, m["a"], m["b"], m["step"].strip())

    def _fact(self, marker: str, spec: str, alt: int | None) -> Resolved:
        key = spec
        r = self.facts.get(key)
        if r is None:
            raise MarkerError(f"unknown fact {key}")
        if alt is not None:
            if not 1 <= alt <= len(r.alternatives):
                raise MarkerError(f"{key} has no alternative {alt}")
            a = r.alternatives[alt - 1]
            return Resolved(marker=marker, kind="alternative", value=a.value, unit=a.unit,
                            label=f"{self.label(key)} (rejected: {a.reason})",
                            qualifiers={**r.qualifiers.compact(), "basis": "reported"}, status=a.evidence.status,
                            sources=[a.evidence.source])
        if r.is_text:
            raise MarkerError(f"{key} is a text value")
        return Resolved(marker=marker, kind="fact", value=r.value, unit=r.unit or "-", label=self.label(key),
                        qualifiers=r.qualifiers.compact(), status=r.evidence[0].status,
                        sources=[e.source for e in r.evidence])

    def _step(self, marker: str, a: str, b: str | None, step: str) -> Resolved:
        pct = step.endswith("%")
        step = step.rstrip("%").strip()
        ta = self._trace(a)
        if step not in ta:
            raise MarkerError(f"unknown step {step} in {a}")
        sa = ta[step]
        qa = ta.effective_qualifiers(sa).compact()
        sources = sorted({e.source for e in ta.citations(step)})
        status = "current"
        for s in ta.lineage(step):
            for e in s.evidence:
                if e.status in ("superseded", "expired"):
                    status = e.status
        if b is None:
            return Resolved(marker=marker, kind="trace", value=sa.value, unit=sa.unit, label=sa.label,
                            qualifiers=qa, status=status, sources=sources, step_kind=sa.kind, notes=list(sa.notes[:4]),
                            is_change=sa.kind == "calculated" and bool(_CHANGE_WORDS.search(f"{sa.id} {sa.label}")))
        tb = self._trace(b)
        if step not in tb:
            raise MarkerError(f"unknown step {step} in {b}")
        sb = tb[step]
        delta = sb.value - sa.value
        qb = tb.effective_qualifiers(sb).compact()
        # a change carries both frames; differing fields are joined so checks can see the difference
        q = {k: (qa.get(k) if qa.get(k) == qb.get(k) else f"{qa.get(k)} -> {qb.get(k)}")
             for k in set(qa) | set(qb)}
        q["basis"] = "calculated" if qa.get("basis") != "what_if" and qb.get("basis") != "what_if" else "what_if"
        sources = sorted(set(sources) | {e.source for e in tb.citations(step)})
        if pct:
            if sa.value == 0:
                raise MarkerError(f"relative change of {step} is undefined: the value in {a} is 0")
            return Resolved(marker=marker, kind="trace", value=delta / abs(sa.value) * 100, unit="%",
                            label=f"Change in {sa.label}", mode="pct", qualifiers=q, sources=sources,
                            step_kind="calculated", is_change=True)
        return Resolved(marker=marker, kind="trace", value=delta, unit=sa.unit, label=f"Change in {sa.label}",
                        mode="delta", qualifiers=q, sources=sources, step_kind="calculated", is_change=True)


class DictResolver:
    """Markers from a fixed table (tests and fixtures)."""

    def __init__(self, table: dict[str, Resolved]):
        self.table = table

    def resolve(self, marker: str) -> Resolved:
        key = re.sub(r"\s+", "", marker)
        if key not in self.table:
            raise MarkerError(f"unknown marker {marker}")
        return self.table[key]
