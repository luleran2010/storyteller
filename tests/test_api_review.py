"""Review endpoints for the data-issues screen (frontend plan 3.3, F3): overrides with reasons, stale propagation,
recompute, issue resolution and the audit log."""

from __future__ import annotations

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    ws.w38 = ws.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def test_issues_carry_impact_and_affected_traces(client) -> None:
    login(client, "anna")
    issues = client.get("/api/issues").json()
    assert issues and all("impact" in i and "dependent_traces" in i for i in issues)
    detail = client.get(f"/api/issues/{issues[0]['id']}").json()
    assert "affected_traces" in detail


def test_override_marks_dependents_stale_and_recompute_refreshes(client) -> None:
    ws = client.ws
    login(client, "anna")
    tid = ws.w38.trace_id
    key = "assumption.container.hours"
    assert any(i["fact_key"] == key for i in ws.traces.inputs_of(tid))
    before = client.get(f"/api/facts/{key}").json()

    assert client.post(f"/api/facts/{key}/override", json={"value": "6100", "reason": ""}).status_code == 422
    # an implausible manual value would silently lose to the sources: refused with the diagnosis
    r = client.post(f"/api/facts/{key}/override", json={"value": "60001", "reason": "typo"})
    assert r.status_code == 422 and "implausible" in r.json()["detail"]
    r = client.post(f"/api/facts/{key}/override", json={"value": str(int(before["value"]) + 100), "unit": before["unit"],
                                                      "reason": "supplier confirmed the corrected value"})
    assert r.status_code == 200, r.text
    assert tid in r.json()["stale"]
    assert client.get(f"/api/calcs/{tid}").json()["status"] == "stale"
    log = client.get("/api/audit", params={"type": "fact."}).json()
    assert log[0]["action"] == "fact.override" and log[0]["details"]["reason"] == "supplier confirmed the corrected value"

    rec = client.post("/api/calcs/recompute", json={"trace_ids": [tid]}).json()
    new = rec["recomputed"][0]["new"]
    assert new != tid and client.get(f"/api/calcs/{new}").json()["status"] == "current"

    # removing the override makes the new trace stale; recomputing reuses the original trace, current again
    r = client.request("DELETE", f"/api/facts/{key}/override", json={"reason": "back to the source value"})
    assert r.status_code == 200 and new in r.json()["stale"]
    rec = client.post("/api/calcs/recompute", json={"trace_ids": [new]}).json()
    assert rec["recomputed"][0]["new"] == tid
    assert client.get(f"/api/calcs/{tid}").json()["status"] == "current"


def test_permissions_for_overrides(client) -> None:
    key = "assumption.container.hours"
    login(client, "sara")     # sales: no overrides, also not with a project (projects hold no values of their own)
    assert client.post(f"/api/facts/{key}/override", json={"value": "5000", "reason": "x"}).status_code == 403
    assert client.post(f"/api/facts/{key}/override",
                       json={"value": "5000", "reason": "x", "project": "T1"}).status_code == 403
    login(client, "aud")
    assert client.post("/api/calcs/recompute", json={}).status_code == 403


def test_facts_list_has_values_sources_and_project_members(client) -> None:
    login(client, "anna")
    rows = client.get("/api/facts").json()
    assert len(rows) == len(client.ws.facts.find_keys())
    by = {r["key"]: r for r in rows}
    r = by["assumption.container.hours"]
    assert r["value"] == client.get("/api/facts/assumption.container.hours").json()["value"]
    assert r["source"] and r["label"] != r["key"] and r["category"] == "assumption" and "project" not in r
    w38 = client.get("/api/facts", params={"entity": "W-38"}).json()
    assert w38 and all(f["entity_id"] == "W-38" for f in w38)
    assert client.get("/api/facts", params={"project": "NOPE"}).status_code == 404
    # a project lists its member facts, with the company values
    company = {f["key"]: f["value"] for f in rows}
    ar = client.get("/api/facts", params={"project": "AR2025"}).json()
    assert ar and len(ar) < len(rows) and all(f["value"] == company[f["key"]] and "AR2025" in f["projects"] for f in ar)


def test_resolve_issue_and_export_audit(client) -> None:
    login(client, "henrik")
    iid = client.get("/api/issues").json()[-1]["id"]
    assert client.post(f"/api/issues/{iid}/resolve", json={"resolution": ""}).status_code == 422
    r = client.post(f"/api/issues/{iid}/resolve", json={"resolution": "acknowledged, explained in the report"})
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    csv = client.get("/api/audit/export", params={"type": "issue."})
    assert csv.headers["content-type"].startswith("text/csv")
    assert "issue.resolve" in csv.text and "acknowledged, explained in the report" in csv.text


def test_narrative_list_has_flag_counts_and_outdated(client) -> None:
    login(client, "anna")
    nid = client.post("/api/narratives", json={"request": "Scope 1 paragraph", "audience": "report"}).json()["id"]
    row = next(n for n in client.get("/api/narratives").json() if n["id"] == nid)
    assert row["flags_open"] == 0 and row["flags_overridden"] == 0 and row["outdated"] is False
    assert client.get(f"/api/narratives/{nid}").json()["outdated"] == []


def test_member_add_and_remove_are_audited_and_removal_sticks(client) -> None:
    login(client, "sara")
    doc = client.get("/api/documents").json()[0]["id"]
    assert client.post("/api/projects/T1/members", json={"kind": "document", "object_id": doc, "reason": ""}).status_code == 422
    assert client.post("/api/projects/T1/members", json={"kind": "document", "object_id": doc, "reason": "tender input"}).status_code == 200
    assert doc in [d["id"] for d in client.get("/api/documents", params={"project": "T1"}).json()]
    r = client.request("DELETE", f"/api/projects/T1/members/document/{doc}", json={"reason": "not relevant"})
    assert r.status_code == 200
    assert doc not in [d["id"] for d in client.get("/api/documents", params={"project": "T1"}).json()]
    actions = [e["action"] for e in client.get("/api/audit", params={"project": "T1"}).json()]
    assert "project.member_added" in actions and "project.member_removed" in actions
    login(client, "aud")
    assert client.post("/api/projects/T1/members", json={"kind": "document", "object_id": doc, "reason": "x"}).status_code == 403
