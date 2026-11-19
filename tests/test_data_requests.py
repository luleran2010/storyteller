"""Missing-input check and data requests: which inputs a calculation lacks, who could be asked, requests that close
themselves when the value arrives."""

from __future__ import annotations

import pytest

from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]

SLIP = "product.W-38.methane_slip"
W38 = {"module": "cat11_use_phase", "params": {"product": "W-38", "segment": "container"}}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws")})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def by_name(check: dict) -> dict[str, dict]:
    return {i["name"]: i for i in check["inputs"]}


def ask(c, **kw):
    return c.post("/api/requests", json={"fact_key": SLIP, **{k: v for k, v in W38.items()}, **kw})


def test_check_reports_a_missing_required_input_without_running(client) -> None:
    login(client, "anna")
    before = len(client.ws.traces.list())
    check = client.post("/api/calc/check", json={"module": "fueleu_vessel", "params": {"vessel": "V03"}}).json()
    assert check["ready"] is False and check["param_error"] is None
    mgo = by_name(check)["mgo_t"]
    assert mgo["status"] == "missing" and mgo["fact_key"] == "vessel.V03.voyage_mgo_t@*"
    assert [d["id"] for d in mgo["doc_types"]] == ["voyage_report"] and mgo["doc_types"][0]["doc_id"] is None
    assert by_name(check)["telemetry_months"]["status"] == "found"
    assert len(client.ws.traces.list()) == before        # nothing was calculated or stored


def test_check_suggests_who_to_ask_for_an_optional_input(client) -> None:
    login(client, "anna")
    check = client.post("/api/calc/check", json=W38).json()
    assert check["ready"] is True
    slip = by_name(check)["methane_slip"]
    assert slip["status"] == "optional_missing" and slip["fact_key"] == SLIP
    assert "rnd/FAT_report_W-38.md" in [d["doc_id"] for d in slip["doc_types"]]
    petri = next(r for r in slip["recipients"] if r["id"] == "person:petri_salo")
    assert petri["user"] == "erik" and "does not state it" in petri["why"]
    power = by_name(check)["rated_power_mw"]
    assert power["status"] == "found" and power["value"] and power["sources"]
    assert by_name(check)["sfoc_curve"]["count"] == 4


def test_check_returns_a_parameter_error_instead_of_failing(client) -> None:
    login(client, "anna")
    check = client.post("/api/calc/check", json={"module": "cat11_use_phase", "params": {"product": "W-38"}}).json()
    assert check["ready"] is False and "segment" in check["param_error"] and check["inputs"] == []


def test_request_is_asked_of_the_linked_user_and_refuses_duplicates(client) -> None:
    login(client, "anna")
    r = ask(client, recipient_kind="entity", recipient_id="person:petri_salo", message="Please send the slip")
    assert r.status_code == 200, r.text
    req = r.json()
    assert req["status"] == "open" and req["recipient_name"] == "Petri Salo" and req["requested_by"] == "anna"
    assert ask(client, recipient_kind="entity", recipient_id="person:petri_salo").status_code == 409
    has_value = client.post("/api/requests", json={"fact_key": "product.W-38.rated_mw", "recipient_kind": "text",
                                                   "recipient_name": "R&D"})
    assert has_value.status_code == 409
    assert [x["id"] for x in client.get("/api/requests", params={"view": "asked_by"}).json()] == [req["id"]]
    slip = by_name(client.post("/api/calc/check", json=W38).json())["methane_slip"]
    assert [x["id"] for x in slip["requests"]] == [req["id"]]
    login(client, "erik")
    assert req["id"] in [x["id"] for x in client.get("/api/requests").json()]          # asked of: his person
    login(client, "aud")
    assert ask(client, recipient_kind="text", recipient_name="someone").status_code == 403


def test_cancel_is_for_the_requester(client) -> None:
    login(client, "erik")
    req = ask(client, recipient_kind="text", recipient_name="Engine R&D test lab").json()
    login(client, "sara")
    assert client.post(f"/api/requests/{req['id']}/cancel", json={"reason": "not needed"}).status_code == 403
    login(client, "erik")
    assert client.post(f"/api/requests/{req['id']}/cancel", json={"reason": ""}).status_code == 422
    done = client.post(f"/api/requests/{req['id']}/cancel", json={"reason": "asked Petri instead"}).json()
    assert done["status"] == "cancelled" and done["closed_by"] == "erik"


def test_a_manual_value_answers_the_request(client) -> None:
    login(client, "anna")
    r = client.post(f"/api/facts/{SLIP}/override",
                    json={"value": "3.0", "unit": "g CH4/kWh", "reason": "Petri Salo, test bench note 2025-12"})
    assert r.status_code == 200, r.text
    rows = client.get("/api/requests", params={"view": "asked_by", "status": "answered"}).json()
    assert len(rows) == 1 and rows[0]["answer_source"] == "manual:anna" and rows[0]["closed_by"] == "system"
    actions = {(a["action"], a["object_id"]) for a in client.get("/api/audit").json()}
    assert ("request.create", str(rows[0]["id"])) in actions and ("request.answered", str(rows[0]["id"])) in actions
    assert by_name(client.post("/api/calc/check", json=W38).json())["methane_slip"]["status"] == "found"
