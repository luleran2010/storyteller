"""FuelEU Maritime balance of a customer vessel (plan 5.5, phase 7): an adapter onto the ported FuelEU library.

Inputs come from facts: fuel per MRV scope from the shipowner's voyage report (summed at ingest), telemetry
totals and months for reconciliation, and, for the engine link, the engine's FAT methane slip and SFOC curve.

Assumptions recorded explicitly in the trace (plan 5.5):
- Article 2 share per voyage: 100% intra-EU, 50% to or from a non-EU port, 0% between non-EU ports (the library's
  EnergyScope implements the shares; the MRV scope label is mapped here).
- Consumer types: MGO in the engines as ICE, LNG as LNG Otto medium speed (dual-fuel, Annex II column 5).
- Methane slip: the Annex II default for the official balance. ``slip_source=test_report`` uses the engine's
  FAT value instead (converted to % of LNG mass through the SFOC at the vessel's load and the Annex II LCVs); it
  would need certification under Art. 10(5) and is reported as a what-if.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from storyteller.calc import gen_runtime as rt
from storyteller.calc.api import CalcError, CalcModuleSpec, ModuleResult, Sourced, record_input
from storyteller.calc.modules.fueleu import ConsumerType, EnergyScope, assess, default_table
from storyteller.tracecalc import Qualifiers, Trace

MRV_SCOPE = {"intra-EU": EnergyScope.INTRA_EU, "EU-to-non-EU": EnergyScope.EXTRA_EU,
             "non-EU-to-EU": EnergyScope.EXTRA_EU}   # "non-EU": outside Art. 2(1), 0%
FUELS = {"mgo": ("MGO", "MDO_MGO", "ME", ConsumerType.ICE), "lng": ("LNG", "LNG", "ME_LNG", ConsumerType.LNG_OTTO_MS)}
PLACEHOLDER_IMO = "0000000"


class FuelEUVessel:
    spec = CalcModuleSpec(
        id="fueleu_vessel", name="FuelEU Maritime balance of a vessel (voyage report)", version="1.4",
        reference_document="Regulation (EU) 2023/1805", reference_version="2023/1805",
        outputs=["ghg_intensity", "compliance_balance_t", "penalty_eur", "in_scope_share_pct"], scope="fueleu",
    )

    def compute(self, inputs: dict[str, Any], params: dict[str, Any]) -> ModuleResult:
        vessel, engine = params["vessel"], params.get("engine")
        year = int(params.get("year") or 2025)
        inputs = _wrap(inputs)
        slip_source = params.get("slip_source", "annex_ii")
        up = Trace(qualifiers=Qualifiers(period=str(year), entity=vessel, scope="fueleu"))

        # 1. voyage report fuel per MRV scope (upstream, with evidence)
        rows, links, outside = [], {}, []
        for fuel, (label, pathway, consumer, _) in FUELS.items():
            for scope_label, src in sorted((inputs.get(f"{fuel}_t") or {}).items()):
                sid = f"voyage.{fuel}_t@{scope_label}"
                if scope_label not in MRV_SCOPE:
                    record_input(up, sid, f"{label} on voyages {scope_label}", src,
                                 notes=("outside the scope of Art. 2(1): not counted",))
                    outside.append(sid)
                    continue
                step = record_input(up, sid, f"{label} on voyages {scope_label}", src)
                cid = f"{label} {scope_label}"
                rows.append({"id": cid, "fuel_id": label, "consumer_id": consumer, "mass_t": str(step.value),
                             "scope": MRV_SCOPE[scope_label].value, "source": src.evidence[0].source if src.evidence else None})
                links[f"consumption[{cid}].mass_t"] = sid
        if not rows:
            raise CalcError(f"no voyage report fuel for {vessel}")

        # 2. telemetry: months covered and reconciliation with the voyage report
        self._telemetry(up, inputs)

        # 3. engine link: FAT methane slip as % of LNG mass (what-if unless certified)
        slip_pct = None
        engine_trace = None
        if engine and inputs.get("methane_slip") and inputs.get("sfoc_curve") and inputs.get("avg_load"):
            engine_trace, slip_pct = self._engine_slip(engine, inputs, year)
        if slip_source == "test_report" and slip_pct is None:
            raise CalcError(f"no FAT methane slip, SFOC curve or telemetry load for the engine of {vessel}")

        # 4. the regulation, via the ported library
        lng_rows = [r for r in rows if r["fuel_id"] == "LNG"]
        if slip_source == "test_report":
            for r in lng_rows:
                r["certified_ttw"] = {"c_slip_pct": str(slip_pct.value), "certificate_ref": "FAT report (not certified)"}
        data = {
            "ship": {"imo": PLACEHOLDER_IMO, "name": vessel,
                     "consumer_units": [{"id": c, "type": t.value} for _, (_, _, c, t) in FUELS.items()]},
            "year": year,
            "fuels": [{"id": label, "pathway": pathway} for _, (label, pathway, _, _) in FUELS.items()],
            "consumption": rows,
        }
        result = assess(data)
        trace = result.trace.link_upstream(up, links)
        if slip_source == "test_report" and engine_trace is not None:
            slip_links = {f"consumption[{r['id']}].c_slip_pct": "engine.c_slip_pct" for r in lng_rows
                          if f"consumption[{r['id']}].c_slip_pct" in trace}
            trace = trace.link_upstream(engine_trace, slip_links, tolerance=Decimal("1e-12"))
        notes = [f"ship identity: the corpus has no IMO number; placeholder {PLACEHOLDER_IMO} used"]
        if outside:
            notes.append("voyages between two non-EU ports are outside Art. 2(1) and not counted")
        notes.append("methane slip: " + ("engine FAT value, would need certification under Art. 10(5) (what-if)"
                                         if slip_source == "test_report" else "Annex II default"))
        self._scope_share(trace)
        self._voyage_counts(trace, inputs)
        # comparisons stated by code, so no writer has to compare two numbers (rule 2)
        target = trace["target.ghg_intensity"].value if "target.ghg_intensity" in trace else None
        if target is not None:
            above = result.ghg_intensity.value > target
            notes.insert(0, f"{'above' if above else 'at or below'} the {year} GHG intensity limit of "
                            f"{target.normalize():f} gCO2eq/MJ")
        ghg = trace[result.ghg_intensity.id].model_copy(update={"notes": (*result.ghg_intensity.notes, *notes)})
        trace.steps[ghg.id] = ghg
        cb = trace[result.compliance_balance_t.id]
        verdict = "a deficit: the ship misses the target" if cb.value < 0 else "a surplus: the ship meets the target"
        cb = cb.model_copy(update={"notes": (*cb.notes, verdict)})
        trace.steps[cb.id] = cb
        headline = {"ghg_intensity": ghg, "compliance_balance_t": cb, "penalty_eur": trace[result.penalty_eur.id]}
        if "fuel.in_scope_share_pct" in trace:
            headline["in_scope_share_pct"] = trace["fuel.in_scope_share_pct"]
        return ModuleResult(headline=headline, trace=trace)

    @staticmethod
    def _scope_share(t: Trace) -> None:
        """Share of the year's fuel (all voyages, by mass) that falls under FuelEU after the Art. 2 shares."""
        voyages = [s for s in t if s.id.startswith("voyage.")]
        in_scope = [t[f"fuel[{label}].mass_g"] for label, *_ in FUELS.values() if f"fuel[{label}].mass_g" in t]
        if not voyages or not in_scope:
            return
        total = t.record("fuel.total_t", "Fuel used on all voyages", sum((s.value for s in voyages), Decimal(0)), "t",
                         formula="sum of voyage report rows (all MRV scopes)", deps=voyages)
        g_per_t = t.steps.get("constant.g_per_t")
        scope_g = sum((s.value for s in in_scope), Decimal(0))
        inside = t.record("fuel.in_scope_t", "Fuel in FuelEU scope (after Art. 2 shares)",
                          scope_g / (g_per_t.value if g_per_t else Decimal(10**6)), "t",
                          formula="sum of in-scope fuel masses / g per t", deps=[*in_scope, *([g_per_t] if g_per_t else [])])
        shares = [t.record(f"constant.art2_share_{k}_pct", f"Art. 2(1) share of fuel on {label} voyages", Decimal(v), "%",
                           kind="constant", legal_ref="Art. 2(1)")
                  for k, label, v in (("intra_eu", "intra-EU", 100), ("to_from_non_eu", "EU to or from non-EU port", 50),
                                      ("non_eu", "non-EU (between non-EU ports)", 0))]
        t.record("fuel.in_scope_share_pct", "Share of the year's fuel in FuelEU scope",
                 inside.value / total.value * 100, "%", formula="in-scope fuel / all fuel x 100",
                 deps=[inside, total, *shares],
                 notes=(("intra-EU voyages count 100%, voyages to or from a non-EU port 50%, voyages between "
                         "non-EU ports 0% (Art. 2(1))"),))

    @staticmethod
    def _voyage_counts(t: Trace, inputs: dict[str, Any]) -> None:
        """Voyages per MRV scope (counted at ingest) and the voyages to or from a non-EU port (50% share)."""
        counts = inputs.get("voyages") or {}
        steps = {g: record_input(t, f"voyages@{g}", f"Number of {g} voyages", src) for g, src in sorted(counts.items())}
        extra = [s for g, s in steps.items() if MRV_SCOPE.get(g) == EnergyScope.EXTRA_EU]
        if extra:
            t.record("voyages.to_or_from_non_eu", "Voyages to or from a non-EU port (50% share)",
                     sum((s.value for s in extra), Decimal(0)), "voyages", formula="EU-to-non-EU + non-EU-to-EU",
                     deps=extra)

    def _telemetry(self, t: Trace, inputs: dict[str, Any]) -> None:
        months = inputs.get("telemetry_months")
        if months is not None:
            note = ("telemetry covers every month of the year" if months.d >= 12 else
                    f"telemetry covers only {months.d.normalize():f} of 12 months; fuel masses come from the "
                    "voyage report, which is not affected")
            record_input(t, "telemetry.months", "Months with telemetry", months, notes=(note,))
        for fuel in FUELS:
            tel = inputs.get(f"telemetry_{fuel}_t")
            voyages = inputs.get(f"{fuel}_t") or {}
            if tel is None or not voyages:
                continue
            tstep = record_input(t, f"telemetry.{fuel}_t", f"{FUELS[fuel][0]} in telemetry", tel)
            vsum = sum((s.d for s in voyages.values()), Decimal(0))
            diff = vsum - tstep.value
            t.record(f"reconciliation.{fuel}_t", f"{FUELS[fuel][0]}: voyage report minus telemetry", diff, "t",
                     formula="sum of voyage rows - telemetry total", deps=[tstep],
                     notes=("voyage report and telemetry agree" if diff == 0 else
                            f"voyage report and telemetry differ by {diff:f} t",))

    def _engine_slip(self, engine: str, inputs: dict[str, Any], year: int) -> tuple[Trace, Any]:
        et = Trace(qualifiers=Qualifiers(period=str(year), entity=engine, method="FAT test bed"))
        slip = record_input(et, "engine.methane_slip", f"{engine} methane slip (FAT)", inputs["methane_slip"])
        load = record_input(et, "engine.vessel_load", "Vessel average engine load (telemetry)", inputs["avg_load"])
        sfoc = rt.interp(et, "engine.sfoc_at_load", f"{engine} SFOC at the vessel's load (diesel-equivalent)",
                         "engine.sfoc", inputs["sfoc_curve"], load, unit="g/kWh")
        table = default_table()
        lcv_mgo = et.record("engine.lcv_mgo", "LCV of MGO", Decimal(table.pathway("MDO_MGO").lcv), "MJ/g",
                            kind="factor", legal_ref="Annex II")
        lcv_lng = et.record("engine.lcv_lng", "LCV of LNG", Decimal(table.pathway("LNG").lcv), "MJ/g",
                            kind="factor", legal_ref="Annex II")
        lng_sfoc = et.record("engine.lng_sfoc", "LNG consumption per kWh (energy-equivalent)",
                             sfoc.value * lcv_mgo.value / lcv_lng.value, "g/kWh",
                             formula="SFOC x LCV_MGO / LCV_LNG", deps=[sfoc, lcv_mgo, lcv_lng])
        pct = et.record("engine.c_slip_pct", "Methane slip as % of LNG mass (from the FAT report)",
                        slip.value / lng_sfoc.value * 100, "%", formula="slip / LNG SFOC x 100", deps=[slip, lng_sfoc],
                        notes=("would replace the Annex II default only if certified under Art. 10(5)",))
        return et, pct


UNITS = {"mgo_t": "t", "lng_t": "t", "telemetry_mgo_t": "t", "telemetry_lng_t": "t", "telemetry_months": "months",
         "methane_slip": "g CH4/kWh", "avg_load": "%", "sfoc_curve": "g/kWh", "voyages": "voyages"}


def _wrap(inputs: dict[str, Any]) -> dict[str, Any]:
    """Runner inputs are Sourced already; plain numbers (tests, direct calls) are wrapped without evidence."""
    out: dict[str, Any] = {}
    for k, v in inputs.items():
        unit = UNITS.get(k)
        if isinstance(v, dict):
            out[k] = {kk: vv if isinstance(vv, Sourced) else rt.sourced(f"{k}@{kk}", vv, unit) for kk, vv in v.items()}
        elif v is not None:
            out[k] = v if isinstance(v, Sourced) else rt.sourced(k, v, unit)
    return out
