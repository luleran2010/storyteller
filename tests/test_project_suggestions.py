"""Phase 9: LLM project suggestions are stored as 'suggested' and never used for scope before confirmation."""

from __future__ import annotations

import json

import pytest

from storyteller.llm import FakeLLM
from storyteller.projects.index import members, projects_of
from storyteller.projects.suggest import confirm, reject, suggest, unassigned
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]


@pytest.fixture()
def ws(tmp_path):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path})
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest()
    return w


def scripted(ws, docs, picks: dict[int, list[tuple[str, str]]]) -> None:
    """One reply for one batch: picks maps 1-based document numbers to (project, reason)."""
    reply = {f"d{n}": [{"project": p, "reason": r} for p, r in picks.get(n, [])] for n in range(1, len(docs) + 1)}
    ws._llm = FakeLLM([json.dumps(reply)])


def test_suggestions_are_stored_but_not_used(ws) -> None:
    docs = unassigned(ws.catalog)[:3]
    scripted(ws, docs, {1: [("T2", "telemetry of a vessel named Aurora")], 3: [("T1", "test")]})
    out = suggest(ws, limit=3, batch=3)
    assert {(o["project"], o["document"]) for o in out} == {("T2", docs[0]["id"]), ("T1", docs[2]["id"])}
    prompt = ws.llm.calls[0][0]["content"]
    assert "T1:" in prompt and docs[0]["id"] in prompt
    row = ws.catalog.execute("SELECT * FROM project_members WHERE project_id='T2' AND object_id=?",
                             (docs[0]["id"],)).fetchone()
    assert row["origin"] == "suggested" and row["added_by"] == "llm"
    # not in scope anywhere: member lists, project lookups, retrieval scope
    assert docs[0]["id"] not in {m["object_id"] for m in members(ws.catalog, "T2")}
    assert "T2" not in projects_of(ws.catalog, "document", docs[0]["id"])
    assert docs[0]["id"] not in ws.retriever.project_docs("T2")
    # documents with a pending suggestion are not asked about again
    assert docs[0]["id"] not in {d["id"] for d in unassigned(ws.catalog)}


def test_confirm_and_reject(ws) -> None:
    docs = unassigned(ws.catalog)[:2]
    scripted(ws, docs, {1: [("T2", "names the Aurora vessel")], 2: [("T1", "names NordShip")]})
    suggest(ws, limit=2, batch=2)
    confirm(ws.catalog, "T2", "document", docs[0]["id"], "anna")
    assert docs[0]["id"] in ws.retriever.project_docs("T2")
    m = next(m for m in members(ws.catalog, "T2") if m["object_id"] == docs[0]["id"])
    assert m["origin"] == "manual" and m["reason"].startswith("confirmed suggestion")
    with pytest.raises(ValueError):
        reject(ws.catalog, "T1", "document", docs[1]["id"], "anna", "")
    reject(ws.catalog, "T1", "document", docs[1]["id"], "anna", "shared material")
    assert ws.catalog.execute("SELECT origin FROM project_members WHERE project_id='T1' AND object_id=?",
                              (docs[1]["id"],)).fetchone()[0] == "excluded"
    with pytest.raises(KeyError):
        confirm(ws.catalog, "T1", "document", docs[1]["id"], "anna")
    actions = [r[0] for r in ws.catalog.execute("SELECT action FROM audit WHERE action LIKE 'project.suggestion%'")]
    assert actions == ["project.suggestion_confirmed", "project.suggestion_rejected"]


def test_suggestion_survives_reingest_and_yields_to_rules(ws) -> None:
    docs = unassigned(ws.catalog)[:1]
    scripted(ws, docs, {1: [("T2", "x")]})
    suggest(ws, limit=1, batch=1)
    ws.ingest()
    assert ws.catalog.execute("SELECT origin FROM project_members WHERE project_id='T2' AND object_id=?",
                              (docs[0]["id"],)).fetchone()[0] == "suggested"


def test_invalid_project_ids_are_rejected_by_the_schema(ws) -> None:
    bad = json.dumps({"d1": [{"project": "T99", "reason": "x"}]})
    ws._llm = FakeLLM([bad, bad])
    assert suggest(ws, limit=1, batch=1) == []
