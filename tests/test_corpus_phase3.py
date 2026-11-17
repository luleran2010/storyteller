"""Phase 3 acceptance on the real corpus in a temporary workspace (fake embeddings, no LLM)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal as D

import pytest

from storyteller.guard import is_forbidden, watch_opens
from storyteller.llm import FakeLLM
from storyteller.orchestrator.tools import SqlQueryArgs, sql_query
from storyteller.projects.index import projects_of
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]

V3 = "sustainability/methodology_note_cat11_v3.md"
FAT_W38 = "rnd/FAT_report_W-38.md"
SEGMENTS = {"Merchant - Container": "container", "Cruise & Ferry": "cruise", "Energy - Baseload": "power_plant"}
NOTE_RESULTS = {"W-14": 602731, "W-20": 2130853, "W-26": 5445131, "W-31": 4845019, "W-32DF": 14394374,
                "W-34DF": 10640167, "W-38": 3905913, "W-46F": 8073363, "W-50DF": 10042439, "W-25SG": 6419835}


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws")})
    w = Workspace(settings=s, llm=FakeLLM())
    with watch_opens() as opened:
        w.ingest()
        w.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    w.opened = opened
    return w


def test_pipeline_reads_no_forbidden_path(ws) -> None:
    assert not [p for p in ws.opened if is_forbidden(p)]


def test_q06_trace_value_and_evidence(ws) -> None:
    r = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    assert r.reused
    assert abs(r.headline["co2e_total"].value - D(506950)) / D(506950) < D("0.03")
    cited = {e.source for e in r.trace.citations("co2e_total")}
    assert {V3, FAT_W38} <= cited
    assert r.trace.qualifiers.method == "cat11_use_phase v3" and r.trace.qualifiers.project is None
    load = r.trace["avg_load"]
    assert load.alternatives and load.alternatives[0].evidence.status == "superseded"   # v2's 70%


def test_cat11_reproduces_the_notes_product_table(ws) -> None:
    totals: dict[str, D] = {}
    for row in ws.store.execute("SELECT * FROM deliveries"):
        res = ws.runner.run("cat11_use_phase", {"product": row["product"], "segment": SEGMENTS[row["segment"]],
                                                "units": row["units_delivered_2025"]})
        totals[row["product"]] = totals.get(row["product"], D(0)) + res.headline["co2e_total"].value
    for product, stated in NOTE_RESULTS.items():
        assert abs(totals[product] - stated) <= 1, (product, totals[product], stated)


def test_q13_scope12_from_facility_files(ws) -> None:
    r = ws.runner.run("scope12_operations", {})
    s1, s2 = r.headline["scope1_total"].value, r.headline["scope2_total"].value
    assert abs(s1 - 18594) / 18594 < D("0.03") and abs(s2 - 8379) / 8379 < D("0.03")
    sources = {e.source for step in r.headline.values() for e in r.trace.citations(step.id)}
    assert sum(src.startswith("facilities/energy_F") for src in sources) == 6


def test_q12_completeness(ws) -> None:
    rep = ws.store.execute("SELECT * FROM completeness WHERE entity_id='V20'").fetchone()
    assert rep["present"] == 9 and rep["missing_json"] == '["2025-05", "2025-06", "2025-07"]'
    f = ws.facts.get("vessel.V20.telemetry_months")
    assert f.value == 9 and "missing 2025-05, 2025-06, 2025-07" in f.evidence[0].quote


def test_trace_storage_index_and_derived_membership(ws) -> None:
    r = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    row = ws.traces.get_row(r.trace_id)
    assert row["project_id"] is None and row["scenario"] == "reported" and row["headline_value"].startswith("506950")
    assert ws.traces.load(r.trace_id) == r.trace
    assert r.trace_id in {x["trace_id"] for x in ws.traces.reported("cat11_use_phase")}
    assert "AR2025" in projects_of(ws.catalog, "trace", r.trace_id)


def test_changed_fact_marks_dependent_traces_stale(ws) -> None:
    r = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "cruise"})
    with ws.catalog:
        ws.catalog.execute("UPDATE facts SET value='5600' WHERE key='assumption.cruise.hours' AND doc_id=?", (V3,))
    ws.__dict__.pop("facts", None)
    ws.__dict__.pop("runner", None)
    stale = ws.traces.mark_stale(ws.runner.current_hash)
    assert r.trace_id in stale
    q06 = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    assert q06.trace_id not in stale and q06.reused
    new = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "cruise"})
    assert new.trace_id != r.trace_id and not new.reused
    assert ws.traces.get_row(r.trace_id)["status"] == "stale"      # the old trace is kept for comparison


def test_sql_tool_is_read_only(ws) -> None:
    ok = sql_query(ws, SqlQueryArgs(query="SELECT month, source_file FROM telemetry WHERE entity_id='V20'"))
    assert ok.ok and ok.sources == ["fleet/telemetry/V20_Riga_Courier_2025.csv"] and len(ok.data) == 9
    bare = sql_query(ws, SqlQueryArgs(query="SELECT month FROM telemetry WHERE entity_id='V20'"))
    assert bare.ok and not bare.sources and "add it to the SELECT" in bare.text
    for bad in ("DELETE FROM telemetry", "SELECT * FROM telemetry; DROP TABLE telemetry",
                "SELECT * FROM sqlite_master", "SELECT * FROM calc_inputs"):
        assert not sql_query(ws, SqlQueryArgs(query=bad)).ok, bad
    assert ws.store.execute("SELECT count(*) FROM telemetry").fetchone()[0] > 0


def test_planner_keeps_only_plan_parts_that_fit_the_route(ws) -> None:
    from storyteller.orchestrator.planner import make_plan

    junk = ('{"route": "lookup", "calculations": [{"module": "scope12_operations"}], '
            '"coverage": [{"entity": "V20", "series": "telemetry"}]}')
    calc = '{"route": "calculate", "calculations": [{"module": "cat11_use_phase", "product": "W-38", ' \
           '"segment": "container", "scenario": null}], "coverage": [{"entity": "V20"}]}'
    ws._llm = FakeLLM([junk, calc, '{"route": "teleport"}', '{"route": "nope"}'])
    p = make_plan(ws, "What load is assumed?", [])
    assert (p.route, p.calculations, p.coverage) == ("lookup", [], [])
    p = make_plan(ws, "Estimate W-38 lifetime CO2 on a container vessel", ["W-38", "container"])
    assert p.calculations == [{"module": "cat11_use_phase", "product": "W-38", "segment": "container"}]
    assert p.coverage == []
    # an entity parameter the question does not name is dropped rather than trusted
    ws._llm = FakeLLM([calc])
    p = make_plan(ws, "Estimate W-38 lifetime CO2", ["W-38"])
    assert p.calculations == [{"module": "cat11_use_phase", "product": "W-38"}]
    ws._llm = FakeLLM([('{"route": "calculate", "calculations": [{"module": "scope12_operations", '
                       '"sites": ["F1", "F2", "F3"]}]}'), '{"route": "teleport"}', '{"route": "nope"}'])
    p = make_plan(ws, "What are the 2025 Scope 1 and 2 emissions?", [])
    assert p.calculations == [{"module": "scope12_operations"}]   # all sites, not a model-chosen subset
    p = make_plan(ws, "x", [])                         # invalid twice -> safe fallback, error recorded
    assert p.route == "lookup" and p.error
    ws._llm = FakeLLM()


def test_store_registry_has_units(ws) -> None:
    row = ws.store.execute("SELECT * FROM store_tables WHERE name='testbed_data'").fetchone()
    assert '"sfoc_g_kwh": "g/kWh"' in row["units_json"]
    # test-bench exports without conditions show up as NULL fuel/standard
    nulls = ws.store.execute("SELECT DISTINCT entity_id FROM testbed_data WHERE fuel IS NULL").fetchall()
    assert {"W-14", "W-31"} <= {r[0] for r in nulls}
    assert isinstance(ws.store, sqlite3.Connection)
