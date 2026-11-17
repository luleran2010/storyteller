"""Phase 7 acceptance: the FuelEU balance of the six customer vessels with voyage reports.

Runs on the real corpus in a temporary workspace (fake embeddings, no LLM). The in-scope masses are checked
against ``truth/computed_totals.json`` — read here, offline, never by the runtime (rule 1).
"""

from __future__ import annotations

import json
from decimal import Decimal as D

import pytest

from storyteller.calc.modules.fueleu_vessel import FuelEUVessel
from storyteller.guard import is_forbidden, watch_opens
from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
CORPUS = SETTINGS.workspace().corpus_path
pytestmark = [pytest.mark.corpus, pytest.mark.skipif(not CORPUS.exists(), reason="wartsilli-corpus not found")]

VESSELS = ["V01", "V02", "V04", "V09", "V10", "V13"]
ENGINES = {"V01": "W-32DF", "V02": "W-32DF", "V04": "W-32DF", "V09": "W-34DF", "V10": "W-34DF", "V13": "W-50DF"}


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws")})
    w = Workspace(settings=s, llm=FakeLLM())
    with watch_opens() as opened:
        w.ingest()
        w.runs = {v: (w.runner.run("fueleu_vessel", {"vessel": v}),
                      w.runner.run("fueleu_vessel", {"vessel": v, "slip_source": "test_report"})) for v in VESSELS}
    w.opened = opened
    return w


@pytest.fixture(scope="module")
def truth():
    return json.loads((CORPUS.parent / "truth" / "computed_totals.json").read_text(encoding="utf-8"))["fueleu_scope"]


def test_runtime_reads_no_forbidden_path(ws) -> None:
    assert not [p for p in ws.opened if is_forbidden(p)]


@pytest.mark.parametrize("vessel", VESSELS)
def test_in_scope_masses_match_truth(ws, truth, vessel) -> None:
    run, _ = ws.runs[vessel]
    t = run.trace
    assert run.params["engine"] == ENGINES[vessel]
    assert t["fuel[MGO].mass_g"].value / D(10**6) == pytest.approx(D(str(truth[vessel]["in_scope_mgo_t"])), abs=D("0.1"))
    assert t["fuel[LNG].mass_g"].value / D(10**6) == pytest.approx(D(str(truth[vessel]["in_scope_lng_t"])), abs=D("0.1"))
    assert t["fuel.in_scope_share_pct"].value == pytest.approx(D(str(truth[vessel]["in_scope_share_pct"])), abs=D("0.1"))
    # all fuel of the year is in the trace, including voyages outside Art. 2(1)
    total_mgo = sum(s.value for s in t if s.id.startswith("voyage.mgo_t@"))
    assert total_mgo == pytest.approx(D(str(truth[vessel]["fuel_mgo_t"])), abs=D("0.1"))


@pytest.mark.parametrize("vessel", VESSELS)
def test_balance_is_traceable_to_the_voyage_report(ws, vessel) -> None:
    run, _ = ws.runs[vessel]
    cb = run.headline["compliance_balance_t"]
    sources = {e.source for e in run.trace.citations(cb.id)}
    assert any(s.startswith("fleet/voyage_reports/") and vessel in s for s in sources)
    assert run.trace["reconciliation.mgo_t"].value == 0 and run.trace["reconciliation.lng_t"].value == 0
    assert "Annex II default" in " ".join(run.headline["ghg_intensity"].notes)
    assert run.trace.qualifiers.entity == vessel and run.trace.qualifiers.period == "2025"


@pytest.mark.parametrize("vessel", VESSELS)
def test_engine_link_from_fat_report(ws, vessel) -> None:
    official, what_if = ws.runs[vessel]
    t = what_if.trace
    slips = [s for s in t if s.id.startswith("consumption[LNG") and s.id.endswith(".c_slip_pct")]
    assert slips and all(s.value == t["engine.c_slip_pct"].value for s in slips)
    sources = {e.source for e in t.citations(what_if.headline["compliance_balance_t"].id)}
    assert any(s.startswith("rnd/FAT_report_") for s in sources)
    assert "Art. 10(5)" in " ".join(what_if.headline["ghg_intensity"].notes)
    # the FAT slip is below the Annex II default, so the what-if balance is better than the official one
    assert what_if.headline["compliance_balance_t"].value > official.headline["compliance_balance_t"].value


def test_v01_reference_values(ws) -> None:
    official, what_if = ws.runs["V01"]
    assert official.headline["ghg_intensity"].value == pytest.approx(D("90.0060"), abs=D("0.0001"))
    assert official.headline["penalty_eur"].value == pytest.approx(D(201977), abs=D(1))
    assert what_if.headline["penalty_eur"].value == 0


def test_rerun_reuses_the_stored_trace(ws) -> None:
    again = ws.runner.run("fueleu_vessel", {"vessel": "V01"})
    assert again.reused and again.trace_id == ws.runs["V01"][0].trace_id


def test_telemetry_gap_is_noted() -> None:
    inputs = {"mgo_t": {"intra-EU": 100}, "lng_t": {"intra-EU": 80}, "telemetry_mgo_t": 75, "telemetry_lng_t": 60,
              "telemetry_months": 9}
    result = FuelEUVessel().compute(inputs, {"vessel": "V03"})
    t = result.trace
    assert "only 9 of 12 months" in " ".join(t["telemetry.months"].notes)
    assert t["reconciliation.mgo_t"].value == 25
    assert "differ by 25" in " ".join(t["reconciliation.mgo_t"].notes)
