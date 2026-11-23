"""The claim register in the app: the register document's claims plus claims the app adds (detected in drafts or
proposed), decisions over them (reason, audit), and the approval gate for narratives that make claims."""

from __future__ import annotations

import json

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace
from storyteller.writer.claims import ClaimGuard

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
LOOKUP_PLAN = '{"route": "narrative", "calculations": [], "coverage": []}'
PLAN = '{"statements": [{"id": "c1", "kind": "value", "bindings": ["F1"], "intent": "the engine"}]}'


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wsc")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def claim(c, cid: str) -> dict:
    return next(x for x in c.get("/api/claims").json() if x["id"] == cid)


def test_proposals_and_decisions_sit_on_top_of_the_register_document(client) -> None:
    login(client, "anna")
    register = client.get("/api/claims").json()
    assert {c["id"] for c in register} >= {"C01", "C02", "C03", "C04"}
    assert all(c["source"] == "register" for c in register)

    p = client.post("/api/claims", json={"text": "The W-34DF is ready for methanol.", "reason": "sales asked"}).json()
    assert (p["id"], p["status"], p["source"], p["created_by"]) == ("AC01", "pending", "manual", "anna")
    assert client.post("/api/claims", json={"text": "the W-34DF is ready for methanol"}).json()["id"] == "AC01"
    assert client.post("/api/claims", json={"text": "short"}).status_code == 422

    assert client.post("/api/claims/AC01/decision", json={"status": "approved", "reason": "ok"}).status_code == 403
    login(client, "henrik")
    assert client.post("/api/claims/AC01/decision", json={"status": "approved", "reason": " "}).status_code == 422
    assert client.post("/api/claims/NOPE/decision", json={"status": "approved", "reason": "x"}).status_code == 404
    d = client.post("/api/claims/AC01/decision", json={"status": "approved", "reason": "validated by R&D"}).json()
    assert (d["status"], d["reason"], d["decided_by"]) == ("approved", "validated by R&D", "henrik")

    # a decision overrides the document: C01 is approved in the spreadsheet
    client.post("/api/claims/C01/decision", json={"status": "rejected", "reason": "the W-26 comparison is outdated"})
    assert claim(client, "C01")["status"] == "rejected"
    guard = ClaimGuard(client.ws.entity_index)
    assert "The W-34DF is ready for methanol." in guard.approved_texts()
    assert not any(cid == "C01" for cid, _t, _b in guard.approved())
    audit = [a for a in client.get("/api/audit").json() if a["object_kind"] == "claim"]
    assert {a["action"] for a in audit} >= {"claim.proposed", "claim.approved", "claim.rejected"}
    assert next(a for a in audit if a["action"] == "claim.rejected")["details"]["previous"] == "approved"
    client.post("/api/claims/C01/decision", json={"status": "approved", "reason": "restored for the next tests"})
    login(client, "anna")


def draft_with(client, text: str, detection: dict) -> dict:
    ws = client.ws
    n = ws.narratives.create("W-32DF statement for NordShip", "customer", None, "anna", entities=["W-32DF"])
    ws._llm = FakeLLM([LOOKUP_PLAN, PLAN])
    ws.narratives.plan(n["id"])
    ws._llm = FakeLLM([text, json.dumps(detection)])
    return ws.narratives.draft(n["id"])


