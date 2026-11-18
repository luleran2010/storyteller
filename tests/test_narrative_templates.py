"""Narrative templates (frontend plan 3.5, step 1): profile presets for audience, entities, length and scope, and
their guidance in the content-plan and writing prompts."""

from __future__ import annotations

from pathlib import Path

import pytest

from storyteller.llm import FakeLLM
from storyteller.profile import load_profile
from storyteller.settings import load_settings
from storyteller.workspace import Workspace
from storyteller.writer.narrative import AUDIENCES

SETTINGS = load_settings()
corpus = pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")
LOOKUP_PLAN = '{"route": "narrative", "calculations": [], "coverage": []}'


def test_profile_templates_load_with_valid_audiences() -> None:
    p = load_profile(Path("profiles/wartsilli"))
    assert len(p.narrative_templates) >= 3
    assert all(t.audience in AUDIENCES for t in p.narrative_templates)
    assert [t.id for t in p.narrative_templates if t.audience == "customer"] == [
        "customer_esg_contribution", "customer_ir_talking_points", "customer_compliance_evidence"]
    assert p.narrative_template("ar_cat11").scope == "company"


def test_duplicate_template_ids_are_refused(tmp_path) -> None:
    for f in Path("profiles/wartsilli").glob("*.yaml"):
        (tmp_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "narrative_templates.yaml").write_text(
        "templates:\n  - {id: a, name: A, audience: customer}\n  - {id: a, name: B, audience: report}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate template ids"):
        load_profile(tmp_path)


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


@pytest.mark.corpus
@corpus
def test_templates_are_listed_per_audience_with_entity_names(client) -> None:
    every = client.get("/api/narrative-templates").json()
    # the profile's templates preset no topic and no entities: the person writing the request gives them
    assert all(t["topic"] == "" and t["entities"] == [] for t in every)
    customer = client.get("/api/narrative-templates", params={"audience": "customer"}).json()
    assert [t["name"] for t in customer] == ["ESG report contribution", "Investor relations talking points",
                                             "Regulatory compliance evidence"]
    assert customer[0]["length"] == "medium" and customer[1]["length"] == "short"
    assert next(t for t in every if t["id"] == "tender_risks")["scope"] == "project"


@pytest.mark.corpus
@corpus
def test_create_applies_template_defaults_and_rules(client) -> None:
    def create(**body):
        return client.post("/api/narratives", json={"request": "Statement", **body})

    n = create(template="customer_ir_talking_points").json()
    assert (n["audience"], n["entities"], n["length"], n["language"], n["template_id"]) == (
        "customer", [], "short", "en", "customer_ir_talking_points")
    row = next(r for r in client.get("/api/narratives").json() if r["id"] == n["id"])
    assert row["template_id"] == "customer_ir_talking_points"
    # explicit fields win over the template's
    n = create(template="customer_ir_talking_points", entities=["W-38", "K1"], length="long").json()
    assert (n["entities"], n["length"]) == (["W-38", "K1"], "long")
    n = create(template="customer_ir_talking_points", entities=[]).json()
    assert n["entities"] == []
    # a request without a template
    n = create(audience="management", entities=["F1"]).json()
    assert (n["template_id"], n["entities"], n["length"]) == (None, ["F1"], "medium")

    refused = {
        "always company level": create(template="ar_cat11", project="T1"),
        "needs a project": create(template="tender_risks"),
        "is for the report audience": create(template="ar_cat11", audience="customer"),
        "unknown entities: W-99": create(entities=["W-99"]),
        "cannot be about claims or people: C01 (claim)": create(entities=["W-32DF", "C01"]),
        "only en is supported": create(language="de"),
        "unknown template": create(template="nope"),
    }
    for message, r in refused.items():
        assert r.status_code == 422 and message in r.json()["detail"], (message, r.json())
    assert create(length="huge").status_code == 422
    assert create(template="ar_cat11").status_code == 200
    assert create(template="tender_risks", project="T1").status_code == 200


