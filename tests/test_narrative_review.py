"""Review and approve (plan 3.5 step 4): the writer submits a draft, the approver approves it through the soft gate
or requests changes with a reason; the writer reworks and submits again. Each step is audited and in the thread."""

from __future__ import annotations

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
LOOKUP_PLAN = '{"route": "narrative", "calculations": [], "coverage": []}'
PLAN = '{"statements": [{"id": "p1", "kind": "value", "bindings": ["F1"], "intent": "the engine"}]}'
TEXT = "The W-32DF reaches {{F1}} on the test bed."


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wsr")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def drafted(client) -> str:
    ws = client.ws
    n = ws.narratives.create("W-32DF statement for NordShip", "customer", None, "anna", entities=["W-32DF"])
    ws._llm = FakeLLM([LOOKUP_PLAN, PLAN])
    ws.narratives.plan(n["id"])
    ws._llm = FakeLLM([TEXT, '{"items": []}', TEXT, '{"items": []}'])
    return ws.narratives.draft(n["id"])["id"]


def test_submit_request_changes_resubmit_and_approve(client) -> None:
    login(client, "anna")
    nid = drafted(client)
    assert client.post(f"/api/narratives/{nid}/request-changes", json={"reason": "x"}).status_code == 403
    login(client, "henrik")
    # a draft that was not submitted cannot be approved or sent back
    assert client.post(f"/api/narratives/{nid}/approve", json={}).status_code == 409
    assert client.post(f"/api/narratives/{nid}/request-changes", json={"reason": "x"}).status_code == 409

    login(client, "anna")
    n = client.post(f"/api/narratives/{nid}/submit", json={"reason": "ready for the NordShip call"}).json()
    assert (n["status"], n["submitted_by"]) == ("in_review", "anna")
    assert n["comments"][-1] == {**n["comments"][-1], "kind": "submitted", "text": "ready for the NordShip call"}
    assert client.post(f"/api/narratives/{nid}/submit", json={}).status_code == 409          # already in review

    login(client, "henrik")
    assert client.post(f"/api/narratives/{nid}/request-changes", json={"reason": " "}).status_code == 422
    n = client.post(f"/api/narratives/{nid}/request-changes", json={"reason": "name the test-bed standard"}).json()
    assert n["status"] == "changes_requested"
    assert (n["comments"][-1]["kind"], n["comments"][-1]["user"]) == ("changes_requested", "henrik")
    assert client.post(f"/api/narratives/{nid}/approve", json={}).status_code == 409

    # the writer reworks (a new draft) and submits again; then it is approved
    login(client, "anna")
    client.ws._llm = FakeLLM([TEXT, '{"items": []}', TEXT, '{"items": []}'])
    assert client.ws.narratives.draft(nid)["status"] == "drafted"
    assert client.post(f"/api/narratives/{nid}/submit", json={}).json()["status"] == "in_review"
    login(client, "henrik")
    open_flags = [f["id"] for f in client.get(f"/api/narratives/{nid}").json()["consistency"]["flags"]]
    n = client.post(f"/api/narratives/{nid}/approve", json={"consistency_overrides": [
        {"flag_id": f, "reason": "accepted"} for f in open_flags]}).json()
    assert (n["status"], n["approved_by"]) == ("approved", "henrik")
    assert [c["kind"] for c in n["comments"]] == ["submitted", "changes_requested", "submitted", "approved"]
    actions = [a["action"] for a in client.get("/api/audit", params={"type": "narrative."}).json()]
    assert {"narrative.submit", "narrative.changes_requested", "narrative.approve"} <= set(actions)
    assert client.post(f"/api/narratives/{nid}/submit", json={}).status_code == 409          # approved: frozen
    login(client, "anna")


def test_a_draft_edited_while_in_review_goes_back_to_draft(client) -> None:
    login(client, "anna")
    nid = drafted(client)
    client.post(f"/api/narratives/{nid}/submit", json={})
    n = client.ws.narratives.get(nid)
    client.ws.narratives.update_plan(nid, n["plan"], "anna")              # editing the plan withdraws it
    assert client.get(f"/api/narratives/{nid}").json()["status"] == "planned"
