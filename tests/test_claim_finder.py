"""Find claims (document page): the model names sentences of outgoing material that make a claim; a person proposes
them to the claim register, confirms the use of a registered claim, or rejects them. Same pattern as Find facts."""

from __future__ import annotations

import json

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
EMAIL = "sales/email_customer_W-32DF_offer.eml"
READY = ("We believe that the W-32DF is the ideal choice for your newbuilding project because W-32DF is a zero-emission "
         "ready engine.")
LNG = ("By utilizing LNG, NordShip can significantly reduce its carbon footprint and sulfur oxide emissions compared "
       "to traditional heavy fuel oil setups.")
FOUND = {"items": [
    {"quote": READY, "claim": "W-32DF is zero-emission ready", "existing": "C02"},
    {"quote": LNG, "claim": "Running the W-32DF on LNG significantly reduces the carbon footprint compared to HFO",
     "existing": ""},
    {"quote": "The W-32DF is the greenest engine ever built.", "claim": "W-32DF is the greenest engine",
     "existing": ""},                                                   # not in the document: dropped
    {"quote": READY, "claim": "duplicate", "existing": "C02"},           # same sentence twice: kept once
]}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wcf")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def test_only_outgoing_material_offers_find_claims(client) -> None:
    login(client, "anna")
    assert client.get(f"/api/documents/{EMAIL}").json()["find_claims"] is True
    report = "fleet/service_reports/V15_service_report_2025.md"
    assert client.get(f"/api/documents/{report}").json()["find_claims"] is False
    r = client.post("/api/claim-suggestions", json={"doc_id": report})
    assert r.status_code == 422 and "outgoing material" in r.json()["detail"]
    assert client.post("/api/claim-suggestions", json={"doc_id": "nope.md"}).status_code == 404


def test_found_claims_are_proposed_linked_or_rejected(client) -> None:
    ws = client.ws
    login(client, "anna")
    ws._llm = FakeLLM([json.dumps(FOUND)])
    found = client.post("/api/claim-suggestions", json={"doc_id": EMAIL}).json()
    prompt = ws.llm.calls[-1][-1]["content"]
    assert "- C02 (rejected): W-32DF is a zero-emission ready engine." in prompt and "Dear Erik" in prompt
    assert [(s["quote"], s["existing"], s["claim_status"]) for s in found] == [
        (READY, "C02", "rejected"), (LNG, None, None)]
    ready, lng = found
    assert ready["locator"].startswith("line ")

    # the sentence uses the registered (rejected) claim C02
    assert client.post(f"/api/claim-suggestions/{ready['id']}/link", json={"reason": " "}).status_code == 422
    linked = client.post(f"/api/claim-suggestions/{ready['id']}/link", json={"reason": "same wording"}).json()
    assert (linked["status"], linked["claim_id"], linked["decided_by"]) == ("linked", "C02", "anna")
    assert client.post(f"/api/claim-suggestions/{ready['id']}/link", json={"reason": "again"}).status_code == 409
    assert client.post(f"/api/claim-suggestions/{lng['id']}/link", json={"reason": "x"}).status_code == 422

    # a new claim enters the register as pending, with the document and sentence as its source
    proposed = client.post(f"/api/claim-suggestions/{lng['id']}/propose", json={"reason": "sales uses it"}).json()
    assert (proposed["status"], proposed["claim_status"]) == ("proposed", "pending")
    claims = {c["id"]: c for c in client.get("/api/claims").json()}
    new = claims[proposed["claim_id"]]
    assert (new["source"], new["source_id"], new["sentence"], new["status"]) == ("document", EMAIL, LNG, "pending")
    assert [d["doc_id"] for d in new["documents"]] == [EMAIL]
    assert claims["C02"]["documents"] == [{"doc_id": EMAIL, "quote": READY, "locator": linked["locator"]}]

    # finding again does not bring back decided sentences; reject needs no reason
    ws._llm = FakeLLM([json.dumps(FOUND)])
    again = client.post("/api/claim-suggestions", json={"doc_id": EMAIL}).json()
    assert [s["status"] for s in again] == ["linked", "proposed"]
    ws._llm = FakeLLM([json.dumps({"items": [{"quote": "We believe this remains highly competitive within the "
                                                       "current dual-fuel technology bracket.",
                                              "claim": "W-32DF methane slip is highly competitive", "existing": ""}]})])
    [competitive] = [s for s in client.post("/api/claim-suggestions", json={"doc_id": EMAIL}).json()
                     if s["status"] == "open"]
    assert client.post(f"/api/claim-suggestions/{competitive['id']}/reject", json={"reason": ""}).json()[
        "status"] == "rejected"

    actions = [a["action"] for a in client.get("/api/audit").json()]
    assert {"claim.suggestions_found", "claim.use_confirmed", "claim.proposed", "claim.suggestion_rejected"} <= set(
        actions)


