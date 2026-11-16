from __future__ import annotations

from decimal import Decimal

import pytest

from conftest import D, make_input, single_fuel
from storyteller.calc.modules.fueleu import ComplianceResult, FactorResolutionError, assess
from storyteller.calc.modules.fueleu.calc.target import reduction_pct


def approx(value: Decimal, expected: str, tol: str = "0.01") -> bool:
    return abs(value - D(expected)) <= D(tol)


# --- Article 4(2) -------------------------------------------------------------


@pytest.mark.parametrize(
    "year, expected",
    [(2025, "89.3368"), (2029, "89.3368"), (2030, "85.6904"), (2035, "77.9418"), (2040, "62.9004"),
     (2045, "34.6408"), (2050, "18.232")],
)
def test_target_by_year(year: int, expected: str) -> None:
    r = assess(single_fuel("HFO", year=year))
    assert r.target.value == D(expected)


def test_no_target_before_2025() -> None:
    with pytest.raises(ValueError):
        reduction_pct(2024)


# --- Annex I against widely published reference intensities ------------------


@pytest.mark.parametrize(
    "pathway, consumer, expected",
    [
        ("HFO", "ME1", "91.74"),
        ("LFO", "ME1", "91.39"),
        ("MDO_MGO", "ME1", "90.77"),
        ("LNG", "ME_LNG", "89.20"),  # LNG Otto, medium speed: 3.1 % slip
        ("LNG", "ME_LNG_D", "76.08"),  # LNG Diesel, slow speed: 0.2 % slip
    ],
)
def test_reference_ghg_intensities(pathway: str, consumer: str, expected: str) -> None:
    r = assess(single_fuel(pathway, consumer))
    assert approx(r.ghg_intensity.value, expected), r.ghg_intensity.value


def test_hfo_worked_example(hfo_input) -> None:
    """Hand calculation for 10 000 t HFO, 2025, fully intra-EU."""
    r = assess(hfo_input)
    ttw_per_g = D("3.114") * 1 + D("0.00005") * 25 + D("0.00018") * 298
    actual = D("13.5") + ttw_per_g / D("0.0405")
    energy = D("10000") * 10**6 * D("0.0405")
    cb = (D("89.3368") - actual) * energy
    penalty = abs(cb) / (actual * 41000) * 2400

    assert r.ghg_intensity.value == actual
    assert r.energy_total.value == energy
    assert r.compliance_balance.value == cb
    assert r.penalty_eur.value == penalty
    assert not r.compliant
    assert approx(r.penalty_eur.value, "622088", tol="1")


def test_repeat_deficit_multiplier(hfo_input) -> None:
    base = assess(hfo_input).penalty_eur.value
    third = assess({**hfo_input, "consecutive_deficit_periods": 3}).penalty_eur.value
    assert third == base * D("1.2")


def test_surplus_has_no_penalty() -> None:
    r = assess(single_fuel("LNG", "ME_LNG_D"))
    assert r.compliant and r.compliance_balance.value > 0
    assert r.penalty_eur.value == 0


# --- Article 2 scope ----------------------------------------------------------


def test_extra_eu_counts_half(hfo_input) -> None:
    full = assess(hfo_input)
    half_input = make_input(
        [{"id": "HFO", "pathway": "HFO"}],
        [{"fuel_id": "HFO", "consumer_id": "ME1", "mass_t": "10000", "scope": "extra_eu"}],
    )
    half = assess(half_input)
    assert half.energy_total.value == full.energy_total.value / 2
    assert half.ghg_intensity.value == full.ghg_intensity.value


# --- OPS, RFNBO reward, wind ---------------------------------------------------


def test_ops_electricity_lowers_intensity(hfo_input) -> None:
    base = assess(hfo_input)
    with_ops = assess({**hfo_input, "ops": [{"id": "OPS1", "electricity_mj": "4e7", "wtt_gco2eq_per_mj": "0"}]})
    assert with_ops.energy_total.value == base.energy_total.value + D("4e7")
    assert with_ops.ghg_intensity.value < base.ghg_intensity.value


def _e_methanol(year: int, reward: bool = True) -> dict:
    return make_input(
        [
            {"id": "HFO", "pathway": "HFO"},
            {"id": "eMeOH", "pathway": "E_METHANOL", "apply_rfnbo_reward": reward,
             "certified": {"wtt_gco2eq_per_mj": "5", "certificate_ref": "ISCC-123"}},
        ],
        [
            {"fuel_id": "HFO", "consumer_id": "ME1", "mass_t": "9000"},
            {"fuel_id": "eMeOH", "consumer_id": "ME1", "mass_t": "1000"},
        ],
        year=year,
    )


def test_rfnbo_reward_only_until_2033() -> None:
    rewarded = assess(_e_methanol(2025))
    not_rewarded = assess(_e_methanol(2025, reward=False))
    after = assess(_e_methanol(2034))
    assert rewarded.trace["fuel[eMeOH].rwd"].value == 2
    assert after.trace["fuel[eMeOH].rwd"].value == 1
    assert rewarded.ghg_intensity.value < not_rewarded.ghg_intensity.value
    # RWD changes the Eq. (1) denominator but not the Annex IV energy.
    assert rewarded.energy_total.value == not_rewarded.energy_total.value