@pytest.mark.corpus
@corpus
def test_template_guidance_length_and_entities_reach_the_prompts(client) -> None:
    ws = client.ws
    ns = ws.narratives
    # the request text does not name the engine: the request's entity brings its facts into the book
    n = ns.create("Investor talking points on fuel efficiency", None, None, "anna",
                  template="customer_ir_talking_points", entities=["K1", "W-32DF", "container"])
    ws._llm = FakeLLM([LOOKUP_PLAN, ('{"statements": [{"id": "c1", "kind": "value", "bindings": ["F1"], '
                                     '"intent": "test-bed SFOC"}]}')])
    n = ns.plan(n["id"])
    assert any("W-32DF" in m for m in n["book"])
    prompt = next(m[-1]["content"] for m in ws.llm.calls if "You plan a short text" in m[-1]["content"])
    assert "a content plan of 2 to 3 statements" in prompt and "Length: about 150 words" in prompt
    assert ("Entities the text is about: NordShip AS (customer; covers Saimaa Runner (vessel)), W-32DF (product), "
            "container (segment)") in prompt
    assert "Template: Investor relations talking points" in prompt
    assert "- The headline efficiency or emissions figure" in prompt

    ws._llm = FakeLLM(["The W-32DF reaches {{F1}} on the test bed."] * 2)     # a repair round may follow
    ns.draft(n["id"])
    prompt = ws.llm.calls[0][-1]["content"]
    assert "Length: about 150 words" in prompt and "Template: Investor relations talking points" in prompt
    assert prompt.index("Template:") < prompt.index("Rules:")

    # without a template: medium length, no template block, entities detected from the request
    n = ns.create("W-32DF fuel consumption paragraph", "report", None, "anna")
    ws._llm = FakeLLM([LOOKUP_PLAN, '{"statements": []}'])
    ns.plan(n["id"])
    prompt = next(m[-1]["content"] for m in ws.llm.calls if "You plan a short text" in m[-1]["content"])
    assert "3 to 6 statements" in prompt and "Template:" not in prompt and "(detected from the request)" in prompt


@pytest.mark.corpus
@corpus
def test_a_request_without_facts_gets_a_flag_instead_of_a_plan(client) -> None:
    ws = client.ws
    ns = ws.narratives
    # a customer that operates no vessel in the data has no figures: nothing to bind, the plan prompt is never sent
    n = ns.create("Fleet figures for their sustainability report", "customer", None, "anna", entities=["K2"])
    ws._llm = FakeLLM([LOOKUP_PLAN])
    n = ns.plan(n["id"])
    assert n["plan"] == [] and n["book"] == []
    [flag] = n["plan_flags"]
    assert flag["check"] == "facts" and "nothing to plan" in flag["message"]
    assert "Customers (BalticGrid S.A.) have no figures of their own" in flag["message"]
    assert not any("You plan a short text" in m[-1]["content"] for m in ws.llm.calls)


@pytest.mark.corpus
@corpus
def test_a_failed_planning_call_keeps_its_flag(client) -> None:
    ws = client.ws
    n = ws.narratives.create("W-32DF fuel consumption", "customer", None, "anna")
    ws._llm = FakeLLM([LOOKUP_PLAN])                  # no reply left for the plan itself
    n = ws.narratives.plan(n["id"])
    assert n["book"] and n["plan"] == []
    assert [f["check"] for f in n["plan_flags"]] == ["plan"] and "planning failed" in n["plan_flags"][0]["message"]


@pytest.mark.corpus
@corpus
def test_removing_a_narrative_needs_a_reason_and_is_audited(client) -> None:
    n = client.post("/api/narratives", json={"request": "W-32DF statement", "project": "T1"}).json()
    members = lambda: [m["object_id"] for m in client.get("/api/projects/T1/members",
                                                           params={"kind": "narrative"}).json()]
    assert n["id"] in members()
    assert client.request("DELETE", f"/api/narratives/{n['id']}", json={"reason": " "}).status_code == 422
    r = client.request("DELETE", f"/api/narratives/{n['id']}", json={"reason": "duplicate of an older request"})
    assert r.status_code == 200
    assert client.get(f"/api/narratives/{n['id']}").status_code == 404
    assert n["id"] not in [x["id"] for x in client.get("/api/narratives").json()]
    assert n["id"] not in members()
    entry = next(a for a in client.get("/api/audit").json()
                 if a["action"] == "narrative.remove" and a["object_id"] == n["id"])
    assert entry["details"]["reason"] == "duplicate of an older request" and entry["actor"] == "anna"
    assert client.ws.narratives.get(n["id"], include_removed=True)["removed_by"] == "anna"   # kept for the trail
    assert client.request("DELETE", f"/api/narratives/{n['id']}", json={"reason": "again"}).status_code == 404

    # an approved narrative needs the approve right
    n = client.post("/api/narratives", json={"request": "Approved statement"}).json()
    with client.ws.app:
        client.ws.app.execute("UPDATE narratives SET status='approved' WHERE id=?", (n["id"],))
    assert client.request("DELETE", f"/api/narratives/{n['id']}", json={"reason": "outdated"}).status_code == 403
    assert client.post("/api/auth/login", json={"user": "henrik", "password": "demo"}).status_code == 200
    assert client.request("DELETE", f"/api/narratives/{n['id']}", json={"reason": "outdated"}).status_code == 200
    assert client.post("/api/auth/login", json={"user": "anna", "password": "demo"}).status_code == 200