def test_proposing_a_wording_the_register_has_records_a_use(client) -> None:
    ws = client.ws
    login(client, "anna")
    doc = "sales/tender_answer_NordShip_DRAFT.md"
    quote = ("Furthermore, we would like to highlight that at 75% load, the W-32DF utilizes 3.7% less fuel per kWh "
             "compared to the W-26 model.")
    c01 = next(c for c in client.get("/api/claims").json() if c["id"] == "C01")
    ws._llm = FakeLLM([json.dumps({"items": [{"quote": quote, "claim": c01["text"], "existing": ""}]})])
    [s] = client.post("/api/claim-suggestions", json={"doc_id": doc}).json()
    out = client.post(f"/api/claim-suggestions/{s['id']}/propose", json={"reason": "check"}).json()
    assert (out["status"], out["claim_id"]) == ("linked", "C01")


def test_roles_without_the_narrative_right_cannot_find_or_decide(client) -> None:
    login(client, "aud")
    assert client.post("/api/claim-suggestions", json={"doc_id": EMAIL}).status_code == 403
    assert client.post("/api/claim-suggestions/1/reject", json={"reason": ""}).status_code == 403
    assert client.get("/api/claim-suggestions", params={"doc": EMAIL}).status_code == 200


def issue(client, iid: str) -> dict | None:
    r = client.get(f"/api/issues/{iid}")
    return r.json() if r.status_code == 200 else None


def test_a_confirmed_use_of_an_unapproved_claim_is_a_data_issue_until_the_claim_is_approved(client) -> None:
    ws = client.ws
    login(client, "anna")
    doc = "sales/tender_answer_Aurora_DRAFT.md"
    text = ws.catalog.execute("SELECT text FROM documents WHERE id=?", (doc,)).fetchone()["text"]
    quote = next(s.strip() + "." for s in text.split(".") if len(s.strip()) > 40 and "|" not in s and "#" not in s)
    ws._llm = FakeLLM([json.dumps({"items": [{"quote": quote, "claim": "The Aurora offer is the best on the market",
                                              "existing": ""}]})])
    [s] = client.post("/api/claim-suggestions", json={"doc_id": doc}).json()
    cid = client.post(f"/api/claim-suggestions/{s['id']}/propose", json={"reason": "check"}).json()["claim_id"]
    iid = f"unsupported_claim:{cid}:{doc}"
    i = issue(client, iid)
    assert i["status"] == "open" and f"uses claim {cid}" in i["summary"] and "confirmed by anna" in i["summary"]
    assert json.loads(i["details_json"])["quote"] == quote

    login(client, "henrik")
    client.post(f"/api/claims/{cid}/decision", json={"status": "approved", "reason": "verified"})
    assert (issue(client, iid)["status"], issue(client, iid)["resolution"]) == ("resolved", "no longer detected")
    client.post(f"/api/claims/{cid}/decision", json={"status": "rejected", "reason": "not verifiable"})
    assert issue(client, iid)["status"] == "open"                     # detected again: reopened
    assert "marks rejected" in issue(client, iid)["summary"]
    login(client, "anna")


def test_confirming_a_phrase_matched_claim_notes_who_confirmed_it(client) -> None:
    # the W-32DF offer email's C02 sentence was confirmed in an earlier test; the phrase check found it too
    i = issue(client, f"unsupported_claim:C02:{EMAIL}")
    assert i["status"] == "open" and json.loads(i["details_json"])["confirmed_by"] == "anna"
