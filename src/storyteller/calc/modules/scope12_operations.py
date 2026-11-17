"""Scope 1 and location-based Scope 2 of own operations, per the company's methodology note.

    Scope 1 = natural gas MWh x EF_gas + test-bed MGO t x EF_MGO
    Scope 2 = purchased electricity MWh x (1 - renewable share) x grid factor of the site's country
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from storyteller.calc.api import CalcError, CalcModuleSpec, ModuleResult, record_input
from storyteller.tracecalc import Qualifiers, Trace

REF = "Methodology note Scope 1 and 2"
SEC = f"{REF}, section Calculation method"
SEC_EF = f"{REF}, section Emission factors"
SCOPE1, SCOPE2 = Qualifiers(scope="scope1"), Qualifiers(scope="scope2")   # step-level scopes (check C5)


class Scope12Operations:
    spec = CalcModuleSpec(
        id="scope12_operations", name="Scope 1 and location-based Scope 2 of own operations", version="1.2",
        reference_document="sustainability/methodology_note_scope12_operations.md", reference_version="v1",
        outputs=["scope1_total", "scope2_total"], scope="scope12",
    )

    def compute(self, inputs: dict[str, Any], params: dict[str, Any]) -> ModuleResult:
        t = Trace()
        ef_gas = record_input(t, "ef_natural_gas", "Emission factor natural gas", inputs["ef_natural_gas"],
                              kind="factor", legal_ref=SEC_EF)
        ef_mgo = record_input(t, "ef_mgo", "Emission factor test-bed fuel (MGO)", inputs["ef_mgo"], kind="factor",
                              legal_ref=SEC_EF)
        grid = inputs["grid_factor"]  # country -> Sourced
        grid_steps: dict[str, Any] = {}
        s1_parts, s2_parts = [], []
        for site, si in inputs["sites"].items():
            gas = record_input(t, f"{site}.natural_gas", f"{site} natural gas", si["natural_gas_mwh"])
            mgo = record_input(t, f"{site}.testbed_mgo", f"{site} test-bed fuel MGO", si["testbed_mgo_t"])
            el = record_input(t, f"{site}.electricity", f"{site} purchased electricity", si["electricity_mwh"])
            ren = record_input(t, f"{site}.renewable", f"{site} renewable share", si["renewable_pct"])
            country = str(si["country"].value)
            key = f"grid_{country}"
            if key not in grid:
                raise CalcError(f"no grid factor for {country} (site {site})")
            if country not in grid_steps:
                grid_steps[country] = record_input(t, f"grid.{country}", f"Grid factor {country}", grid[key],
                                                   kind="factor", legal_ref=SEC_EF)
            gf = grid_steps[country]
            s1 = t.record(f"{site}.scope1", f"{site} Scope 1", gas.value * ef_gas.value + mgo.value * ef_mgo.value,
                          "tCO2e", formula="gas x EF_gas + MGO x EF_MGO", legal_ref=SEC, deps=[gas, ef_gas, mgo, ef_mgo],
                          qualifiers=SCOPE1)
            s2 = t.record(f"{site}.scope2", f"{site} Scope 2 (location-based)",
                          el.value * (1 - ren.value / 100) * gf.value, "tCO2e",
                          formula="electricity x (1 - renewable/100) x grid factor", legal_ref=SEC,
                          deps=[el, ren, gf], notes=(f"country {country}",), qualifiers=SCOPE2)
            s1_parts.append(s1)
            s2_parts.append(s2)
        where = f"{len(inputs['sites'])} sites ({', '.join(inputs['sites'])})"   # truthful about what was summed
        if not s1_parts:
            raise CalcError("no sites")
        s1t = t.record("scope1_total", f"Scope 1 emissions, {where}", sum((s.value for s in s1_parts), Decimal(0)),
                       "tCO2e", formula="sum of site Scope 1", legal_ref=SEC, deps=s1_parts, qualifiers=SCOPE1)
        s2t = t.record("scope2_total", f"Scope 2 emissions (location-based), {where}",
                       sum((s.value for s in s2_parts), Decimal(0)), "tCO2e", formula="sum of site Scope 2",
                       legal_ref=SEC, deps=s2_parts, qualifiers=SCOPE2)
        return ModuleResult(headline={"scope1_total": s1t, "scope2_total": s2t}, trace=t)
