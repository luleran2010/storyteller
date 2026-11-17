"""Code generation (plan 6.1 B): a reviewed spec becomes a calculation module.

Deterministic scaffolding writes one ``trace.record`` per quantity in dependency order, the trace qualifiers
and the module spec. Formula bodies are translated deterministically from the spec's formula language; only a
formula the translator cannot handle goes to the model (prompts/codegen_formula.md), one quantity at a time,
and its answer is validated like any other code.
"""

from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass, field

from storyteller.codegen.formula import FormulaError, names, parse, to_python
from storyteller.codegen.spec import CalcSpec, Quantity


class SpecIssue(ValueError):
    """The spec is inconsistent (unknown ids, cycles); reported back to the reviewer."""


@dataclass
class Generated:
    code: str
    llm_bodies: dict[str, str] = field(default_factory=dict)   # quantity id -> body the model wrote


def class_name(module: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[^A-Za-z0-9]", module) if p)


def order(spec: CalcSpec) -> list[Quantity]:
    """Inputs, constants and factors first (spec order), then calculated quantities in dependency order."""
    known = {q.id for q in spec.quantities}
    deps: dict[str, list[str]] = {}
    for q in spec.quantities:
        if q.kind == "calculated":
            if not q.formula:
                raise SpecIssue(f"{q.id} is calculated but has no formula")
            used = names(q.formula)
            missing = [u for u in used if u not in known]
            if missing:
                raise SpecIssue(f"{q.id} uses unknown quantities {missing}")
            deps[q.id] = used
    out = [q for q in spec.quantities if q.kind != "calculated"]
    done = {q.id for q in out}
    pending = [q for q in spec.quantities if q.kind == "calculated"]
    while pending:
        ready = [q for q in pending if all(d in done for d in deps[q.id])]
        if not ready:
            raise SpecIssue(f"circular formulas among {[q.id for q in pending]}")
        for q in ready:
            out.append(q)
            done.add(q.id)
            pending.remove(q)
    return out


def generate(spec: CalcSpec, llm_body=None) -> Generated:
    """``llm_body(spec, quantity, deps) -> python expression`` is called only for untranslatable formulas."""
    qs = {q.id: q for q in spec.quantities}
    gen = Generated(code="")
    lines: list[str] = []
    in_loop: str | None = None   # item dimension of the open loop
    lk = 0

    def ind(n: int = 0) -> str:
        return "    " * (2 + n + (1 if in_loop else 0))

    def ref(id: str, mode: str) -> str:
        q = qs[id]
        if mode == "items":
            return f'[items[k]["{id}"] for k in items]'
        if q.structure == "table":
            return f'tables["{id}"]'
        holder = 'it' if q.per else 's'
        if q.structure == "text":
            return f'{holder}["{id}"]'
        return f'{holder}["{id}"].value' if mode == "value" else f'{holder}["{id}"]'

    def legal(q: Quantity) -> str:
        return repr(q.reference) if q.reference else "None"

    def qual(q: Quantity) -> str:
        return f'Qualifiers(scope="{q.scope}")' if q.scope else "None"

    for q in order(spec):
        if (q.per or None) != in_loop:
            if q.per:
                param = spec.items.get(q.per)
                if not param:
                    raise SpecIssue(f"{q.id} is per {q.per!r} but the spec names no items parameter for it")
                in_loop = None
                lines.append(f'{ind()}for item, item_inputs in (inputs.get("{param}") or {{}}).items():')
                in_loop = q.per
                lines.append(f'{ind()}it = items.setdefault(item, {{}})')
            else:
                in_loop = None
        sid = f'f"{{item}}.{q.id}"' if q.per else repr(q.id)
        label = f'f"{{item}} {q.label}"' if q.per else repr(q.label)
        src = (f'item_inputs.get("{q.id}")' if q.per else
               f'inputs.get("{q.id}", params.get("{q.id}"))' if not q.binding else f'inputs.get("{q.id}")')
        target = f'it["{q.id}"]' if q.per else (f'tables["{q.id}"]' if q.structure == "table" else
                                                f'curves["{q.id}"]' if q.structure == "curve" else f's["{q.id}"]')
        if q.kind != "calculated":
            if q.structure == "text":
                lines.append(f"{ind()}{target} = rt.text({src})")
            elif q.structure == "curve":
                lines.append(f"{ind()}{target} = {src} or {{}}")
            elif q.structure == "table":
                lines.append(f"{ind()}{target} = rt.table(t, {sid}, {label}, {src}, kind={q.kind!r}, unit={q.unit!r}, "
                             f"legal_ref={legal(q)})")
            else:
                raw = repr(str(q.value)) if q.kind == "constant" and q.value is not None else src
                lines.append(f"{ind()}{target} = rt.value(t, {sid}, {label}, {raw}, kind={q.kind!r}, unit={q.unit!r}, "
                             f"optional={q.optional}, default={str(q.default) if q.default is not None else None!r}, "
                             f"legal_ref={legal(q)})")
            continue
        # calculated
        tree = parse(q.formula or "")
        body = tree.body
        if isinstance(body, ast.Call) and getattr(body.func, "id", "") == "interp":
            curve, x = body.args[0].id, body.args[1].id  # type: ignore[attr-defined]
            lines.append(f'{ind()}{target} = rt.interp(t, {sid}, {label}, "{curve}", curves["{curve}"], '
                         f'{ref(x, "step")}, unit={q.unit!r}, legal_ref={legal(q)}, qualifiers={qual(q)})')
            continue
        lookups: dict[tuple[str, str], str] = {}

        def lookup_ref(table_id: str, key_id: str, lookups: dict = lookups) -> str:
            nonlocal lk
            if (table_id, key_id) not in lookups:
                lk += 1
                lookups[(table_id, key_id)] = f"_lk{lk}"
            return lookups[(table_id, key_id)]

        try:
            expr = to_python(q.formula or "", ref, lookup_ref)
        except FormulaError:
            if llm_body is None:
                raise
            expr = llm_body(spec, q, names(q.formula or ""))
            gen.llm_bodies[q.id] = expr
        for (table_id, key_id), var in lookups.items():
            lines.append(f'{ind()}{var} = rt.lookup(tables["{table_id}"], {ref(key_id, "text")})')
        deps = _deps_code(tree, qs, ref, lookup_ref)
        lines.append(f"{ind()}{target} = t.record({sid}, {label}, {expr}, {q.unit!r}, formula={q.formula!r}, "
                     f"legal_ref={legal(q)}, deps=rt.unique({deps}), qualifiers={qual(q)})")

    outputs = ", ".join(f'"{o}": s["{o}"]' for o in spec.outputs)
    used = [("curves", "dict[str, Any]", any(q.structure == "curve" for q in spec.quantities)),
            ("tables", "dict[str, Any]", any(q.structure == "table" for q in spec.quantities)),
            ("items", "dict[str, dict[str, Any]]", any(q.per for q in spec.quantities))]
    containers = "".join(f"        {n}: {t} = {{}}\n" for n, t, u in used if u)
    header = f'''"""{spec.name}

Generated by storyteller.codegen from the reviewed specification {spec.module}.spec.yaml
(reference: {spec.reference.document}, {spec.reference.version}). Do not edit by hand: change the spec and
regenerate. Validation report: {spec.module}.VALIDATION.md.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from storyteller.calc.api import CalcModuleSpec, ModuleResult
from storyteller.calc import gen_runtime as rt
from storyteller.tracecalc import {'Qualifiers, Trace' if any(q.scope for q in spec.quantities) else 'Trace'}

D = Decimal


class {class_name(spec.module)}:
    spec = CalcModuleSpec(
        id={spec.module!r}, name={spec.name!r}, version={spec.version!r},
        reference_document={spec.reference.document!r}, reference_version={spec.reference.version!r},
        outputs={spec.outputs!r}, scope={spec.scope!r},
    )

    def compute(self, inputs: dict[str, Any], params: dict[str, Any]) -> ModuleResult:
        t = Trace()
        s: dict[str, Any] = {{}}
{containers}'''
    footer = f"        return ModuleResult(headline={{{outputs}}}, trace=t)\n"
    gen.code = header + "\n".join(lines) + "\n" + footer
    return gen


def _deps_code(node: ast.AST, qs: dict, ref, lookup_ref) -> str:
    """Code for the list of steps a formula depends on; a when() contributes only its taken branch."""
    if isinstance(node, ast.Expression):
        return _deps_code(node.body, qs, ref, lookup_ref)
    if isinstance(node, ast.Constant):
        return "[]"
    if isinstance(node, ast.Name):
        return "[]" if qs[node.id].structure in ("text", "table", "curve") else f"[{ref(node.id, 'step')}]"
    if isinstance(node, ast.UnaryOp):
        return _deps_code(node.operand, qs, ref, lookup_ref)
    if isinstance(node, ast.BinOp):
        return _join(_deps_code(node.left, qs, ref, lookup_ref), _deps_code(node.right, qs, ref, lookup_ref))
    if isinstance(node, ast.Call):
        fn, args = node.func.id, node.args  # type: ignore[attr-defined]
        if fn == "sum":
            return ref(args[0].id, "items")  # type: ignore[attr-defined]
        if fn == "lookup":
            return f"[{lookup_ref(args[0].id, args[1].id)}]"  # type: ignore[attr-defined]
        if fn == "when":
            cond = f"rt.matches({ref(args[0].id, 'text')}, {args[1].value!r})"  # type: ignore[attr-defined]
            return (f"({_deps_code(args[2], qs, ref, lookup_ref)} if {cond} else "
                    f"{_deps_code(args[3], qs, ref, lookup_ref)})")
        out = "[]"
        for a in args:
            out = _join(out, _deps_code(a, qs, ref, lookup_ref))
        return out
    raise SpecIssue(f"cannot derive dependencies from {ast.dump(node)}")


def _join(a: str, b: str) -> str:
    """Concatenate two list expressions, merging single-item lists and dropping empty ones."""
    if a == "[]":
        return b
    if b == "[]":
        return a
    if a.startswith("[") and a.endswith("]") and b.startswith("[") and b.endswith("]") and "for" not in a + b:
        return f"[{a[1:-1]}, {b[1:-1]}]"
    return f"{a} + {b}"


def test_file(spec: CalcSpec, module_path: str) -> str:
    """A pytest file that re-runs the worked examples against the generated module."""
    cls = class_name(spec.module)
    return textwrap.dedent(f'''\
        """Worked examples of {spec.module} (generated with the module)."""
        from decimal import Decimal
        from importlib import resources
        from pathlib import Path

        import pytest

        from {module_path} import {cls}
        from storyteller.codegen.spec import load_spec

        SPEC = load_spec(Path(str(resources.files("{module_path.rsplit('.', 1)[0]}") / "{spec.module}.spec.yaml")))


        @pytest.mark.parametrize("ex", SPEC.worked_examples, ids=lambda e: e.name)
        def test_worked_example(ex) -> None:
            r = {cls}().compute(ex.inputs, ex.inputs.get("_params", {{}}))
            for out, want in ex.expected.items():
                got = r.trace[out].value
                assert abs(got - want) <= abs(want) * ex.tolerance_pct / 100 + Decimal("1e-9"), (out, got, want)
        ''')
