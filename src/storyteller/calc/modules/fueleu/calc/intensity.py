"""Annex I: GHG intensity of the energy used on board (Equations (1) and (2))."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from storyteller.calc.modules.fueleu.enums import FuelClass
from storyteller.calc.modules.fueleu.factors import EmissionFactorTable, FactorResolutionError, Resolved
from storyteller.calc.modules.fueleu.models import Fuel, ReportingInput
from storyteller.tracecalc.trace import CalcStep, Trace

ANNEX_I = "Annex I"
EQ1 = "Annex I, Eq. (1)"
EQ2 = "Annex I, Eq. (2)"
GRAMS_PER_TONNE = Decimal(1_000_000)
RFNBO_REWARD = Decimal(2)
RFNBO_REWARD_LAST_YEAR = 2033

# Annex I wind reward table: (minimum P_wind / P_prop, f_wind), checked from the top.
WIND_BANDS: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal("0.15"), Decimal("0.95")),
    (Decimal("0.10"), Decimal("0.97")),
    (Decimal("0.05"), Decimal("0.99")),
)


@dataclass
class IntensityResult:
    actual: CalcStep  # GHGIE_actual, after f_wind
    wtt: CalcStep
    ttw: CalcStep
    f_wind: CalcStep
    energy_total: CalcStep  # Σ Mi·LCVi + Σ Ek (Annex IV denominator, no RWD)
    energy_fuels: CalcStep  # Σ Mi·LCVi
    energy_rfnbo: CalcStep  # Σ over RFNBO fuels of Mi·LCVi
    per_fuel_energy: dict[str, CalcStep] = field(default_factory=dict)


def _factor(trace: Trace, id: str, label: str, r: Resolved, unit: str, legal_ref: str) -> CalcStep:
    notes = [r.note] if r.note else []
    if r.origin == "certified":
        legal_ref = "Art. 10"
    return trace.record(id, label, r.value, unit, kind="factor", legal_ref=legal_ref, source=r.source, notes=notes)


def _certified(value: Decimal | None, ref: str | None, what: str) -> Resolved | None:
    if value is None:
        return None
    note = f"Certified {what} used" + (f" (certificate {ref})" if ref else "")
    return Resolved(value=value, origin="certified", note=note, source=ref)


def _fuel_factors(trace: Trace, table: EmissionFactorTable, fuel: Fuel, year: int) -> tuple[CalcStep, CalcStep, CalcStep]:
    """Record LCV_i, CO2eq_WtT,i and RWD_i for one fuel."""
    p = table.pathway(fuel.pathway)
    c = fuel.certified
    where = f"{p.id} ({fuel.id})"
    base = f"fuel[{fuel.id}]"

    lcv_r = _certified(c.lcv_mj_per_g if c else None, c.certificate_ref if c else None, "LCV") or table.resolve(
        p.fuel_class, "lcv", p.lcv, where
    )
    lcv = _factor(trace, f"{base}.lcv", f"LCV of {fuel.id}", lcv_r, "MJ/g", "Annex II, col. 3")

    if c and c.e_value_gco2eq_per_mj is not None:
        # Annex II col. 4(a): WtT = E - Cf_CO2 / LCV, to avoid double counting combustion CO2.
        cf_cells = {r.cf_co2 for r in p.consumers}
        if len(cf_cells) != 1:
            raise FactorResolutionError(f"{where}: Cf_CO2 differs between consumer rows; supply a certified WtT instead of E")
        cf = trace.record(
            f"{base}.cf_co2_for_wtt",
            f"Cf_CO2 of {fuel.id} used to adjust E",
            table.resolve(p.fuel_class, "cf_co2", cf_cells.pop(), where).value,
            "gCO2/gFuel",
            kind="factor",
            legal_ref="Annex II, col. 6",
        )
        e = trace.record(
            f"{base}.e_value",
            f"E value of {fuel.id}",
            c.e_value_gco2eq_per_mj,
            "gCO2eq/MJ",
            kind="input",
            legal_ref="Directive (EU) 2018/2001, Annex V Part C / Annex VI Part B",
            notes=[f"certificate {c.certificate_ref}"] if c.certificate_ref else [],
        )
        wtt = trace.record(
            f"{base}.wtt",
            f"WtT factor of {fuel.id}",
            e.value - cf.value / lcv.value,
            "gCO2eq/MJ",
            formula="CO2eq_WtT = E - Cf_CO2 / LCV",
            legal_ref="Annex II, col. 4(a)",
            deps=[e, cf, lcv],
        )
    else:
        wtt_r = _certified(c.wtt_gco2eq_per_mj if c else None, c.certificate_ref if c else None, "WtT factor") or table.resolve(
            p.fuel_class, "wtt", p.wtt, where
        )
        wtt = _factor(trace, f"{base}.wtt", f"WtT factor of {fuel.id}", wtt_r, "gCO2eq/MJ", "Annex II, col. 4")

    rewarded = p.fuel_class == FuelClass.RFNBO and fuel.apply_rfnbo_reward and year <= RFNBO_REWARD_LAST_YEAR
    note = (
        "RFNBO reward factor applied (2025-2033)"
        if rewarded
        else ("RFNBO reward not applied" if p.fuel_class == FuelClass.RFNBO else "Not an RFNBO")
    )
    rwd = trace.record(
        f"{base}.rwd",
        f"Reward factor RWD for {fuel.id}",
        RFNBO_REWARD if rewarded else Decimal(1),
        "-",
        kind="factor",
        legal_ref="Art. 5(1); Annex I",
        notes=[note],
    )
    return lcv, wtt, rwd


def _wind_factor(trace: Trace, inp: ReportingInput) -> CalcStep:
    w = inp.ship.wind_assist
    if w is None:
        return trace.record(
            "wind.f_wind", "Wind reward factor f_wind", Decimal(1), "-", kind="factor", legal_ref=ANNEX_I,
            notes=["No wind-assisted propulsion declared"],
        )
    pw = trace.record("wind.p_wind_kw", "Available effective wind power", w.p_wind_kw, "kW", kind="input", legal_ref=ANNEX_I)
    pp = trace.record("wind.p_prop_kw", "Propulsion power", w.p_prop_kw, "kW", kind="input", legal_ref=ANNEX_I)
    ratio = trace.record(
        "wind.ratio", "P_wind / P_prop", pw.value / pp.value, "-", formula="P_wind / P_prop", legal_ref=ANNEX_I, deps=[pw, pp]
    )
    f = Decimal(1)
    note = "Ratio below 0.05: no reward"
    for threshold, factor in WIND_BANDS:
        if ratio.value >= threshold:
            f, note = factor, f"Ratio ≥ {threshold}: f_wind = {factor}"
            break
    return trace.record(
        "wind.f_wind", "Wind reward factor f_wind", f, "-", formula="lookup(P_wind / P_prop)", legal_ref=ANNEX_I,
        deps=[ratio], notes=[note, "Bands read as lower bounds: 0.05 → 0.99, 0.10 → 0.97, ≥0.15 → 0.95"],
    )


def ghg_intensity(trace: Trace, inp: ReportingInput, table: EmissionFactorTable) -> IntensityResult:
    fuels = {f.id: f for f in inp.fuels}
    units = {u.id: u for u in inp.ship.consumer_units}
    gwp = table.gwp100

    g_co2 = trace.record("constant.gwp_co2", "GWP100 CO2", gwp.co2, "-", kind="constant", legal_ref=gwp.source)
    g_ch4 = trace.record("constant.gwp_ch4", "GWP100 CH4", gwp.ch4, "-", kind="constant", legal_ref=gwp.source)
    g_n2o = trace.record("constant.gwp_n2o", "GWP100 N2O", gwp.n2o, "-", kind="constant", legal_ref=gwp.source)
    t_to_g = trace.record("constant.g_per_t", "Grams per tonne", GRAMS_PER_TONNE, "g/t", kind="constant")

    # --- M_i,j in scope ------------------------------------------------------
    masses_by_fuel: dict[str, list[CalcStep]] = {f.id: [] for f in inp.fuels}
    rows: list[tuple[str, CalcStep]] = []  # (consumption id, in-scope mass step)
    for idx, row in enumerate(inp.consumption):
        cid = inp.consumption_id(idx)
        base = f"consumption[{cid}]"
        m_t = trace.record(
            f"{base}.mass_t",
            f"Fuel {row.fuel_id} consumed by {row.consumer_id} ({row.scope.value})",
            row.mass_t,
            "t",
            kind="input",
            source=row.source,
        )
        share = trace.record(
            f"{base}.scope_share", f"Article 2 share ({row.scope.value})", row.scope.share, "-", kind="constant",
            legal_ref=row.scope.legal_ref,
        )
        m_g = trace.record(
            f"{base}.mass_in_scope_g",
            f"M_i,j in scope: {row.fuel_id} in {row.consumer_id}",
            m_t.value * t_to_g.value * share.value,
            "g",
            formula="M_i,j = mass_t × 10^6 × scope share",
            legal_ref=row.scope.legal_ref,
            deps=[m_t, t_to_g, share],
        )
        masses_by_fuel[row.fuel_id].append(m_g)
        rows.append((cid, m_g))

    # --- per fuel i: energy and WtT ------------------------------------------
    energy_rwd_terms: list[CalcStep] = []
    energy_terms: list[CalcStep] = []
    rfnbo_terms: list[CalcStep] = []
    wtt_terms: list[CalcStep] = []
    per_fuel_energy: dict[str, CalcStep] = {}
    for fuel in inp.fuels:
        if not masses_by_fuel[fuel.id]:
            continue
        base = f"fuel[{fuel.id}]"
        lcv, wtt, rwd = _fuel_factors(trace, table, fuel, inp.year)
        m_i = trace.record(
            f"{base}.mass_g", f"M_i: total in-scope mass of {fuel.id}", sum(m.value for m in masses_by_fuel[fuel.id]),
            "g", formula="M_i = Σ_j M_i,j", legal_ref=EQ1, deps=masses_by_fuel[fuel.id],
        )
        e = trace.record(
            f"{base}.energy_mj", f"Energy from {fuel.id}", m_i.value * lcv.value, "MJ", formula="M_i × LCV_i",
            legal_ref=EQ1, deps=[m_i, lcv],
        )
        e_rwd = trace.record(
            f"{base}.energy_rewarded_mj", f"Reward-weighted energy from {fuel.id}", e.value * rwd.value, "MJ",
            formula="M_i × LCV_i × RWD_i", legal_ref=EQ1, deps=[e, rwd],
        )
        w = trace.record(
            f"{base}.wtt_emissions_g", f"WtT emissions of {fuel.id}", e.value * wtt.value, "gCO2eq",
            formula="M_i × CO2eq_WtT,i × LCV_i", legal_ref=EQ1, deps=[e, wtt],
        )
        per_fuel_energy[fuel.id] = e
        energy_terms.append(e)
        energy_rwd_terms.append(e_rwd)
        wtt_terms.append(w)
        if table.pathway(fuel.pathway).fuel_class == FuelClass.RFNBO:
            rfnbo_terms.append(e)

    # --- per OPS connection k --------------------------------------------------
    ops_energy: list[CalcStep] = []
    for o in inp.ops:
        base = f"ops[{o.id}]"
        ek = trace.record(f"{base}.electricity_mj", f"OPS electricity at {o.id}", o.electricity_mj, "MJ", kind="input",
                          legal_ref=EQ1, source=o.source)
        fk = trace.record(f"{base}.wtt", f"WtT factor of OPS electricity at {o.id}", o.wtt_gco2eq_per_mj, "gCO2eq/MJ",
                          kind="input", legal_ref="Annex II (EU energy mix)", source=o.source)
        wtt_terms.append(trace.record(
            f"{base}.wtt_emissions_g", f"WtT emissions of OPS electricity at {o.id}", ek.value * fk.value, "gCO2eq",
            formula="E_k × CO2eq_electricity,k", legal_ref=EQ1, deps=[ek, fk],
        ))
        ops_energy.append(ek)

    energy_fuels = trace.record(
        "energy.fuels_mj", "Energy from fuels", sum((s.value for s in energy_terms), Decimal(0)), "MJ",
        formula="Σ_i M_i × LCV_i", legal_ref="Annex IV, Part A", deps=energy_terms,
    )
    energy_total = trace.record(
        "energy.total_mj", "Total in-scope energy used on board", energy_fuels.value + sum((s.value for s in ops_energy), Decimal(0)),
        "MJ", formula="Σ_i M_i × LCV_i + Σ_k E_k", legal_ref="Annex IV, Part A", deps=[energy_fuels, *ops_energy],
    )
    denom = trace.record(
        "energy.denominator_mj", "Reward-weighted energy (Eq. 1 denominator)",
        sum((s.value for s in energy_rwd_terms), Decimal(0)) + sum((s.value for s in ops_energy), Decimal(0)), "MJ",
        formula="Σ_i M_i × LCV_i × RWD_i + Σ_k E_k", legal_ref=EQ1, deps=[*energy_rwd_terms, *ops_energy],
    )
    if denom.value == 0:
        raise ValueError("No in-scope energy: cannot compute GHG intensity")
    energy_rfnbo = trace.record(
        "energy.rfnbo_mj", "Energy from RFNBO", sum((s.value for s in rfnbo_terms), Decimal(0)), "MJ",
        formula="Σ_RFNBO M_i × LCV_i", legal_ref="Annex IV, Part A(b)", deps=rfnbo_terms,
    )

    wtt = trace.record(
        "ghg_intensity.wtt", "Well-to-tank GHG intensity", sum(s.value for s in wtt_terms) / denom.value, "gCO2eq/MJ",
        formula="(Σ_i M_i × CO2eq_WtT,i × LCV_i + Σ_k E_k × CO2eq_electricity,k) / (Σ_i M_i × LCV_i × RWD_i + Σ_k E_k)",
        legal_ref=EQ1, deps=[*wtt_terms, denom],
    )

    # --- per consumption row i,j: TtW ------------------------------------------
    ttw_terms: list[CalcStep] = []
    for idx, (cid, m_g) in enumerate(rows):
        row = inp.consumption[idx]
        fuel = fuels[row.fuel_id]
        unit = units[row.consumer_id]
        p = table.pathway(fuel.pathway)
        base = f"consumption[{cid}]"
        where = f"{p.id} in {unit.id} ({unit.type.value})"
        crow, row_note = table.consumer_row(p.id, unit.type) if not _fully_certified(row) else (None, None)
        cert = row.certified_ttw

        def pick(column: str, cert_value: Decimal | None, what: str) -> Resolved:
            r = _certified(cert_value, cert.certificate_ref if cert else None, what)
            if r:
                return r
            assert crow is not None
            res = table.resolve(p.fuel_class, column, getattr(crow, column), where)  # type: ignore[arg-type]
            if row_note:
                return res.model_copy(update={"note": "; ".join(n for n in (row_note, res.note) if n)})
            return res

        cf_co2 = _factor(trace, f"{base}.cf_co2", f"Cf_CO2 ({where})",
                         pick("cf_co2", cert.cf_co2 if cert else None, "Cf_CO2"), "gCO2/gFuel", "Annex II, col. 6")
        cf_ch4 = _factor(trace, f"{base}.cf_ch4", f"Cf_CH4 ({where})",
                         pick("cf_ch4", cert.cf_ch4 if cert else None, "Cf_CH4"), "gCH4/gFuel", "Annex II, col. 7")
        cf_n2o = _factor(trace, f"{base}.cf_n2o", f"Cf_N2O ({where})",
                         pick("cf_n2o", cert.cf_n2o if cert else None, "Cf_N2O"), "gN2O/gFuel", "Annex II, col. 8")
        c_slip = _factor(trace, f"{base}.c_slip_pct", f"C_slip ({where})",
                         pick("c_slip", cert.c_slip_pct if cert else None, "C_slip"), "%", "Annex II, col. 9")

        co2eq = trace.record(
            f"{base}.co2eq_ttw_per_g", f"TtW CO2eq of combusted {row.fuel_id} in {unit.id}",
            cf_co2.value * g_co2.value + cf_ch4.value * g_ch4.value + cf_n2o.value * g_n2o.value, "gCO2eq/gFuel",
            formula="Cf_CO2 × GWP_CO2 + Cf_CH4 × GWP_CH4 + Cf_N2O × GWP_N2O", legal_ref=EQ2,
            deps=[cf_co2, cf_ch4, cf_n2o, g_co2, g_ch4, g_n2o],
        )
        co2eq_slip = trace.record(
            f"{base}.co2eq_ttw_slip_per_g", f"TtW CO2eq of slipped {row.fuel_id} in {unit.id}", g_ch4.value,
            "gCO2eq/gFuel", formula="Csf_CO2 × GWP_CO2 + Csf_CH4 × GWP_CH4 + Csf_N2O × GWP_N2O, with Csf_CH4 = 1, others 0",
            legal_ref=ANNEX_I, deps=[g_ch4],
        )
        slip = c_slip.value / 100
        ttw_terms.append(trace.record(
            f"{base}.ttw_emissions_g", f"TtW emissions of {row.fuel_id} in {unit.id}",
            m_g.value * ((1 - slip) * co2eq.value + slip * co2eq_slip.value), "gCO2eq",
            formula="M_i,j × [(1 - C_slip/100) × CO2eq_TtW,i,j + (C_slip/100) × CO2eq_TtW,slip,i,j]",
            legal_ref=EQ1, deps=[m_g, c_slip, co2eq, co2eq_slip],
        ))

    ttw = trace.record(
        "ghg_intensity.ttw", "Tank-to-wake GHG intensity", sum((s.value for s in ttw_terms), Decimal(0)) / denom.value,
        "gCO2eq/MJ", formula="Σ_i Σ_j TtW emissions_i,j / (Σ_i M_i × LCV_i × RWD_i + Σ_k E_k)", legal_ref=EQ1,
        deps=[*ttw_terms, denom],
    )
    f_wind = _wind_factor(trace, inp)
    actual = trace.record(
        "ghg_intensity.actual", "GHG intensity of energy used on board", f_wind.value * (wtt.value + ttw.value),
        "gCO2eq/MJ", formula="GHGIE_actual = f_wind × (WtT + TtW)", legal_ref=EQ1, deps=[f_wind, wtt, ttw],
    )
    return IntensityResult(
        actual=actual, wtt=wtt, ttw=ttw, f_wind=f_wind, energy_total=energy_total, energy_fuels=energy_fuels,
        energy_rfnbo=energy_rfnbo, per_fuel_energy=per_fuel_energy,
    )


def _fully_certified(row) -> bool:  # type: ignore[no-untyped-def]
    c = row.certified_ttw
    return bool(c) and all(v is not None for v in (c.cf_co2, c.cf_ch4, c.cf_n2o, c.c_slip_pct))
