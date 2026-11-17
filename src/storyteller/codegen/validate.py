"""Validation loop (plan 6.1 C): every check is automatic; failures go back to code generation.

    1 compile + import, ruff
    2 every spec quantity recorded exactly once; every dependency declared in the formula
    3 unit consistency (pint dimensions of each formula)
    4 worked examples reproduced within tolerance
    5 property tests (non-negative outputs, declared linear scalings)
    6 cross-check against a reference implementation, where one exists
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from storyteller.codegen.formula import FormulaError, check_dimensions, names
from storyteller.codegen.generate import class_name
from storyteller.codegen.spec import CalcSpec


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class ValidationReport:
    module: str
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def failures(self) -> list[str]:
        return [f"{c.name}: {c.detail}" for c in self.checks if not c.ok]

    def markdown(self) -> str:
        lines = [f"# Validation report: {self.module}", "", f"Result: {'PASSED' if self.ok else 'FAILED'}", "",
                 "| Check | Result | Detail |", "|---|---|---|"]
        lines += [f"| {c.name} | {'ok' if c.ok else 'FAILED'} | {c.detail.replace('|', '/')} |" for c in self.checks]
        return "\n".join(lines) + "\n"


def load_module(path: Path, spec: CalcSpec):
    name = f"_generated_{spec.module}_{uuid.uuid4().hex[:6]}"
    s = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(s)  # type: ignore[arg-type]
    sys.modules[name] = mod
    s.loader.exec_module(mod)  # type: ignore[union-attr]
    return getattr(mod, class_name(spec.module))


def _within(got: Decimal, want: Decimal, tol_pct: Decimal) -> bool:
    return abs(got - want) <= abs(want) * tol_pct / 100 + Decimal("1e-9")


def validate(spec: CalcSpec, path: Path, reference: Callable[[dict, dict], dict[str, Decimal]] | None = None,
             cross_inputs: list[tuple[dict, dict]] | None = None) -> ValidationReport:
    rep = ValidationReport(spec.module)
    # 1 compile, import, lint
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
        cls = load_module(path, spec)
        rep.checks.append(Check("import", True))
    except Exception as e:  # noqa: BLE001 - any failure is a validation result
        rep.checks.append(Check("import", False, f"{type(e).__name__}: {e}"))
        return rep
    lint = subprocess.run([sys.executable, "-m", "ruff", "check", "--select", "E9,F", "--quiet", str(path)],
                          capture_output=True, text=True, check=False)
    rep.checks.append(Check("ruff (errors, pyflakes)", lint.returncode == 0, lint.stdout.strip()[:300]))

    # 3 units (static, no run needed)
    units = {q.id: q.unit for q in spec.quantities}
    unit_problems = []
    for q in spec.quantities:
        if q.kind == "calculated" and q.formula:
            try:
                msg = check_dimensions(q.formula, units, q.unit)
            except FormulaError as e:
                msg = str(e)
            if msg:
                unit_problems.append(f"{q.id}: {msg}")
    rep.checks.append(Check("units (pint dimensions)", not unit_problems, "; ".join(unit_problems)))

    if not spec.worked_examples:
        rep.checks.append(Check("worked examples", False, "the spec has no worked example"))
        return rep
    # 2 structure, on the first worked example
    ex0 = spec.worked_examples[0]
    try:
        r0 = cls().compute(ex0.inputs, ex0.inputs.get("_params", {}))
    except Exception as e:  # noqa: BLE001
        rep.checks.append(Check("run", False, f"{type(e).__name__}: {e}"))
        return rep
    problems = []
    ids = list(r0.trace.steps)
    for q in spec.quantities:
        if q.structure in ("text", "curve", "table"):
            continue
        hits = [i for i in ids if i == q.id or i.endswith(f".{q.id}")]
        per_items = len(ex0.inputs.get(spec.items.get(q.per, ""), {}) or {}) if q.per else 1
        if len(hits) != per_items:
            problems.append(f"{q.id} recorded {len(hits)}x (expected {per_items})")
        if q.kind == "calculated" and q.formula:
            allowed = set(names(q.formula))
            for h in hits:
                for d in r0.trace[h].depends_on:
                    base = d.split(".")[-1].split("[")[0].split("@")[0]
                    if base not in allowed and d.split("@")[0] not in allowed:
                        problems.append(f"{h} depends on {d}, which its formula does not use")
    rep.checks.append(Check("structure (one record per quantity, declared dependencies)", not problems,
                            "; ".join(problems[:6])))
    # 4 worked examples
    fails = []
    for ex in spec.worked_examples:
        try:
            r = cls().compute(ex.inputs, ex.inputs.get("_params", {}))
            for out, want in ex.expected.items():
                got = r.trace[out].value
                if not _within(got, want, ex.tolerance_pct):
                    fails.append(f"{ex.name}: {out} = {got:.6g}, expected {want} (+/-{ex.tolerance_pct}%)")
        except Exception as e:  # noqa: BLE001
            fails.append(f"{ex.name}: {type(e).__name__}: {e}")
    rep.checks.append(Check(f"worked examples ({len(spec.worked_examples)})", not fails, "; ".join(fails)))
    # 5 properties
    fails = []
    for p in spec.properties:
        for ex in spec.worked_examples:
            base = cls().compute(ex.inputs, {}).trace[p.output].value
            if p.kind == "non_negative" and base < 0:
                fails.append(f"{p.output} negative in {ex.name}")
            if p.kind == "linear_in" and p.input in ex.inputs:
                doubled = dict(ex.inputs)
                doubled[p.input] = Decimal(str(ex.inputs[p.input])) * 2
                got = cls().compute(doubled, {}).trace[p.output].value
                if not _within(got, base * 2, Decimal("0.0000001")):
                    fails.append(f"{p.output} not linear in {p.input} ({ex.name})")
    rep.checks.append(Check(f"properties ({len(spec.properties)})", not fails, "; ".join(fails)))
    # 6 cross-check
    if reference is not None and cross_inputs:
        fails = []
        for inputs, params in cross_inputs:
            gen = cls().compute(inputs, params)
            ref = reference(inputs, params)
            for out, want in ref.items():
                got = gen.trace[out].value
                if not _within(got, want, Decimal("0.000001")):
                    fails.append(f"{params}: {out} generated {got:.8g} vs reference {want:.8g}")
        rep.checks.append(Check(f"cross-check with reference implementation ({len(cross_inputs)} cases)", not fails,
                                "; ".join(fails[:5])))
    return rep


def example_inputs(spec: CalcSpec) -> dict[str, Any]:
    return dict(spec.worked_examples[0].inputs) if spec.worked_examples else {}
