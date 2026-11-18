"""Relations stated in prose (entities.yaml text_relations): service reports name each vessel's operator, and a
question or narrative about a customer covers the vessels it operates."""

from __future__ import annotations

import pytest

from storyteller.llm import FakeLLM
from storyteller.orchestrator.pipeline import related_entities
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]
LOOKUP_PLAN = '{"route": "narrative", "calculations": [], "coverage": []}'


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("wsr")})
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest()
    return w


def test_service_reports_name_each_vessels_operator(ws) -> None:
    ops = {(s, t) for s, r, t in ws.entity_index.relations if r == "operator"}
    # "Kvarken Star ... operated by Hanse Container GmbH", "Saimaa Runner ... operated by NordShip AS", ...
    assert ops == {("V04", "K6"), ("V11", "K1"), ("V15", "K3"), ("V18", "K4"), ("V19", "K3"), ("V20", "K5")}
    assert ws.entity_index.describe("V11") == "Saimaa Runner; engine_type: W-31; operator: NordShip AS"


def test_a_customer_brings_the_vessels_it_operates(ws) -> None:
    assert related_entities(ws, ["K1"]) == ["V11"]
    assert related_entities(ws, ["K3"]) == ["V15", "V19"]
    assert related_entities(ws, ["K3", "V15"]) == ["V19"]
    assert related_entities(ws, ["K2", "W-32DF"]) == []      # BalticGrid operates no vessel in the data


def test_a_narrative_about_a_customer_plans_with_its_vessels_facts(ws) -> None:
    ns = ws.narratives
    n = ns.create("Fleet fuel use for their sustainability report", "customer", None, "anna", entities=["K1"])
    ws._llm = FakeLLM([LOOKUP_PLAN, '{"statements": []}'])
    n = ns.plan(n["id"])
    assert n["book"] and all("V11" in m for m in n["book"]), n["book"]
    planner = ws.llm.calls[0][-1]["content"]
    assert "- V11 (vessel): Saimaa Runner; engine_type: W-31; operator: NordShip AS" in planner
    prompt = ws.llm.calls[1][-1]["content"]
    assert "Entities the text is about: NordShip AS (customer; covers Saimaa Runner (vessel))" in prompt
