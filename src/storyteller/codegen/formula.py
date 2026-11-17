"""Parse spec formulas, find their dependencies, translate them to Decimal code, and check their units (pint)."""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from functools import lru_cache

FUNCTIONS = {"interp", "lookup", "sum", "min", "max", "when"}


class FormulaError(ValueError):
    pass


def parse(formula: str) -> ast.Expression:
    try:
        tree = ast.parse(formula.replace("^", "**"), mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"cannot parse formula {formula!r}: {e.msg}") from None
    for node in ast.walk(tree):
        ok = isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load, ast.Call,
                               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd))
        if not ok:
            raise FormulaError(f"{type(node).__name__} is not allowed in formula {formula!r}")
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS):
            raise FormulaError(f"unknown function in formula {formula!r}")
        if isinstance(node, ast.Call) and node.func.id == "when" and (  # type: ignore[attr-defined]
                len(node.args) != 4 or not isinstance(node.args[0], ast.Name)
                or not (isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str))):
            raise FormulaError(f"when(text, 'pattern', a, b) expected in {formula!r}")
    patterns = {id(n.args[1]) for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "when"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)) and id(node) not in patterns:
            raise FormulaError(f"only numbers are allowed as constants in {formula!r}")
    return tree


def names(formula: str) -> list[str]:
    """Quantity ids a formula uses, in order of first use."""
    found = sorted((node.col_offset, node.id) for node in ast.walk(parse(formula))
                   if isinstance(node, ast.Name) and node.id not in FUNCTIONS)
    return list(dict.fromkeys(name for _, name in found))


def _num(value) -> str:
    return f'D("{Decimal(str(value))}")'


def to_python(formula: str, ref, lookup_ref=None) -> str:
    """Decimal expression for a formula. ``ref(id, mode)`` returns the code for a quantity (mode value/items);
    ``lookup_ref(table_id, key_id)`` returns the name of a variable holding the looked-up step."""
    tree = parse(formula)

    def emit(n: ast.AST) -> str:
        if isinstance(n, ast.Expression):
            return emit(n.body)
        if isinstance(n, ast.Constant):
            return _num(n.value)
        if isinstance(n, ast.Name):
            return ref(n.id, "value")
        if isinstance(n, ast.UnaryOp):
            return f"(-{emit(n.operand)})" if isinstance(n.op, ast.USub) else emit(n.operand)
        if isinstance(n, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**"}[type(n.op)]
            return f"({emit(n.left)} {op} {emit(n.right)})"
        if isinstance(n, ast.Call):
            fn = n.func.id  # type: ignore[attr-defined]
            args = n.args
            if fn == "sum":
                return f"rt.total({ref(args[0].id, 'items')})"  # type: ignore[attr-defined]
            if fn in ("min", "max"):
                return f"{fn}({', '.join(emit(a) for a in args)})"
            if fn == "when":
                cond = f"rt.matches({ref(args[0].id, 'text')}, {args[1].value!r})"  # type: ignore[attr-defined]
                return f"({emit(args[2])} if {cond} else {emit(args[3])})"
            if fn == "lookup" and lookup_ref is not None:
                return f"{lookup_ref(args[0].id, args[1].id)}.value"  # type: ignore[attr-defined]
        raise FormulaError(f"cannot translate {ast.dump(n)}")

    return emit(tree)


# -- units ------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _registry():
    import pint

    ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
    for line in ("tCO2 = tonne", "tCO2e = tonne", "units = [] = unit"):
        ureg.define(line)
    return ureg


def _clean_unit(unit: str) -> str:
    u = unit.strip()
    if u in ("-", "", "units"):
        return "dimensionless"
    u = re.sub(r"\s*(CH4|CO2e?|N2O)(?=\s*/|$)", "", u)   # g CH4/kWh -> g/kWh (substance labels)
    u = u.replace("%", "percent").replace("h/yr", "hour/year").replace("yr", "year").replace(" ", "")
    u = re.sub(r"\bh\b", "hour", u)
    return u


def quantity(unit: str):
    ureg = _registry()
    try:
        return ureg.Quantity(1, _clean_unit(unit))
    except Exception as e:  # noqa: BLE001 - pint raises many types
        raise FormulaError(f"unknown unit {unit!r}: {e}") from None


def check_dimensions(formula: str, units: dict[str, str], declared: str) -> str | None:
    """None if the formula's dimensions equal the declared unit's, else a message."""
    tree = parse(formula)

    def ev(n: ast.AST):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return quantity("-") * n.value
        if isinstance(n, ast.Name):
            return quantity(units[n.id])
        if isinstance(n, ast.UnaryOp):
            return ev(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, (ast.Add, ast.Sub)):
                if a.dimensionality != b.dimensionality:
                    raise FormulaError(f"adds {a.units} and {b.units}")
                return a
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
            if isinstance(n.op, ast.Pow):
                return a ** float(n.right.value)  # type: ignore[attr-defined]
        if isinstance(n, ast.Call):
            fn, args = n.func.id, n.args  # type: ignore[attr-defined]
            if fn in ("sum", "interp", "lookup"):
                return quantity(units[args[0].id])  # type: ignore[attr-defined]
            if fn == "when":
                a, b = ev(args[2]), ev(args[3])
                if a.dimensionality != b.dimensionality:
                    raise FormulaError(f"the branches of when() have different units ({a.units}, {b.units})")
                return a
            vals = [ev(a) for a in args]
            return vals[0]
        raise FormulaError(f"cannot evaluate {ast.dump(n)}")

    try:
        got = ev(tree)
        want = quantity(declared)
    except FormulaError as e:
        return str(e)
    if got.dimensionality != want.dimensionality:
        return f"dimensions {got.dimensionality} do not match the declared unit {declared} ({want.dimensionality})"
    return None
