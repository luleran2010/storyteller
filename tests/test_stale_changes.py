"""Why a trace is stale: the inputs that changed since it ran, with the value it used and the value now, per trace and
summed up for a project (the project page banner)."""

from __future__ import annotations

import json

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
KEY = "assumption.container.hours"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wst")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    assert c.post("/api/auth/login", json={"user": "anna", "password": "demo"}).status_code == 200
    return c


def run(client, project: str | None = None) -> str:
    r = client.post("/api/calc/run", json={"module": "cat11_use_phase", "params": {"product": "W-38",
                                                                                  "segment": "container"},
                                           "project": project})
    assert r.status_code == 200, r.text
    return r.json()["trace_id"]


def test_inputs_keep_their_value_and_a_stale_trace_says_what_changed(client) -> None:
    tid = run(client)
    before = client.get(f"/api/facts/{KEY}").json()
    row = next(i for i in client.ws.traces.inputs_of(tid) if i["fact_key"] == KEY)
    assert (row["value"], row["unit"], json.loads(row["sources_json"])) == (
        str(before["value"]), before["unit"], sorted({e["source"] for e in before["evidence"]}))
    assert client.get(f"/api/calcs/{tid}").json()["changed_inputs"] == []          # current: nothing to say

    new = str(int(before["value"]) + 100)
    client.post(f"/api/facts/{KEY}/override", json={"value": new, "unit": before["unit"], "reason": "corrected"})
    d = client.get(f"/api/calcs/{tid}").json()
    assert d["status"] == "stale"
    [c] = d["changed_inputs"]
    assert (c["fact_key"], c["what"], c["before"]["value"], c["now"]["value"]) == (KEY, "value", str(before["value"]),
                                                                                    new)
    assert c["before_recorded"] and c["used"] and c["step"] and "hours" in c["label"]

    s = client.get("/api/calcs/stale-summary").json()
    [g] = [g for g in s["changes"] if g["fact_key"] == KEY]
    assert (g["scope"], g["traces"], g["used"]) == ("company", 1, 1)

    # undoing the change: the trace is still stale but no input differs; recompute marks it current
    client.request("DELETE", f"/api/facts/{KEY}/override", json={"reason": "back"})
    d = client.get(f"/api/calcs/{tid}").json()
    assert d["status"] == "stale" and d["changed_inputs"] == []
    assert client.get("/api/calcs/stale-summary").json()["unchanged"] >= 1
    client.post("/api/calcs/recompute", json={"trace_ids": [tid]})
    assert client.get(f"/api/calcs/{tid}").json()["status"] == "current"


def test_a_project_summary_tells_project_assumptions_from_company_values(client) -> None:
    company, project = run(client), run(client, "T1")
    before = client.get(f"/api/facts/{KEY}").json()
    client.post(f"/api/facts/{KEY}/override", json={"value": "5000", "reason": "tender value", "project": "T1"})
    s = client.get("/api/calcs/stale-summary", params={"project": "T1"}).json()
    [g] = [g for g in s["changes"] if g["fact_key"] == KEY]
    assert (g["scope"], g["now"]["project"], g["now"]["value"]) == ("project", "T1", "5000")
    assert s["company_stale"] == 0 and client.get(f"/api/calcs/{company}").json()["status"] == "current"
    client.request("DELETE", f"/api/facts/{KEY}/override", json={"reason": "done", "project": "T1"})
    client.post("/api/calcs/recompute", json={"trace_ids": [project]})

    # a company value change reaches the project's traces and the company's: the summary counts both
    client.post(f"/api/facts/{KEY}/override", json={"value": str(int(before["value"]) + 50), "unit": before["unit"],
                                                    "reason": "corrected"})
    s = client.get("/api/calcs/stale-summary", params={"project": "T1"}).json()
    [g] = [g for g in s["changes"] if g["fact_key"] == KEY]
    assert g["scope"] == "company" and s["company_stale"] >= 1
    client.request("DELETE", f"/api/facts/{KEY}/override", json={"reason": "back"})


def test_a_trace_stored_before_inputs_kept_their_value_reads_it_from_its_step(client) -> None:
    ws = client.ws
    tid = run(client)
    with ws.store:          # as stored by the first release (only the hash), and the value changed at its source
        ws.store.execute("UPDATE calc_inputs SET value=NULL, unit=NULL, sources_json=NULL WHERE trace_id=?", (tid,))
        ws.store.execute("UPDATE calc_inputs SET value_hash='older' WHERE trace_id=? AND fact_key=?", (tid, KEY))
        ws.store.execute("UPDATE calc_results SET status='stale' WHERE trace_id=?", (tid,))
    [c] = client.get(f"/api/calcs/{tid}").json()["changed_inputs"]
    step = ws.traces.load(tid)[c["step"]]
    assert (c["step"], c["before_recorded"], c["before"]["value"]) == ("hours", True, str(step.value))

    # after an override the input's location is the manual value: the document's steps are told apart by name
    before = client.get(f"/api/facts/{KEY}").json()
    new = str(int(before["value"]) + 10)
    client.post(f"/api/facts/{KEY}/override", json={"value": new, "unit": before["unit"], "reason": "corrected"})
    [c] = client.get(f"/api/calcs/{tid}").json()["changed_inputs"]
    assert (c["step"], c["before"]["value"], c["now"]["value"], c["what"]) == ("hours", str(step.value), new, "value")
    client.request("DELETE", f"/api/facts/{KEY}/override", json={"reason": "back"})


def test_a_recomputed_trace_is_replaced_and_no_longer_counted_as_stale(client) -> None:
    ws = client.ws
    tid = run(client, "T1")
    before = client.get(f"/api/facts/{KEY}").json()
    client.post(f"/api/facts/{KEY}/override", json={"value": "5100", "reason": "tender value", "project": "T1"})
    assert tid in [r["trace_id"] for r in ws.traces.list(status="stale", project="T1", superseded=False)]
    rec = client.post("/api/calcs/recompute", json={"project": "T1"}).json()
    new = next(d["new"] for d in rec["recomputed"] if d["old"] == tid)
    old = client.get(f"/api/calcs/{tid}").json()
    assert (old["status"], old["superseded_by"]) == ("stale", new)              # kept for comparison and citations
    assert client.get("/api/overview", params={"project": "T1"}).json()["stale_traces"] == 0
    assert client.get("/api/calcs/stale-summary", params={"project": "T1"}).json()["stale"] == 0
    assert client.post("/api/calcs/recompute", json={"project": "T1"}).json()["recomputed"] == []

    # back to the company value: the new trace goes stale and recomputing returns to the original, current again
    client.request("DELETE", f"/api/facts/{KEY}/override", json={"reason": "done", "project": "T1"})
    rec = client.post("/api/calcs/recompute", json={"project": "T1"}).json()
    assert {"old": new, "new": tid} in rec["recomputed"]
    o, n = client.get(f"/api/calcs/{tid}").json(), client.get(f"/api/calcs/{new}").json()
    assert (o["status"], o["superseded_by"], n["status"], n["superseded_by"]) == ("current", None, "stale", tid)
    assert before["value"] == client.get(f"/api/facts/{KEY}").json()["value"]
