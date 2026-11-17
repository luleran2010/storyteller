"""Registry of calculation modules: the hand-written ones and those the codegen agent registered (section 6)."""

from __future__ import annotations

import importlib
import pkgutil

from storyteller.calc.api import CalcError, CalcModule
from storyteller.calc.modules.cat11_use_phase import Cat11UsePhase
from storyteller.calc.modules.fueleu_vessel import FuelEUVessel
from storyteller.calc.modules.scope12_operations import Scope12Operations

MODULES: dict[str, type] = {m.spec.id: m for m in (Cat11UsePhase, Scope12Operations, FuelEUVessel)}


def _generated() -> dict[str, type]:
    """Classes with a ``spec`` in storyteller.calc.modules.generated (written by codegen.build.register)."""
    out: dict[str, type] = {}
    try:
        pkg = importlib.import_module("storyteller.calc.modules.generated")
    except ModuleNotFoundError:
        return out
    for info in pkgutil.iter_modules(pkg.__path__):
        mod = importlib.import_module(f"{pkg.__name__}.{info.name}")
        for obj in vars(mod).values():
            spec = getattr(obj, "spec", None)
            if isinstance(obj, type) and getattr(spec, "id", None) == info.name:
                out[spec.id] = obj
    return out


def all_modules() -> dict[str, type]:
    return {**MODULES, **_generated()}


def get_module(module_id: str) -> CalcModule:
    modules = all_modules()
    try:
        return modules[module_id]()
    except KeyError:
        raise CalcError(f"unknown calculation module {module_id!r}; known: {sorted(modules)}") from None
