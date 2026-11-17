"""Helpers that generated calculation modules call at runtime (kept small so generated code stays readable)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from storyteller.calc.api import CalcError, Sourced, record_input
from storyteller.tracecalc import CalcStep, Qualifiers, Trace

D = Decimal


def sourced(key: str, value: Any, unit: str | None) -> Sourced:
    """Inputs from the runner are Sourced; plain numbers (worked examples, tests) are wrapped without evidence."""
    if isinstance(value, Sourced):
        return value
    v = value if isinstance(value, str) else Decimal(str(value))
    return Sourced(key=key, value=v, unit=unit, basis="assumption")


def value(t: Trace, id: str, label: str, raw: Any, *, kind: str, unit: str, optional: bool = False,
          default: Any = None, legal_ref: str | None = None) -> CalcStep:
    if raw is None:
        if not optional:
            raise CalcError(f"input {id} is missing")
        return t.record(id, label, Decimal(str(default if default is not None else 0)), unit, kind="constant",
                        legal_ref=legal_ref, notes=("not given; default from the specification",))
    if kind == "constant":
        return t.record(id, label, Decimal(str(raw)), unit, kind="constant", legal_ref=legal_ref)
    return record_input(t, id, label, sourced(id, raw, unit), kind=kind, legal_ref=legal_ref)  # type: ignore[arg-type]


def text(raw: Any) -> str:
    if raw is None:
        return ""
    return str(raw.value) if isinstance(raw, Sourced) else str(raw)


def table(t: Trace, id: str, label: str, raw: dict, *, kind: str, unit: str, legal_ref: str | None = None
          ) -> dict[str, CalcStep]:
    """Record every row of a table input; returns key -> step."""
    out = {}
    for key, v in (raw or {}).items():
        out[str(key)] = record_input(t, f"{id}[{key}]", f"{label} {key}", sourced(f"{id}[{key}]", v, unit),
                                     kind=kind if kind != "constant" else "factor", legal_ref=legal_ref)  # type: ignore[arg-type]
    return out


def lookup(rows: dict[str, CalcStep], key: str) -> CalcStep:
    if key in rows:
        return rows[key]
    hits = [k for k in rows if k.endswith((f"_{key}", f".{key}"))]
    if len(hits) == 1:
        return rows[hits[0]]
    raise CalcError(f"no table row for {key!r} (rows: {sorted(rows)})")


def interp(t: Trace, id: str, label: str, curve_id: str, curve: dict, x: CalcStep, *, unit: str,
           legal_ref: str | None = None, qualifiers: Qualifiers | None = None) -> CalcStep:
    """Linear interpolation between the two bracketing curve points; both points become dependencies."""
    pts = {Decimal(str(k)): v for k, v in (curve or {}).items()}
    if not pts:
        raise CalcError(f"{curve_id} has no points")
    xs = sorted(pts)
    lo = max((p for p in xs if p <= x.value), default=None)
    hi = min((p for p in xs if p >= x.value), default=None)
    if lo is None or hi is None:
        raise CalcError(f"{x.value} is outside the range {xs[0]}-{xs[-1]} of {curve_id}")

    def point(p: Decimal) -> CalcStep:
        pid = f"{curve_id}@{p.normalize():f}"
        if pid in t:
            return t[pid]
        return record_input(t, pid, f"{curve_id} at {p.normalize():f}", sourced(pid, pts[p], unit), legal_ref=legal_ref)

    a = point(lo)
    if lo == hi:
        return t.record(id, label, a.value, unit, formula=f"{curve_id} at {lo.normalize():f}", legal_ref=legal_ref,
                        deps=[a, x], qualifiers=qualifiers)
    b = point(hi)
    v = a.value + (b.value - a.value) * (x.value - lo) / (hi - lo)
    return t.record(id, label, v, unit, formula=f"linear interpolation of {curve_id} between {lo.normalize():f} "
                    f"and {hi.normalize():f} at {x.id}", legal_ref=legal_ref, deps=[a, b, x], qualifiers=qualifiers)


def total(steps: list[CalcStep]) -> Decimal:
    return sum((s.value for s in steps), Decimal(0))


def matches(text_value: str, pattern: str) -> bool:
    """Condition of when(): does the text input match the pattern (case-insensitive regex)?"""
    import re

    return bool(re.search(pattern, text_value or "", re.IGNORECASE))


def unique(steps: list[CalcStep]) -> list[CalcStep]:
    seen: set[str] = set()
    out = []
    for s in steps:
        if s.id not in seen:
            seen.add(s.id)
            out.append(s)
    return out
