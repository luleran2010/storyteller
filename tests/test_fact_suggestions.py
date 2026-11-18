"""Fact suggestions (document page "Find facts"): the model proposes figures, code keeps verified ones, a person
accepts each as a fact, turns it into a rule for the document type, or rejects it (reason, audit)."""

from __future__ import annotations

import json
import shutil

import pytest

from storyteller.facts.labels import fact_label
from storyteller.llm import FakeLLM
from storyteller.profile import load_profile
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
DOC = "fleet/service_reports/V15_service_report_2025.md"


def item(entity, attribute, label, value, unit, quote):
    return {"entity": entity, "attribute": attribute, "label": label, "value": value, "unit": unit, "quote": quote}


FOUND = json.dumps({"items": [
    item("V15", "running_hours", "2025 running hours", 5677, "h", "| 2025 Running Hours | 5,677 h |"),
    item("V15", "engine_hours", "total engine hours", 33030, "h", "| Total Engine Hours | 33,030 h |"),
    item("V15", "avg_load", "average engine load", 59.8, "%", "| Average Engine Load (2025) | 59.8% |"),  # a fact
    item("V15", "visits", "service visits", 4, "", "The vessel had four service visits."),     # quote not in doc
    item("V15", "rated_power", "rated power", 9999, "kW", "| Total Engine Hours | 33,030 h |"),  # value not in quote
    item("V01", "engine_hours", "total engine hours", 33030, "h", "| Total Engine Hours | 33,030 h |"),  # other entity
    item("V15", "Engine Hours", "total engine hours", 33030, "h", "| Total Engine Hours | 33,030 h |"),  # bad name
]})


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    profile = tmp_path_factory.mktemp("profile") / "wartsilli"
    shutil.copytree(SETTINGS.workspace().profile, profile)       # "make it a rule" writes into the profile
    (profile / "learned_attributes.yaml").unlink(missing_ok=True)  # start without what the app learned so far
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wsf"),
                                                             "profile": profile})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def decide(c, sid: int, decision: str, reason: str = "checked against the table"):
    return c.post(f"/api/fact-suggestions/{sid}/{decision}", json={"reason": reason})


def test_find_keeps_only_verified_new_figures(client) -> None:
    login(client, "anna")
    client.ws._llm = FakeLLM([FOUND])
    found = client.post("/api/fact-suggestions", json={"doc_id": DOC}).json()
    assert [(s["key"], s["value"], s["unit"]) for s in found] == [
        ("vessel.V15.running_hours", "5677", "h"), ("vessel.V15.engine_hours", "33030", "h")]
    assert found[0]["locator"] == "Visit summary, line 19" and found[0]["status"] == "open"
    prompt = client.ws.llm.calls[0][-1]["content"]
    assert "- V15 (vessel): Lofoten Mist" in prompt and "- vessel.avg_load" in prompt
    assert client.get("/api/fact-suggestions", params={"doc": DOC}).json() == found
    login(client, "sara")                                   # sales may not change values
    assert client.post("/api/fact-suggestions", json={"doc_id": DOC}).status_code == 403
    login(client, "anna")


def test_accepting_makes_a_confirmed_fact_that_survives_reingest(client) -> None:
    ws = client.ws
    s = next(x for x in client.get("/api/fact-suggestions", params={"doc": DOC}).json()
             if x["key"].endswith("running_hours"))
    assert decide(client, s["id"], "accept", " ").status_code == 422          # a reason is required
    r = decide(client, s["id"], "accept").json()
    assert r["suggestion"]["status"] == "accepted" and r["facts_added"] == 1
    facts = client.get(f"/api/documents/{DOC}").json()["facts"]
    assert {"key": "vessel.V15.running_hours", "value": "5677", "unit": "h",
            "locator": "Visit summary, line 19"} in facts
    resolved = ws.facts.get("vessel.V15.running_hours")
    assert resolved.winner.extracted_by == "confirmed" and resolved.winner.doc_id == DOC
    assert fact_label("vessel.V15.running_hours", ws.profile.root) == "V15 2025 running hours"
    assert decide(client, s["id"], "reject").status_code == 409              # already decided
    entry = next(a for a in client.get("/api/audit").json() if a["action"] == "fact.suggestion_accepted")
    assert entry["details"]["reason"] == "checked against the table" and entry["details"]["document"] == DOC

    ws.ingest()
    assert ws.facts.get("vessel.V15.running_hours").winner.extracted_by == "confirmed"


