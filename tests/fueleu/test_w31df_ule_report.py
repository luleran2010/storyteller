"""Regression test built on the synthetic W31DF ULE engineering report (tests/fixtures/w31df_ule_report.json)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[0] / "examples"))
import w31df_ule_report as ex  # noqa: E402

D = Decimal
A, B, C = ex.SCENARIOS


@pytest.fixture(scope="module")
def out():
    return ex.run_all()


def test_report_figures_are_internally_consistent(out) -> None:
    checks = [s for s in out["engine_trace"] if s.id.startswith("check.")]
    assert len(checks) == 16
    assert all(abs(s.value) < D("0.5") for s in checks), [(s.id, s.value) for s in checks if abs(s.value) >= D("0.5")]


def test_derived_fuel_and_slip(out) -> None:
    assert abs(out["fuel"].lng.value - D("2667.56")) < D("0.01")
    assert out["slip50"].value == D("1.364")
    assert out["slip_w"].value == D("1.829")


@pytest.mark.parametrize("scenario, ghgie", [(A, "89.22"), (B, "87.27"), (C, "81.44")])
def test_ghg_intensity_by_scenario(out, scenario: str, ghgie: str) -> None:
    assert abs(out["results"][(scenario, 2026)].ghg_intensity.value - D(ghgie)) < D("0.01")


def test_compliance_pattern(out) -> None:
    r = out["results"]
    assert all(r[(s, 2026)].compliant for s in (A, B, C))
    assert [r[(s, 2030)].compliant for s in (A, B, C)] == [False, False, True]
    assert not any(r[(s, 2035)].compliant for s in (A, B, C))


def test_vessel_methane_claim_matches_cycle_weighted_index(out) -> None:
    a = ex.methane_slip_t(out["results"][(A, 2026)])
    weighted = ex.methane_slip_t(out["weighted_B"])
    at_50 = ex.methane_slip_t(out["results"][(B, 2026)])
    stated = D(out["report"]["gas_mode_emission_index"]["vessel_ch4_1_of_4_ule"]) / 100 - 1  # -10 %
    assert abs((weighted / a - 1) - stated) < D("0.005")
    assert abs((at_50 / a - 1) - D("-0.14")) < D("0.001")


def test_report_provenance_reaches_the_fueleu_trace(out) -> None:
    r = out["results"][(B, 2030)]
    slip = r.trace["consumption[ME1-LNG].c_slip_pct"]
    assert slip.legal_ref == "Art. 10" and "ENG-31DF-ULE-2026-11 §3" in slip.source
    assert r.trace["consumption[ME2-LNG].c_slip_pct"].legal_ref == "Annex II, col. 9"
    assert "assumptions A1-A5" in r.trace["consumption[ME1-LNG].mass_t"].source
    assert out["engine_trace"]["report.bsec_kj_per_kwh"].source == "ENG-31DF-ULE-2026-11 §2.1"


def test_report_trace_joins_the_fueleu_trace(out) -> None:
    r = out["results"][(B, 2030)]
    merged = ex.with_report(r, out["engine_trace"], out["slip50"])
    assert len(merged.trace) == len(r.trace) + len(out["engine_trace"])
    feeds_penalty = {s.id for s in merged.trace.lineage("penalty.eur") if s.id.startswith("report.")}
    assert feeds_penalty == {"report.cyl_output_kw[750]", "report.bsec_kj_per_kwh", "report.ch4_index[ch4_at_50pct_load]"}
    assert merged.trace["consumption[ME1-LNG].c_slip_pct"].depends_on == ("engine.ule_c_slip_pct[ch4_at_50pct_load]",)
    assert merged.trace["consumption[ME3-MGO].mass_t"].depends_on == ("fuel.mgo_t",)
    assert merged.trace["consumption[ME2-LNG].c_slip_pct"].depends_on == ()  # standard engine: Annex II default
    assert merged.penalty_eur == r.penalty_eur  # joining changes the picture, not the numbers
