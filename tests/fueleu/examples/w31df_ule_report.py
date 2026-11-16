"""Worked example: FuelEU assessment built from the (synthetic) Wärtsilä 31DF ULE engineering report.

The report gives engine data and *relative* emission indices, but no operating profile. Values taken from
the report carry their section as ``source``; everything else is an explicit, labelled assumption (A1-A7).

Run from ``backend/``:

    uv run python examples/w31df_ule_report.py
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from storyteller.calc.modules.fueleu import ComplianceResult, ConsumerType, Settlement, Trace, assess, default_table, graph, settle
from storyteller.tracecalc.trace import CalcStep

D = Decimal
PI = D("3.141592653589793238462643383")
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "w31df_ule_report.json"

# --- Assumptions: NOT in the report ------------------------------------------------------------
ASSUMPTIONS: dict[str, tuple[Any, str]] = {
    "A1_configuration": ("12V31DF", "Engine configuration of the RoPax main engines (report §4 does not say)"),
    "A2_speed_rpm": ("750", "Generator-set speed (50 Hz)"),
    "A3_load_pct": ("50", "Average engine load; also the reference load of Annex II C_slip values"),
    "A4_hours_per_engine": ("5000", "Running hours per engine per year"),
    "A5_pilot_share_pct": ("1", "MGO pilot share of fuel energy in gas mode (BSEC taken as total incl. pilot)"),
    "A6_scope": ("intra_eu", "RoPax trading between EU ports: 100 % in scope (Art. 2(1)(b))"),
    "A7_standard_slip": ("annex_ii", "Standard 31DF methane slip = Annex II default for LNG Otto medium speed"),
}
SHIP = {"imo": "1234567", "name": "RoPax W31DF (synthetic)", "gross_tonnage": "30000"}


def load_report(path: Path = FIXTURE) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _src(report: dict, section: str) -> str:
    return f"{report['document']['id']} {section}"


# --- 1. Engineering cross-checks of the report itself ------------------------------------------
def engine_checks(report: dict) -> Trace:
    t = Trace()
    md, sec = report["engine_main_data"], report["engine_main_data"]["section"]
    src = _src(report, sec)
    bore = t.record("report.bore_mm", "Cylinder bore", D(md["bore_mm"]), "mm", kind="input", source=src)
    stroke = t.record("report.stroke_mm", "Piston stroke", D(md["stroke_mm"]), "mm", kind="input", source=src)
    vs = t.record("engine.swept_volume_m3", "Swept volume per cylinder", PI / 4 * (bore.value / 1000) ** 2 * stroke.value / 1000,
                  "m3", formula="π/4 × bore² × stroke", deps=[bore, stroke])

    for i, rpm in enumerate(md["speed_rpm"]):
        n = t.record(f"report.speed_rpm[{rpm}]", f"Engine speed {rpm}", D(rpm), "rpm", kind="input", source=src)
        p = t.record(f"report.cyl_output_kw[{rpm}]", f"Cylinder output at {rpm} rpm", D(md["cylinder_output_kw"][i]), "kW",
                     kind="input", source=src)
        bmep_r = t.record(f"report.bmep_bar[{rpm}]", f"BMEP at {rpm} rpm (report)", D(md["bmep_bar"][i]), "bar", kind="input", source=src)
        mps_r = t.record(f"report.mps[{rpm}]", f"Mean piston speed at {rpm} rpm (report)", D(md["mean_piston_speed_m_s"][i]),
                         "m/s", kind="input", source=src)
        bmep = t.record(f"engine.bmep_bar[{rpm}]", f"BMEP at {rpm} rpm (calculated)",
                        p.value * 1000 * 2 * 60 / (vs.value * n.value) / D(100_000), "bar",
                        formula="P_cyl × 2 × 60 / (V_s × n), 4-stroke", deps=[p, vs, n])
        _check(t, f"check.bmep[{rpm}]", f"BMEP at {rpm} rpm", bmep, bmep_r)
        mps = t.record(f"engine.mps[{rpm}]", f"Mean piston speed at {rpm} rpm (calculated)",
                       2 * stroke.value / 1000 * n.value / 60, "m/s", formula="2 × stroke × n / 60", deps=[stroke, n])
        _check(t, f"check.mps[{rpm}]", f"Mean piston speed at {rpm} rpm", mps, mps_r)

    ro = report["rated_output_kw"]
    for cfg, row in ro.items():
        if cfg == "section":
            continue
        for rpm in md["speed_rpm"]:
            stated = t.record(f"report.rated_kw[{cfg}@{rpm}]", f"{cfg} rated output at {rpm} rpm", D(row[rpm]), "kW", kind="input",
                              source=_src(report, ro["section"]))
            calc = t.record(f"engine.rated_kw[{cfg}@{rpm}]", f"{cfg} rated output at {rpm} rpm (calculated)",
                            row["cylinders"] * t[f"report.cyl_output_kw[{rpm}]"].value, "kW",
                            formula="cylinders × cylinder output", deps=[t[f"report.cyl_output_kw[{rpm}]"]])
            _check(t, f"check.rated_kw[{cfg}@{rpm}]", f"{cfg} rated output at {rpm} rpm", calc, stated)

    bsec = t.record("report.bsec_kj_per_kwh", "BSEC, gas mode", D(md["bsec_gas_kj_per_kwh"]), "kJ/kWh", kind="input", source=src)
    sfoc = t.record("report.sfoc_g_per_kwh", "SFOC, diesel mode", D(md["sfoc_diesel_g_per_kwh"]), "g/kWh", kind="input", source=src)
    lcv_mgo = t.record("factor.lcv_mgo", "LCV MDO/MGO", D(default_table().pathway("MDO_MGO").lcv), "MJ/g", kind="factor",
                       legal_ref="Annex II, col. 3", notes=["The report does not state the diesel LCV; Annex II value used"])
    t.record("engine.efficiency_gas_pct", "Brake thermal efficiency, gas mode", D(3600) / bsec.value * 100, "%",
             formula="3600 / BSEC × 100", deps=[bsec])
    t.record("engine.efficiency_diesel_pct", "Brake thermal efficiency, diesel mode",
             D("3.6") / (sfoc.value * lcv_mgo.value) * 100, "%", formula="3.6 / (SFOC × LCV) × 100", deps=[sfoc, lcv_mgo])

    w31 = report["w31_diesel_update"]
    w_src = _src(report, w31["section"])
    stated_cyl = t.record("report.w31_cyl_kw", "W31 cylinder output (new)", D(w31["cylinder_output_kw"]), "kW", kind="input", source=w_src)
    for label, mw, cyl in (("min", w31["output_range_mw_after"][0], 8), ("max", w31["output_range_mw_after"][1], 16)):
        r = t.record(f"report.w31_range_mw[{label}]", f"W31 output range {label} (new)", D(mw), "MW", kind="input", source=w_src)
        calc = t.record(f"engine.w31_range_mw[{label}]", f"W31 output range {label} (calculated, {cyl} cyl)",
                        cyl * stated_cyl.value / 1000, "MW", formula=f"{cyl} × cylinder output", deps=[stated_cyl])
        _check(t, f"check.w31_range[{label}]", f"W31 output range {label}", calc, r)
    return t


def _check(t: Trace, id: str, what: str, calc: CalcStep, stated: CalcStep) -> CalcStep:
    return t.record(id, f"Deviation, {what}", (calc.value - stated.value) / stated.value * 100, "%",
                    formula="(calculated - report) / report × 100", deps=[calc, stated])


# --- 2. Annual fuel per engine from BSEC and the assumed profile ---------------------------------
@dataclass
class FuelPerEngine:
    lng: CalcStep
    mgo: CalcStep


def annual_fuel(t: Trace, report: dict) -> FuelPerEngine:
    cfg = ASSUMPTIONS["A1_configuration"][0]
    rpm = ASSUMPTIONS["A2_speed_rpm"][0]
    rated = t[f"engine.rated_kw[{cfg}@{rpm}]"]
    load = t.record("assume.load_pct", "Average engine load", D(ASSUMPTIONS["A3_load_pct"][0]), "%", kind="input",
                    source="assumption A3", notes=[ASSUMPTIONS["A3_load_pct"][1]])
    hours = t.record("assume.hours", "Running hours per engine", D(ASSUMPTIONS["A4_hours_per_engine"][0]), "h", kind="input",
                     source="assumption A4")
    pilot = t.record("assume.pilot_share_pct", "Pilot fuel share of energy", D(ASSUMPTIONS["A5_pilot_share_pct"][0]), "%",
                     kind="input", source="assumption A5", notes=[ASSUMPTIONS["A5_pilot_share_pct"][1]])
    work = t.record("fuel.work_kwh", "Shaft work per engine per year", rated.value * load.value / 100 * hours.value, "kWh",
                    formula="P_rated × load × hours", deps=[rated, load, hours],
                    notes=[f"Configuration {cfg} at {rpm} rpm (assumptions A1, A2)"])
    energy = t.record("fuel.energy_mj", "Fuel energy per engine per year", work.value * t["report.bsec_kj_per_kwh"].value / 1000,
                      "MJ", formula="work × BSEC", deps=[work, t["report.bsec_kj_per_kwh"]],
                      notes=["Rated-point BSEC applied at all loads; part-load BSEC is usually higher"])
    tab = default_table()
    lcv_lng = t.record("factor.lcv_lng", "LCV LNG", D(tab.pathway("LNG").lcv), "MJ/g", kind="factor", legal_ref="Annex II, col. 3")
    lcv_mgo = t["factor.lcv_mgo"]
    lng = t.record("fuel.lng_t", "LNG per engine per year", energy.value * (1 - pilot.value / 100) / lcv_lng.value / 10**6, "t",
                   formula="E × (1 - pilot) / LCV_LNG / 10^6", deps=[energy, pilot, lcv_lng])
    mgo = t.record("fuel.mgo_t", "MGO pilot per engine per year", energy.value * pilot.value / 100 / lcv_mgo.value / 10**6, "t",
                   formula="E × pilot / LCV_MGO / 10^6", deps=[energy, pilot, lcv_mgo])
    return FuelPerEngine(lng=lng, mgo=mgo)


# --- 3. ULE methane slip from the report's index ----------------------------------------------------
def ule_slip(t: Trace, report: dict, basis: str = "ch4_at_50pct_load") -> CalcStep:
    ix = report["gas_mode_emission_index"]
    default = t.record(f"factor.c_slip_lng_otto_ms[{basis}]", "Annex II C_slip, LNG Otto medium speed",
                       D(default_table().consumer_row("LNG", ConsumerType.LNG_OTTO_MS)[0].c_slip), "%",
                       kind="factor", legal_ref="Annex II, col. 9", source="assumption A7",
                       notes=["Defined at 50 % engine load"])
    index = t.record(f"report.ch4_index[{basis}]", f"ULE CH4 index ({basis})", D(ix[basis]), "-", kind="input",
                     source=_src(report, ix["section"]), notes=[ix["basis"]])
    return t.record(f"engine.ule_c_slip_pct[{basis}]", f"ULE methane slip ({basis})", default.value * index.value / 100, "%",
                    formula="C_slip,Annex II × CH4 index / 100", deps=[default, index],
                    notes=["Stand-in for an Art. 10(5) certified value; the report is synthetic and not a certificate"])


# --- 4. Build FuelEU inputs for a scenario ------------------------------------------------------------
def build_input(year: int, n_ule: int, fuel: FuelPerEngine, slip: CalcStep, report: dict, **extra: Any) -> dict:
    engines = [f"ME{i}" for i in range(1, report["field_validation"]["main_engines"] + 1)]
    fuel_src = "derived: engine trace fuel.lng_t / fuel.mgo_t (assumptions A1-A5, report §2.1 BSEC)"
    consumption = []
    for i, me in enumerate(engines):
        is_ule = i < n_ule
        lng_row: dict[str, Any] = {"id": f"{me}-LNG", "fuel_id": "LNG", "consumer_id": me, "mass_t": str(fuel.lng.value),
                                   "scope": ASSUMPTIONS["A6_scope"][0], "source": fuel_src}
        if is_ule:
            lng_row["certified_ttw"] = {"c_slip_pct": str(slip.value),
                                        "certificate_ref": f"{report['document']['id']} §3 (SYNTHETIC) via {slip.id}"}
        consumption.append(lng_row)
        consumption.append({"id": f"{me}-MGO", "fuel_id": "MGO", "consumer_id": me, "mass_t": str(fuel.mgo.value),
                            "scope": ASSUMPTIONS["A6_scope"][0], "source": fuel_src})
    return {
        "ship": {**SHIP, "consumer_units": [
            {"id": me, "type": "LNG_OTTO_MS", "description": "W31DF ULE" if i < n_ule else "W31DF standard"}
            for i, me in enumerate(engines)]},
        "year": year,
        "fuels": [{"id": "LNG", "pathway": "LNG"}, {"id": "MGO", "pathway": "MDO_MGO"}],
        "consumption": consumption,
        **extra,
    }


def methane_slip_t(result: ComplianceResult) -> Decimal:
    """Tonnes of CH4 slipped: Σ M_i,j × C_slip / 100."""
    total = D(0)
    for i in range(len(result.input.consumption)):
        cid = result.input.consumption_id(i)
        total += result.trace[f"consumption[{cid}].mass_in_scope_g"].value * result.trace[f"consumption[{cid}].c_slip_pct"].value / 100
    return total / 10**6


def report_links(result: ComplianceResult, slip: CalcStep) -> dict[str, str]:
    """Which FuelEU inputs were taken from which engine-trace steps."""
    links: dict[str, str] = {}
    for i, row in enumerate(result.input.consumption):
        cid = result.input.consumption_id(i)
        links[f"consumption[{cid}].mass_t"] = "fuel.lng_t" if row.fuel_id == "LNG" else "fuel.mgo_t"
        if row.certified_ttw and row.certified_ttw.c_slip_pct is not None:
            links[f"consumption[{cid}].c_slip_pct"] = slip.id
    return links


def with_report(result: ComplianceResult, engine_trace: Trace, slip: CalcStep) -> ComplianceResult:
    """The same result, with the report figures and engine calculations joined in front of its trace."""
    merged = result.trace.link_upstream(engine_trace, report_links(result, slip))
    return result.model_copy(update={"trace": merged})


# --- 5. Run everything ---------------------------------------------------------------------------------
SCENARIOS = {"A: 4 × standard": 0, "B: 1 ULE + 3 standard (field test)": 1, "C: 4 × ULE": 4}


def run_all(report: dict | None = None) -> dict[str, Any]:
    report = report or load_report()
    t = engine_checks(report)
    fuel = annual_fuel(t, report)
    slip50 = ule_slip(t, report, "ch4_at_50pct_load")
    slip_w = ule_slip(t, report, "ch4_weighted_cycle")
    results = {(name, year): assess(build_input(year, n, fuel, slip50, report))
               for name, n in SCENARIOS.items() for year in (2026, 2030, 2035)}
    weighted_B = assess(build_input(2026, 1, fuel, slip_w, report))
    return {"report": report, "engine_trace": t, "fuel": fuel, "slip50": slip50, "slip_w": slip_w,
            "results": results, "weighted_B": weighted_B}


def _f(x: Decimal, places: int = 2) -> str:
    return f"{x:,.{places}f}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # formulas use Σ, ×, √
    out = run_all()
    report, t, results = out["report"], out["engine_trace"], out["results"]

    print(f"Source: {report['document']['id']} — {report['document']['title']}  (SYNTHETIC)\n")
    print("ASSUMPTIONS (not in the report)")
    for k, (v, why) in ASSUMPTIONS.items():
        print(f"  {k:<22} {v:<10} {why}")

    print("\n1. ENGINEERING CROSS-CHECKS OF THE REPORT")
    print(f"  Swept volume per cylinder: {_f(t['engine.swept_volume_m3'].value * 1000, 3)} L")
    for s in t:
        if s.id.startswith("check."):
            calc, stated = (t[d] for d in s.depends_on)
            print(f"  {s.label[11:]:<38} calc {_f(calc.value):>9}  report {_f(stated.value):>9}  dev {s.value:+.2f} %")
    print(f"  Thermal efficiency gas / diesel: {_f(t['engine.efficiency_gas_pct'].value)} % / "
          f"{_f(t['engine.efficiency_diesel_pct'].value)} %")

    print("\n2. ANNUAL FUEL PER ENGINE (derived)")
    print(f"  Shaft work {_f(t['fuel.work_kwh'].value, 0)} kWh -> fuel energy {_f(t['fuel.energy_mj'].value, 0)} MJ")
    print(f"  LNG {_f(out['fuel'].lng.value)} t + MGO pilot {_f(out['fuel'].mgo.value)} t per engine")
    print(f"  ULE C_slip: {_f(out['slip50'].value, 3)} % (50 % load index)  |  {_f(out['slip_w'].value, 3)} % (cycle-weighted index)"
          f"  vs Annex II default 3.1 %")

    print("\n3. FUELEU RESULTS (Annex I / IV)")
    hdr = f"  {'Scenario':<38}{'Year':>5}{'Target':>9}{'GHGIE':>9}{'WtT':>8}{'TtW':>8}{'CB tCO2eq':>12}{'Penalty EUR':>14}{'CH4 slip t':>11}"
    print(hdr)
    for (name, year), r in results.items():
        print(f"  {name:<38}{year:>5}{_f(r.target.value):>9}{_f(r.ghg_intensity.value):>9}{_f(r.wtt.value):>8}"
              f"{_f(r.ttw.value):>8}{_f(r.compliance_balance_t.value):>12}{_f(r.penalty_eur.value, 0):>14}{_f(methane_slip_t(r), 1):>11}")

    a, b, bw = results[("A: 4 × standard", 2026)], results[("B: 1 ULE + 3 standard (field test)", 2026)], out["weighted_B"]
    print("\n4. CROSS-CHECK AGAINST THE REPORT'S VESSEL CLAIM (§3/§4: vessel CH4 −10 % with 1 of 4 engines ULE)")
    print(f"  Using 50 %-load index (44):    vessel CH4 slip {(methane_slip_t(b) / methane_slip_t(a) - 1) * 100:+.1f} %")
    print(f"  Using cycle-weighted index (59): vessel CH4 slip {(methane_slip_t(bw) / methane_slip_t(a) - 1) * 100:+.1f} %")
    gwp_stated = D(report["gas_mode_emission_index"]["gwp_ch4_stated"])
    print(f"  GWP note: report cites CH4 GWP up to {gwp_stated}; FuelEU uses {default_table().gwp100.ch4} "
          f"({default_table().gwp100.source}). Slip CO2eq for A 2026: {_f(methane_slip_t(a) * 25, 0)} t (GWP 25) vs "
          f"{_f(methane_slip_t(a) * gwp_stated, 0)} t (GWP {gwp_stated})")

    print("\n5. FLEXIBILITY, 2030 (Art. 20)")
    sb = settle(results[("B: 1 ULE + 3 standard (field test)", 2030)], borrow="max")
    sc = settle(results[("C: 4 × ULE", 2030)])
    for label, s in (("B, borrow max", sb), ("C, bank surplus", sc)):
        print(f"  {label:<18} {json.dumps(s.summary())}")

    r = results[("B: 1 ULE + 3 standard (field test)", 2030)]
    print("\n6. WHAT CAN BE TRACED — scenario B, 2030")
    print(f"  {len(r.trace)} FuelEU steps + {len(t)} engineering steps; kinds: "
          + ", ".join(f"{k}={sum(1 for s in r.trace if s.kind == k)}" for k in ("input", "constant", "factor", "calculated")))
    print("\n  a) Penalty, two levels deep:")
    print("    " + r.explain("penalty.eur", max_depth=2).replace("\n", "\n    "))
    print("\n  b) ULE engine methane slip — where the number comes from:")
    print("    " + r.trace.explain("consumption[ME1-LNG].ttw_emissions_g", max_depth=1).replace("\n", "\n    "))
    print("    " + t.explain("engine.ule_c_slip_pct[ch4_at_50pct_load]").replace("\n", "\n    "))
    print("\n  c) Fuel quantity — from the report's BSEC through the assumptions:")
    print("    " + t.explain("fuel.lng_t", max_depth=2).replace("\n", "\n    "))

    merged = with_report(r, t, out["slip50"])
    from_report = [s for s in merged.trace.lineage("penalty.eur") if s.id.startswith("report.")]
    all_report = [s for s in merged.trace if s.id.startswith("report.")]
    print(f"\n  d) Joined with the report trace: {len(merged.trace)} steps, {len(all_report)} report figures; "
          f"{len(from_report)} of them feed the penalty:")
    for s in from_report:
        print(f"     {s.label:<44} {fmt_value(s)}  {{source: {s.source}}}")

    out_dir = Path(__file__).resolve().parent / "output"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "w31df_scenario_B_2030.json").write_text(r.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "w31df_engine_trace.json").write_text(t.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "w31df_scenario_B_2030_with_report.json").write_text(merged.model_dump_json(indent=2), encoding="utf-8")
    src = graph.from_object(merged)
    src = src.model_copy(update={"title": "RoPax W31DF Trace"})
    (out_dir / "w31df_scenario_B_2030_with_report.html").write_text(graph.to_html(src), encoding="utf-8")
    print(f"\n  Traces and graph written to {out_dir}")


def fmt_value(s: CalcStep) -> str:
    return f"{_f(s.value, 3 if abs(s.value) < 100 else 0):>10} {'' if s.unit == '-' else s.unit}"


if __name__ == "__main__":
    main()