@pytest.mark.corpus
@corpus
def test_the_calculation_planner_knows_it_plans_a_narrative_and_keeps_its_calculations(client) -> None:
    ws = client.ws
    ns = ws.narratives
    n = ns.create("W-32DF emissions that NordShip reports", None, None, "anna", template="customer_esg_contribution",
                  entities=["W-32DF", "K1", "container"])
    # the model answers "lookup" yet asks for the calculation: for a narrative the route is narrative, so it runs
    planner = ('{"route": "lookup", "calculations": [{"module": "cat11_use_phase", "product": "W-32DF", '
               '"segment": "container"}], "coverage": []}')
    ws._llm = FakeLLM([planner, '{"statements": []}'])
    n = ns.plan(n["id"])
    prompt = ws.llm.calls[0][-1]["content"]
    assert "This question is a request for a narrative text: use the route narrative" in prompt
    assert "- Fuel use and emissions per engine, with the period and the method" in prompt
    assert any(m.startswith("{{cat11_use_phase:") for m in n["book"]), n["book"]
    assert not [f for f in n["plan_flags"] if f["check"] == "calc"]

    # without a segment the calculation cannot run: the plan says so instead of leaving it out silently
    n = ns.create("W-32DF emissions that NordShip reports", None, None, "anna", template="customer_esg_contribution",
                  entities=["W-32DF", "K1"])
    ws._llm = FakeLLM([planner.replace(', "segment": "container"', ""), '{"statements": []}'])
    n = ns.plan(n["id"])
    [flag] = [f for f in n["plan_flags"] if f["check"] == "calc"]
    assert flag["message"].startswith("Calculation cat11_use_phase not possible: parameter segment (segment) is "
                                      "required")
    assert "add the segment the text is about to the entities" in flag["message"]


def test_plan_flags_stored_before_the_rename_name_their_statement(client) -> None:
    ws = client.ws
    n = ws.narratives.create("W-32DF statement", "customer", None, "anna", entities=["W-32DF"])
    ws.narratives._save(n["id"], plan_flags=[{"id": "p1-C2", "check": "C2", "claim": "c1", "message": "x"},
                                             {"id": "p2-C4", "check": "C4", "statement": "p2", "message": "y"}])
    assert ws.narratives.get(n["id"])["plan_flags"] == [
        {"id": "p1-C2", "check": "C2", "message": "x", "statement": "c1"},
        {"id": "p2-C4", "check": "C4", "statement": "p2", "message": "y"}]


@pytest.mark.corpus
@corpus
def test_a_project_offers_its_own_entities_and_the_general_ones(client) -> None:
    t1 = client.get("/api/projects/T1/entities").json()
    assert {"K1", "W-32DF", "V11"} <= set(t1)              # members, documents' main entities and what they link to
    assert {"container", "cruise", "ro-pax"} & set(t1)     # vessel segments belong to no project: always offered
    assert "V01" not in t1 and "C01" not in t1 and not [e for e in t1 if e.startswith("S")]
    assert client.get("/api/projects/NOPE/entities").status_code == 404


@pytest.mark.corpus
@corpus
def test_a_calculation_that_rejects_its_inputs_is_a_plan_flag_not_a_server_error(client) -> None:
    from storyteller.calc.api import CalcError

    ws = client.ws
    with pytest.raises(CalcError, match=r"year: input should be greater than or equal to 2025 \(got 2023\)"):
        ws.runner.run("fueleu_vessel", {"vessel": "V02", "year": 2023})
    assert client.post("/api/calc/run", json={"module": "fueleu_vessel",
                                              "params": {"vessel": "V02", "year": 2023}}).status_code == 422
    # the planner asks for a year FuelEU does not cover: the plan says so instead of failing
    n = ws.narratives.create("Emission reduction achievements of Baltic Swift", "customer", "FUELEU", "anna",
                             entities=["V02"])
    planner = ('{"route": "narrative", "calculations": [{"module": "fueleu_vessel", "vessel": "V02", "year": 2023}], '
               '"coverage": []}')
    ws._llm = FakeLLM([planner, '{"statements": []}'])
    r = client.post(f"/api/narratives/{n['id']}/plan")
    assert r.status_code == 200, r.text
    [flag] = [f for f in r.json()["plan_flags"] if f["check"] == "calc"]
    assert "Calculation fueleu_vessel not possible: year: input should be greater than or equal to 2025" in \
        flag["message"]
