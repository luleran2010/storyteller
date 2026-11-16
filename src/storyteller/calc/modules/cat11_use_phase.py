"""Scope 3 Category 11, use of sold products, per the company's methodology note (v3).

    fuel  = rated power x load x hours x lifetime x SFOC at load        (diesel-equivalent, test bed)
    CO2   = fuel x ((1 - LNG share) x EF_MGO + LNG share x EF_LNG)
    CH4   = energy x LNG share x methane slip x GWP100                   (gas operation, where a slip is stated)
    CO2e  = (CO2 + CH4) x units

SFOC at the average load is linear interpolation between the two bracketing test points; both
points are recorded as dependencies. LNG share follows the fuel type: 0 for MGO engines, the
scenario share for dual-fuel engines, 100% for gas-only engines.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from storyteller.calc.api import CalcError, CalcModuleSpec, ModuleResult, Sourced, record_input
from storyteller.tracecalc import Trace

REF = "Methodology note v3"
SEC_METHOD = f"{REF}, section Reporting boundary and calculation method"
SEC_ASSUMPTIONS = f"{REF}, section Use-phase assumptions by segment"
SEC_FACTORS = f"{REF}, section Emission factors and fuel scenarios"


class Cat11UsePhase:
    spec = CalcModuleSpec(
        id="cat11_use_phase", name="Scope 3 Category 11 - use of sold products", version="1.0",
        reference_document="sustainability/methodology_note_cat11_v3.md", reference_version="v3",
        outputs=["co2e_total"], scope="cat11",
    )

    def compute(self, inputs: dict[str, Any], params: dict[str, Any]) -> ModuleResult:
        product, segment = params["product"], params["segment"]
        units = Decimal(str(params.get("units", 1)))
        t = Trace()

        p = record_input(t, "rated_power", f"Rated power {product}", inputs["rated_power_mw"])
        load = record_input(t, "avg_load", f"Average load, {segment} segment", inputs["avg_load_pct"],
                            legal_ref=SEC_ASSUMPTIONS)
        hours = record_input(t, "hours", f"Annual running hours, {segment} segment", inputs["hours_per_year"],
                             legal_ref=SEC_ASSUMPTIONS)
        life = record_input(t, "lifetime", f"Lifetime, {segment} segment", inputs["lifetime_years"],
                            legal_ref=SEC_ASSUMPTIONS)
        sfoc = self._sfoc_at_load(t, inputs["sfoc_curve"], load.value, load)

        energy = t.record("energy", "Lifetime energy output per engine",
                          p.value * 1000 * load.value / 100 * hours.value * life.value, "kWh",
                          formula="P[MW] x 1000 x L/100 x H x T", legal_ref=SEC_METHOD, deps=[p, load, hours, life])
        fuel = t.record("fuel", "Lifetime fuel consumption per engine (diesel-equivalent)",
                        energy.value * sfoc.value / Decimal(10) ** 6, "t",
                        formula="energy x SFOC_L / 1e6", legal_ref=SEC_METHOD, deps=[energy, sfoc])

        fuel_type = inputs["fuel_type"].value if inputs.get("fuel_type") else "MGO"
        ef_mgo = record_input(t, "ef_mgo", "Emission factor MGO", inputs["ef_mgo"], kind="factor",
                              legal_ref=SEC_FACTORS)
        share = self._lng_share(t, str(fuel_type), inputs, params)
        if share.value == 0:
            co2 = t.record("co2", "Lifetime CO2 per engine", fuel.value * ef_mgo.value, "tCO2",
                           formula="fuel x EF_MGO", legal_ref=SEC_METHOD, deps=[fuel, ef_mgo])
        else:
            if not inputs.get("ef_lng"):
                raise CalcError("LNG operation needs emission_factor.lng")
            ef_lng = record_input(t, "ef_lng", "Emission factor LNG", inputs["ef_lng"], kind="factor",
                                  legal_ref=SEC_FACTORS)
            s = share.value / 100
            co2 = t.record("co2", "Lifetime CO2 per engine",
                           fuel.value * ((1 - s) * ef_mgo.value + s * ef_lng.value), "tCO2",
                           formula="fuel x ((1 - s) x EF_MGO + s x EF_LNG)", legal_ref=SEC_METHOD,
                           deps=[fuel, share, ef_mgo, ef_lng])
        total_deps = [co2]
        if share.value > 0 and inputs.get("methane_slip"):
            if not inputs.get("gwp_ch4"):
                raise CalcError("methane slip needs gwp_ch4")
            slip = record_input(t, "methane_slip", f"Methane slip {product}", inputs["methane_slip"],
                                legal_ref=SEC_FACTORS)
            gwp = record_input(t, "gwp_ch4", "GWP100 of methane", inputs["gwp_ch4"], kind="factor",
                               legal_ref=SEC_FACTORS)
            ch4 = t.record("ch4_co2e", "Lifetime methane slip per engine (CO2e)",
                           energy.value * share.value / 100 * slip.value / Decimal(10) ** 6 * gwp.value, "tCO2e",
                           formula="energy x s x slip[g/kWh] / 1e6 x GWP100", legal_ref=SEC_METHOD,
                           deps=[energy, share, slip, gwp])
            total_deps.append(ch4)
        per_engine = t.record("co2e_per_engine", f"Lifetime CO2e per {product} engine, {segment}",
                              sum((d.value for d in total_deps), Decimal(0)), "tCO2e",
                              formula=" + ".join(d.id for d in total_deps), legal_ref=SEC_METHOD, deps=total_deps)
        n = t.record("units", "Units", units, "units", kind="input",
                     notes=("request parameter",) if units == 1 else ("request parameter (units delivered)",))
        total = t.record("co2e_total", f"Lifetime CO2e, {units.normalize():f} x {product}, {segment}",
                         per_engine.value * n.value, "tCO2e", formula="co2e_per_engine x units",
                         legal_ref=SEC_METHOD, deps=[per_engine, n])
        return ModuleResult(headline={"co2e_total": total, "co2e_per_engine": per_engine}, trace=t)

    def _sfoc_at_load(self, t: Trace, curve: dict[Decimal, Sourced], load: Decimal, load_step):
        if not curve:
            raise CalcError("no SFOC test points")
        points = sorted(curve)
        lo = max((x for x in points if x <= load), default=None)
        hi = min((x for x in points if x >= load), default=None)
        if lo is None or hi is None:
            raise CalcError(f"load {load}% is outside the tested range {points[0]}-{points[-1]}%")
        a = record_input(t, f"sfoc@{lo}", f"SFOC at {lo}% load (test bed)", curve[lo])
        if lo == hi:
            return t.record("sfoc_at_load", f"SFOC at {load}% load", a.value, a.unit, formula="test point",
                            legal_ref=SEC_METHOD, deps=[a, load_step])
        b = record_input(t, f"sfoc@{hi}", f"SFOC at {hi}% load (test bed)", curve[hi])
        value = a.value + (b.value - a.value) * (load - lo) / (hi - lo)
        return t.record("sfoc_at_load", f"SFOC at {load.normalize():f}% load", value, a.unit,
                        formula=f"SFOC_{lo} + (SFOC_{hi} - SFOC_{lo}) x (L - {lo}) / ({hi} - {lo})",
                        legal_ref=SEC_METHOD, deps=[a, b, load_step],
                        notes=("linear interpolation between the bracketing test points",))

    def _lng_share(self, t: Trace, fuel_type: str, inputs: dict[str, Any], params: dict[str, Any]):
        ft = fuel_type.lower()
        if "dual" in ft:
            if not inputs.get("lng_share"):
                raise CalcError(f"dual-fuel engine needs the LNG share for scenario {params.get('scenario')}")
            return record_input(t, "lng_share", f"LNG share, {params.get('scenario', 'baseline')} scenario",
                                inputs["lng_share"], legal_ref=SEC_FACTORS)
        value = Decimal(100) if "lng" in ft and "mgo" not in ft else Decimal(0)
        return t.record("lng_share", "LNG share", value, "%", kind="constant",
                        notes=(f"fuel type {fuel_type!r}",))
