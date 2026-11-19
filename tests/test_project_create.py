"""Creating a project in the app (frontend plan 3.8): preview of the rule members, the project in the profile
(projects.yaml) and in the catalog with its members, kept by a re-ingest."""

from __future__ import annotations

import shutil

import pytest

from storyteller.llm import FakeLLM
from storyteller.profile import load_profile
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]

T4 = {"id": "T4", "name": "Tender T4: BalticGrid power plant", "kind": "tender", "aliases": ["BalticGrid tender"],
      "period": {"from": "2026-02-01", "to": "2026-04-30"},
      "rules": {"paths": ["sales/*power_plant*"], "entities": [{"id": "K2"}, {"id": "W-46F", "link": "main"}],
                "doc_types": ["methodology_note"]},
      "assumption_sources": ["tender_request"]}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    profile = tmp_path_factory.mktemp("profile") / "wartsilli"
    shutil.copytree(s.workspaces[wid].profile, profile)      # the app writes projects.yaml: never the real one
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws"),
                                                             "profile": profile})
    ws = Workspace(settings=s, llm=FakeLLM())
    ws.ingest()
    c = TestClient(create_app(ws))
    c.ws = ws
    return c


def login(c, user: str) -> None:
    assert c.post("/api/auth/login", json={"user": user, "password": "demo"}).status_code == 200


def test_preview_lists_the_rule_members_and_stores_nothing(client) -> None:
    login(client, "sara")
    pv = client.post("/api/projects/preview", json=T4).json()
    docs = {d["id"]: d["reason"] for d in pv["documents"]}
    assert "sales/email_customer_W-46F_power_plant.eml" in docs
    assert any(r.startswith("shared doc type methodology_note") for r in docs.values())
    assert {e["id"] for e in pv["entities"]} == {"K2", "W-46F"}
    assert "rnd/FAT_report_W-46F.md" in docs and docs["rnd/FAT_report_W-46F.md"] == "entity W-46F (main)"
    assert client.get("/api/projects/T4").status_code == 404


def test_definitions_are_checked(client) -> None:
    login(client, "sara")
    assert client.post("/api/projects", json={**T4, "id": "T1"}).status_code == 409
    assert client.post("/api/projects", json={**T4, "id": "4T"}).status_code == 422
    assert client.post("/api/projects", json={**T4, "name": " "}).status_code == 422
    bad = client.post("/api/projects", json={**T4, "rules": {"entities": [{"id": "NOPE"}]}})
    assert bad.status_code == 422 and "NOPE" in bad.json()["detail"]
    assert client.post("/api/projects", json={**T4, "period": {"from": "2026-05-01", "to": "2026-04-01"}}).status_code == 422
    assert client.post("/api/projects", json={**T4, "assumption_sources": ["memo"]}).status_code == 422
    login(client, "aud")
    assert client.post("/api/projects", json=T4).status_code == 403


def test_create_saves_the_project_with_its_members(client) -> None:
    ws = client.ws
    login(client, "sara")
    r = client.post("/api/projects", json=T4)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["id"] == "T4" and p["kind"] == "tender" and p["period_from"] == "2026-02-01"
    assert p["counts"]["document"] >= 3 and p["counts"]["entity"] == 2
    assert p["definition"]["assumption_sources"] == ["tender_request"]
    assert "T4" in [x["id"] for x in client.get("/api/projects").json()]
    # in the profile, after the existing projects and their comments
    text = (ws.ws.profile / "projects.yaml").read_text(encoding="utf-8")
    assert text.startswith("# Projects: categories over any objects")
    assert "# created in the app by sara on " in text
    t4 = load_profile(ws.ws.profile).project("T4")
    assert t4.rules.entities[1].link == "main" and t4.rules.paths == ["sales/*power_plant*"]
    assert ws.profile.project("T4").name == T4["name"]
    actions = [(a["action"], a["object_id"]) for a in client.get("/api/audit").json()]
    assert ("project.create", "T4") in actions
    assert client.post("/api/projects", json=T4).status_code == 409


def test_a_reingest_keeps_the_project(client) -> None:
    ws = client.ws
    before = {(r["object_kind"], r["object_id"]) for r in client.get("/api/projects/T4/members").json()
              if r["origin"] == "rule"}
    ws.ingest()
    login(client, "sara")
    after = {(r["object_kind"], r["object_id"]) for r in client.get("/api/projects/T4/members").json()
             if r["origin"] == "rule"}
    assert after == before and before
