"""Registry of calculation modules (the codegen agent registers generated modules here, section 6)."""

from __future__ import annotations

from storyteller.calc.api import CalcError, CalcModule
from storyteller.calc.modules.cat11_use_phase import Cat11UsePhase
from storyteller.calc.modules.scope12_operations import Scope12Operations

MODULES: dict[str, type] = {m.spec.id: m for m in (Cat11UsePhase, Scope12Operations)}


def get_module(module_id: str) -> CalcModule:
    try:
        return MODULES[module_id]()
    except KeyError:
        raise CalcError(f"unknown calculation module {module_id!r}; known: {sorted(MODULES)}") from None