def test_a_rule_reads_the_attribute_from_every_document_of_the_type(client) -> None:
    ws = client.ws
    s = next(x for x in client.get("/api/fact-suggestions", params={"doc": DOC}).json()
             if x["key"].endswith("engine_hours"))
    assert decide(client, s["id"], "rule").status_code == 403                # analysts may not change the profile
    login(client, "henrik")
    n_docs = ws.catalog.execute("SELECT COUNT(*) FROM documents WHERE doc_type='service_report'").fetchone()[0]
    reply = json.dumps({"items": [{"attribute": "engine_hours", "entity": "V15", "value": 33030, "unit": "h",
                                   "quote": "| Total Engine Hours | 33,030 h |"}]})
    ws._llm = FakeLLM([reply] * n_docs)     # one call per service report; only the V15 report has this quote
    r = decide(client, s["id"], "rule").json()
    assert r["suggestion"]["status"] == "rule" and r["facts_added"] == 1
    assert ws.facts.get("vessel.V15.engine_hours").winner.extracted_by == "llm"

    learned = load_profile(ws.profile.root).doc_type("service_report").llm_extract
    assert learned["entity"] == "doc_entity"
    assert learned["attributes"] == [{"attribute": "vessel.{entity}.engine_hours", "label": "total engine hours",
                                      "unit": "h"}]
    text = (ws.profile.root / "learned_attributes.yaml").read_text(encoding="utf-8")
    assert "added_by: henrik" in text and "reason: checked against the table" in text
    assert next(a for a in client.get("/api/audit").json() if a["action"] == "fact.rule_added")["object_id"] == \
        "service_report"
    login(client, "anna")


def test_reject_needs_no_reason_and_hides_the_figure_next_time(client) -> None:
    ws = client.ws
    ws._llm = FakeLLM([json.dumps({"items": [item("V15", "running_hours_ytd", "running hours so far in 2025", 5677,
                                                  "h", "| 2025 Running Hours (YTD) | 5,677 h |")]})])
    [s] = client.post("/api/fact-suggestions", json={"doc_id": DOC}).json()[:1]
    assert decide(client, s["id"], "reject", "").json()["suggestion"]["status"] == "rejected"
    ws._llm = FakeLLM([json.dumps({"items": [item("V15", "running_hours_ytd", "x", 5677, "h",
                                                  "| 2025 Running Hours (YTD) | 5,677 h |")]})])
    again = client.post("/api/fact-suggestions", json={"doc_id": DOC}).json()
    assert not [x for x in again if x["status"] == "open"]        # a decided figure is not proposed again


def test_confirmed_facts_are_dropped_when_the_document_no_longer_has_the_quote(client) -> None:
    from storyteller.facts.suggest import revalidate_confirmed

    con = client.ws.catalog
    with con:
        assert revalidate_confirmed(con, {DOC: "a rewritten report"}) == 1
    assert con.execute("SELECT COUNT(*) FROM facts WHERE extracted_by='confirmed'").fetchone()[0] == 0
    row = con.execute("SELECT * FROM audit WHERE action='fact.confirmed_dropped'").fetchone()
    assert row["actor"] == "system" and json.loads(row["details_json"])["document"] == DOC


def test_the_unit_falls_back_to_the_word_after_the_number() -> None:
    from storyteller.facts.suggest import unit_after

    assert unit_after("33030", "| Total Engine Hours | 33,030 h |") == "h"
    assert unit_after("59.8", "| Average Engine Load (2025) | 59.8% |") == "%"
    assert unit_after("172.4", "a consumption of 172.4 g/kWh at 85 % load") == "g/kWh"
    assert unit_after("2", "two engines, 2 of them dual-fuel") is None
    assert unit_after("5677", "5,677 h.") == "h"


def test_a_value_in_use_is_not_suggested_and_a_disagreeing_one_is_a_conflict_and_a_data_issue(client) -> None:
    ws = client.ws
    login(client, "anna")
    doc = "fleet/telemetry/V15_Lofoten_Mist_2025.csv"
    in_use = ws.facts.get("vessel.V15.avg_load")
    assert (f"{in_use.value.normalize():f}", ws.facts.tolerance("vessel.V15.avg_load")) == ("59.8", {"abs": 2})
    row = {m: next(line for line in ws.catalog.execute("SELECT text FROM documents WHERE id=?", (doc,)).fetchone()[0]
                   .splitlines() if f"| {m} |" in line) for m in ("2025-01", "2025-06")}
    ws._llm = FakeLLM([json.dumps({"items": [
        item("V15", "avg_load", "average engine load", 59.5, "%", row["2025-06"]),    # within 2 points of 59.8: agrees
        item("V15", "avg_load", "average engine load", 55.8, "%", row["2025-01"]),    # disagrees
    ]})])
    found = [s for s in client.post("/api/fact-suggestions", json={"doc_id": doc}).json() if s["status"] == "open"]
    [s] = found
    assert (s["value"], s["conflict"]["value"], s["conflict"]["unit"], s["conflict"]["manual"]) == ("55.8", "59.8", "%",
                                                                                                    False)
    assert s["conflict"]["source"].endswith(".csv") or s["conflict"]["source"].endswith(".md")
    assert client.get("/api/issues/conflict:vessel.V15.avg_load").status_code == 404     # nothing yet

    r = decide(client, s["id"], "accept", "the January figure is what the customer reports").json()
    assert r["suggestion"]["status"] == "accepted" and r["issues"] == ["conflict:vessel.V15.avg_load"]
    issue = client.get("/api/issues/conflict:vessel.V15.avg_load").json()
    assert issue["status"] == "open" and "55.8" in issue["summary"]
    entry = next(a for a in client.get("/api/audit").json() if a["action"] == "fact.suggestion_accepted")
    assert entry["details"]["conflicts_with"]["value"] == "59.8"