def test_e_methanol_tbm_resolved_from_rfnbo_class() -> None:
    r = assess(_e_methanol(2025))
    ch4 = r.trace["consumption[2].cf_ch4"]
    assert ch4.value == D("0.00005")
    assert "highest default value of the rfnbo class" in ch4.notes[0]


@pytest.mark.parametrize("p_wind, expected", [("40", "1"), ("50", "0.99"), ("120", "0.97"), ("200", "0.95")])
def test_wind_reward_bands(hfo_input, p_wind: str, expected: str) -> None:
    hfo_input["ship"]["wind_assist"] = {"p_wind_kw": p_wind, "p_prop_kw": "1000"}
    r = assess(hfo_input)
    assert r.f_wind.value == D(expected)
    assert r.ghg_intensity.value == D(expected) * (r.wtt.value + r.ttw.value)


# --- Annex II fallback rules ----------------------------------------------------


def test_tbm_uses_highest_value_in_class() -> None:
    r = assess(single_fuel("METHANOL_NG"))
    assert r.trace["consumption[1].cf_ch4"].value == D("0.00005")
    assert r.trace["consumption[1].cf_n2o"].value == D("0.00018")
    assert r.trace["consumption[1].cf_ch4"].notes


def test_missing_slip_needs_certified_value() -> None:
    with pytest.raises(FactorResolutionError, match="column 9"):
        assess(single_fuel("NH3_NG"))
    ok = make_input(
        [{"id": "NH3", "pathway": "NH3_NG"}],
        [{"fuel_id": "NH3", "consumer_id": "ME1", "mass_t": "100", "certified_ttw": {"c_slip_pct": "0"}}],
    )
    r = assess(ok)
    assert r.trace["consumption[1].c_slip_pct"].legal_ref == "Art. 10"


def test_biofuel_wtt_from_e_value() -> None:
    inp = make_input(
        [{"id": "bioMeOH", "pathway": "BIO_METHANOL",
          "certified": {"lcv_mj_per_g": "0.0199", "e_value_gco2eq_per_mj": "10"}}],
        [{"fuel_id": "bioMeOH", "consumer_id": "ME1", "mass_t": "100"}],
    )
    r = assess(inp)
    assert r.trace["fuel[bioMeOH].wtt"].value == D("10") - D("1.375") / D("0.0199")


def test_biofuel_without_certified_lcv_fails() -> None:
    with pytest.raises(FactorResolutionError, match="Directive"):
        assess(single_fuel("HVO"))


def test_boiler_falls_back_to_all_ice_row_with_note() -> None:
    r = assess(single_fuel("HFO", "BLR1"))
    assert any("ALL ICEs" in n for n in r.trace["consumption[1].cf_co2"].notes)


def test_lng_boiler_has_no_default() -> None:
    with pytest.raises(FactorResolutionError, match="BOILER"):
        assess(single_fuel("LNG", "BLR1"))


# --- RFNBO subtarget (Art. 5(3), Annex IV) ----------------------------------------


def test_rfnbo_subtarget_balance_and_penalty() -> None:
    inp = _e_methanol(2034)
    inp.update(rfnbo_subtarget_applies=True, rfnbo_price_difference_eur_per_t="1000")
    r = assess(inp)
    fuels = r.trace["energy.fuels_mj"].value
    rfnbo = r.trace["energy.rfnbo_mj"].value
    assert r.rfnbo_compliance_balance.value == D("0.02") * fuels - rfnbo
    # 1000 t e-methanol out of 10 000 t is well above 2 % of energy: no shortfall.
    assert r.rfnbo_compliance_balance.value < 0
    assert r.rfnbo_penalty_eur.value == 0


# --- Trace and serialisation ---------------------------------------------------------


def test_trace_is_a_closed_dag(hfo_input) -> None:
    r = assess(hfo_input)
    seen: set[str] = set()
    for step in r.trace:
        assert all(d in seen for d in step.depends_on), step.id
        assert set(step.inputs) == set(step.depends_on)
        seen.add(step.id)
    lineage = {s.id for s in r.trace.lineage("penalty.eur")}
    assert {"consumption[1].mass_t", "fuel[HFO].lcv", "target.ghg_intensity"} <= lineage


def test_explain_mentions_legal_basis(hfo_input) -> None:
    text = assess(hfo_input).explain()
    assert "Annex IV, Part B(a)" in text
    assert "Annex I, Eq. (1)" in text
    assert "Art. 4(2)" in text


def test_json_round_trip(hfo_input) -> None:
    r = assess(hfo_input)
    again = ComplianceResult.model_validate_json(r.model_dump_json())
    assert again.penalty_eur == r.penalty_eur
    assert again.trace.steps.keys() == r.trace.steps.keys()


def test_summary_is_flat_and_rounded(hfo_input) -> None:
    s = assess(hfo_input).summary()
    assert s["target_ghg_intensity"]["value"] == "89.34"
    assert s["compliant"] is False
    assert s["penalty"]["unit"] == "EUR"