def test_a_new_claim_in_a_draft_enters_the_register_and_gates_approval(client) -> None:
    ws = client.ws
    n = draft_with(client, "The W-32DF reaches {{F1}} on the test bed. It is the cleanest engine in its class.",
                   {"items": [{"sentence": 2, "claim": "The W-32DF is the cleanest engine in its class.",
                               "existing": ""}]})
    assert n["claim_check_error"] is None, n["claim_check_error"]
    prompt = ws.llm.calls[-1][-1]["content"]
    assert "- C02 (rejected): W-32DF is a zero-emission ready engine." in prompt and "2. It is the cleanest" in prompt
    [flag] = [f for f in n["consistency"]["flags"] if f["check"] == "claim"]
    cid = flag["facts"][0]
    assert n["text"][flag["start"]:flag["end"]].strip().startswith("It is the cleanest engine")
    assert f"It was added as {cid} (pending)" in flag["message"]
    c = claim(client, cid)
    assert (c["status"], c["source"], c["source_id"], c["text"]) == (
        "pending", "narrative", n["id"], "The W-32DF is the cleanest engine in its class.")
    assert c["sentence"] == "It is the cleanest engine in its class."

    from storyteller.writer.narrative import ApprovalBlocked

    ws.narratives.submit(n["id"], "", "anna")
    with pytest.raises(ApprovalBlocked) as e:
        ws.narratives.approve(n["id"], [], "henrik")
    assert flag["id"] in [f["id"] for f in e.value.open_flags]
    # once the claim is approved in the register, its flag is no longer open
    login(client, "henrik")
    client.post(f"/api/claims/{cid}/decision", json={"status": "approved", "reason": "checked with legal"})
    other = [f["id"] for f in ws.narratives.get(n["id"])["consistency"]["flags"] if f["check"] != "claim"]
    approved = ws.narratives.approve(n["id"], [{"flag_id": f, "reason": "accepted"} for f in other], "henrik")
    assert approved["status"] == "approved"
    login(client, "anna")


def test_a_paraphrase_of_a_rejected_claim_is_flagged_and_approved_claims_pass(client) -> None:
    n = draft_with(client, "The W-32DF reaches {{F1}} on the test bed. The engine is ready for zero-emission fuels.",
                   {"items": [{"sentence": 2, "claim": "W-32DF is zero-emission ready", "existing": "C02"},
                              {"sentence": 1, "claim": "W-32DF uses less fuel than W-26", "existing": "C01"}]})
    flags = [f for f in n["consistency"]["flags"] if f["check"] == "claim"]
    assert [f["facts"] for f in flags] == [["C02"]]                     # C01 is approved: no flag
    assert "which the claim register marks rejected: No zero-carbon fuel validated" in flags[0]["message"]


def test_a_failed_claim_check_is_reported_not_silent(client) -> None:
    ws = client.ws
    n = ws.narratives.create("W-32DF statement", "customer", None, "anna", entities=["W-32DF"])
    ws._llm = FakeLLM([LOOKUP_PLAN, PLAN])
    ws.narratives.plan(n["id"])
    ws._llm = FakeLLM(["The W-32DF reaches {{F1}} on the test bed."])   # no reply left for the claim check
    n = ws.narratives.draft(n["id"])
    assert n["claim_check_error"].startswith("the claim check could not run")


def test_a_project_has_the_claims_of_its_documents(client) -> None:
    login(client, "anna")
    by_id = {c["id"]: c for c in client.get("/api/claims").json()}
    # the register document is one of AR2025's documents: the register's claims are AR2025's
    assert "AR2025" in by_id["C01"]["projects"]
    assert {"C01", "C03", "C04"} <= {c["id"] for c in client.get("/api/claims", params={"project": "AR2025"}).json()}
    # C02 is used in an email that belongs to T1 (a claim-usage issue): it is also T1's
    t1 = client.get("/api/claims", params={"project": "T1"}).json()
    assert "C02" in {c["id"] for c in t1} and all("T1" in c["projects"] for c in t1)
    # a claim proposed in the app comes from no document: no project
    assert all(c["projects"] == [] for c in by_id.values() if c["source"] == "manual" and not c["documents"])
    assert client.get("/api/claims", params={"project": "NOPE"}).status_code == 404
    # a claim is not a project member
    r = client.post("/api/projects/T1/members", json={"kind": "claim", "object_id": "C02", "reason": "x"})
    assert r.status_code == 422 and "not a project member" in r.json()["detail"]
