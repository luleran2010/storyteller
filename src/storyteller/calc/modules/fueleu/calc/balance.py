"""Annex IV: compliance balance and FuelEU penalties (Art. 23(2))."""

from __future__ import annotations

from decimal import Decimal

from storyteller.tracecalc.trace import CalcStep, Trace

VLSFO_MJ_PER_T = Decimal(41_000)
PENALTY_EUR_PER_T_VLSFO = Decimal(2_400)
RFNBO_SUBTARGET_SHARE = Decimal("0.02")


def compliance_balance(trace: Trace, target: CalcStep, actual: CalcStep, energy_total: CalcStep) -> CalcStep:
    cb = trace.record(
        "compliance_balance.gco2eq",
        "Compliance balance",
        (target.value - actual.value) * energy_total.value,
        "gCO2eq",
        formula="CB = (GHGIE_target - GHGIE_actual) × (Σ_i M_i × LCV_i + Σ_k E_k)",
        legal_ref="Annex IV, Part A(a)",
        deps=[target, actual, energy_total],
        notes=["Positive = compliance surplus, negative = compliance deficit"],
    )
    return cb


def compliance_balance_tonnes(trace: Trace, cb: CalcStep) -> CalcStep:
    t_to_g = trace["constant.g_per_t"]
    return trace.record(
        "compliance_balance.tco2eq", "Compliance balance", cb.value / t_to_g.value, "tCO2eq",
        formula="CB / 10^6", legal_ref="Annex IV, Part A(a)", deps=[cb, t_to_g],
    )


def ghg_penalty(trace: Trace, cb: CalcStep, actual: CalcStep, consecutive_deficit_periods: int) -> CalcStep:
    vlsfo = trace.record("constant.vlsfo_mj_per_t", "Energy of 1 t VLSFO", VLSFO_MJ_PER_T, "MJ/t", kind="constant",
                         legal_ref="Annex IV, Part B")
    price = trace.record("constant.penalty_eur_per_t", "Penalty per t VLSFO equivalent", PENALTY_EUR_PER_T_VLSFO,
                         "EUR/t", kind="constant", legal_ref="Annex IV, Part B")
    deficit = cb.value < 0
    t_eq = trace.record(
        "penalty.vlsfo_equivalent_t",
        "Deficit in t VLSFO equivalent",
        (abs(cb.value) / (actual.value * vlsfo.value)) if deficit else Decimal(0),
        "t",
        formula="|CB| / (GHGIE_actual × 41 000)",
        legal_ref="Annex IV, Part B(a)",
        deps=[cb, actual, vlsfo],
        notes=[] if deficit else ["No deficit: no penalty"],
    )
    n = trace.record("penalty.consecutive_periods", "Consecutive deficit periods n", Decimal(consecutive_deficit_periods),
                     "-", kind="input", legal_ref="Art. 23(2)")
    mult = trace.record(
        "penalty.multiplier", "Repeat-deficit multiplier", 1 + (n.value - 1) / 10, "-",
        formula="1 + (n - 1) / 10", legal_ref="Art. 23(2)", deps=[n],
    )
    return trace.record(
        "penalty.eur",
        "FuelEU penalty before banking, borrowing and pooling",
        t_eq.value * price.value * mult.value,
        "EUR",
        formula="|CB| / (GHGIE_actual × 41 000) × 2 400 × (1 + (n - 1) / 10)",
        legal_ref="Annex IV, Part B(a); Art. 23(2)",
        deps=[t_eq, price, mult],
    )


def rfnbo_balance(trace: Trace, energy_fuels: CalcStep, energy_rfnbo: CalcStep) -> CalcStep:
    share = trace.record("constant.rfnbo_subtarget_share", "RFNBO subtarget share", RFNBO_SUBTARGET_SHARE, "-",
                         kind="constant", legal_ref="Art. 5(3)")
    return trace.record(
        "rfnbo.compliance_balance_mj",
        "RFNBO subtarget compliance balance",
        share.value * energy_fuels.value - energy_rfnbo.value,
        "MJ",
        formula="CB_RFNBO = 0.02 × Σ_i M_i × LCV_i - Σ_RFNBO M_i × LCV_i",
        legal_ref="Annex IV, Part A(b)",
        deps=[share, energy_fuels, energy_rfnbo],
        notes=["Sign is the reverse of the GHG balance: positive = shortfall", "OPS energy excluded (Art. 5(10))"],
    )


def rfnbo_penalty(trace: Trace, cb_rfnbo: CalcStep, price_difference: Decimal) -> CalcStep:
    vlsfo = trace["constant.vlsfo_mj_per_t"]
    pd = trace.record("rfnbo.price_difference", "Pd: RFNBO vs fossil price difference", price_difference, "EUR/t",
                      kind="input", legal_ref="Annex IV, Part B(b); Art. 5(6)")
    shortfall = cb_rfnbo.value > 0
    return trace.record(
        "rfnbo.penalty_eur",
        "FuelEU penalty (RFNBO subtarget)",
        (cb_rfnbo.value / vlsfo.value * pd.value) if shortfall else Decimal(0),
        "EUR",
        formula="CB_RFNBO / 41 000 × Pd, if CB_RFNBO > 0",
        legal_ref="Annex IV, Part B(b)",
        deps=[cb_rfnbo, vlsfo, pd],
    )
