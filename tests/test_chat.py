"""Phase 8: consulting chat (agent loop, tools, checks, persistence) and the API, with a scripted model client.

Runs on the real corpus in a temporary workspace (fake embeddings); the model is a scripted stand-in for the
``anthropic`` client, so no network calls are made.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from storyteller.chat.agent import Agent, ChatConfig
from storyteller.chat.conversations import ChatService
from storyteller.chat.tools import TOOLS, ToolContext, run_tool
from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]


# --- scripted client (ported from the Kompass test fakes) ---------------------------------------------------------

def text(t: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=t)


def tool(name: str, input: dict[str, Any], id: str = "toolu_1") -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def message(*blocks: SimpleNamespace) -> SimpleNamespace:
    stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return SimpleNamespace(content=list(blocks), stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20))


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        for b in self.msg.content:
            if b.type == "text":
                yield SimpleNamespace(type="text", text=b.text)

    def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, script: list):
        self.script = list(script)
        self.calls: list[dict] = []
        self.messages = self

    def stream(self, **kw):
        self.calls.append({**kw, "messages": json.loads(json.dumps(kw["messages"], default=str))})
        return FakeStream(self.script.pop(0))


# --- fixtures -------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws")})
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest()
    w.w38 = w.runner.run("cat11_use_phase", {"product": "W-38", "segment": "container"})
    return w


def agent(ws, script, **cfg) -> tuple[Agent, FakeClient]:
    client = FakeClient(script)
    return Agent(ws, ChatConfig(**cfg), client=client), client


def run(a: Agent, messages: list, text_: str, **kw) -> list[dict]:
    return list(a.run(messages, text_, **kw))


# --- tools ----------------------------------------------------------------------------------------------------------

def test_every_tool_has_a_schema() -> None:
    names = {t.name for t in TOOLS}
    assert {"list_traces", "get_summary", "search_steps", "get_step", "explain_step", "compare_traces",
            "search_documents", "read_document", "get_fact", "run_calc", "completeness", "claim_status",
            "list_project"} == names
    for t in TOOLS:
        assert t.schema()["input_schema"]["additionalProperties"] is False


def test_summary_registers_fact_references(ws) -> None:
    a, _ = agent(ws, [])
    ctx = ToolContext(ws, __import__("storyteller.chat.facts", fromlist=["FactBook"]).FactBook(), a.resolver)
    out, err = run_tool(ctx, "get_summary", {"trace_id": ws.w38.trace_id})
    assert not err
    data = json.loads(out)
    h = data["headline"][0]
    assert h["ref"] == "{{F1}}" and h["origin"] == "calculated"
    assert ctx.book.facts["F1"].marker == f"{{{{{ws.w38.trace_id}::{h['step_id']}}}}}"
    assert ws.w38.trace_id in ctx.trace_ids


def test_explain_reaches_documents(ws) -> None:
    from storyteller.chat.facts import FactBook

    a, _ = agent(ws, [])
    ctx = ToolContext(ws, FactBook(), a.resolver)
    step = next(iter(ws.w38.headline.values())).id
    data = json.loads(run_tool(ctx, "explain_step", {"trace_id": ws.w38.trace_id, "step_id": step})[0])
    leaves = [i for v in data["root_inputs_by_origin"].values() for i in v]
    assert any("FAT_report_W-38" in (i.get("source") or "") for i in leaves)


def test_tool_errors_are_reported_not_raised(ws) -> None:
    from storyteller.chat.facts import FactBook

    a, _ = agent(ws, [])
    ctx = ToolContext(ws, FactBook(), a.resolver)
    out, err = run_tool(ctx, "get_step", {"trace_id": "nope:123", "step_id": "x"})
    assert err and "Unknown trace" in json.loads(out)["error"]
    out, err = run_tool(ctx, "get_step", {"trace_id": ws.w38.trace_id})
    assert err and json.loads(out)["error"] == "Invalid arguments"


def test_rejected_alternative_has_its_own_reference(ws) -> None:
    from storyteller.chat.facts import FactBook

    a, _ = agent(ws, [])
    ctx = ToolContext(ws, FactBook(), a.resolver)
    keys = [k for k in ws.facts.find_keys() if (r := ws.facts.get(k)) and r.alternatives and not r.is_text]
    data = json.loads(run_tool(ctx, "get_fact", {"key": keys[0]})[0])
    alt = data["rejected_alternatives"][0]
    assert alt["ref"].startswith("{{F") and ctx.book.facts[alt["ref"][2:-2]].resolved.kind == "alternative"


# --- agent loop -----------------------------------------------------------------------------------------------------

def test_answer_with_fact_reference_is_cited(ws) -> None:
    a, client = agent(ws, [message(tool("get_summary", {"trace_id": ws.w38.trace_id})),
                           message(text("One W-38 on a container vessel emits {{F1}} over its lifetime."))])
    msgs: list = []
    ev = run(a, msgs, "What are the lifetime emissions of a W-38?")
    types = [e["type"] for e in ev]
    assert types[:2] == ["tool_call", "tool_result"] and "facts" in types and types[-1] == "done"
    done = ev[-1]
    assert done["citation_ok"] and done["consistency_ok"] and done["repairs"] == 0
    assert ws.w38.trace_id in done["text"] and "{{F1}}" not in done["text"]
    assert done["trace_ids"] == [ws.w38.trace_id]
    assert "{{F" not in client.calls[0]["system"] or "Write numbers as fact references" in client.calls[0]["system"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


def test_uncited_number_triggers_one_citation_repair(ws) -> None:
    a, client = agent(ws, [message(tool("get_summary", {"trace_id": ws.w38.trace_id})),
                           message(text("A W-38 emits 123,456 tCO2e over its lifetime.")),
                           message(text("A W-38 emits {{F1}} over its lifetime."))])
    ev = run(a, [], "Lifetime emissions of a W-38?")
    rep = [e for e in ev if e["type"] == "repair"]
    assert len(rep) == 1 and rep[0]["kinds"] == ["citation"]
    assert "[Citation check]" in client.calls[-1]["messages"][-1]["content"]
    done = ev[-1]
    assert done["citation_ok"] and done["repairs"] == 1 and done["first_draft"]["citation_ok"] is False


def test_wrong_comparison_triggers_sentence_repair(ws) -> None:
    v = ws.runner.run("fueleu_vessel", {"vessel": "V09"})
    a, client = agent(ws, [
        message(tool("search_steps", {"trace_id": v.trace_id, "query": "ghg intensity limit target", "limit": 30})),
        message(text("The ship's intensity of {{F_GHG}} is below the limit of {{F_TGT}}.")),
        message(text("The ship's intensity of {{F_GHG}} exceeds the limit of {{F_TGT}}."))])
    # resolve the references the tool will hand out: run the tool once to learn them
    from storyteller.chat.facts import FactBook

    probe = ToolContext(ws, FactBook(), a.resolver)
    hits = json.loads(run_tool(probe, "search_steps", {"trace_id": v.trace_id, "query": "ghg intensity limit target",
                                                       "limit": 30})[0])["matches"]
    ref = {h["step_id"]: h["ref"] for h in hits}
    ghg, tgt = ref[v.headline["ghg_intensity"].id], ref["target.ghg_intensity"]
    for m in client.script[1:]:
        m.content[0].text = m.content[0].text.replace("{{F_GHG}}", ghg).replace("{{F_TGT}}", tgt)
    ev = run(a, [], "Is Skagen Light below the FuelEU limit?")
    rep = [e for e in ev if e["type"] == "repair"]
    assert rep and "sentence" in rep[0]["kinds"]
    assert "[Sentence check]" in client.calls[-1]["messages"][-1]["content"]
    assert ev[-1]["consistency_ok"] and ev[-1]["consistency"]["flags"] == []


def test_unapproved_claim_is_removed(ws) -> None:
    rejected = next(e for e in ws.entity_index.entities.values()
                    if e.type == "claim" and e.attrs.get("status") == "rejected")
    a, _ = agent(ws, [message(text(f"Good news. The engine {rejected.name}.")),
                      message(text(f"Good news. The engine {rejected.name}."))])
    done = run(a, [], "Can we say it?")[-1]
    assert done["removed"] and done["removed"][0]["claim"] == rejected.id
    assert rejected.name.lower() not in done["text"].lower()


def test_api_error_rolls_back_history(ws) -> None:
    import anthropic

    class Boom(FakeClient):
        def stream(self, **kw):
            raise anthropic.APIConnectionError(request=__import__("httpx").Request("POST", "http://x"))

    a = Agent(ws, ChatConfig(), client=Boom([]))
    msgs = [{"role": "user", "content": "earlier"}, {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}]
    ev = run(a, msgs, "hello")
    assert ev[-1]["type"] == "error" and "Ollama" in ev[-1]["message"] and len(msgs) == 2


def test_make_client_ignores_environment(monkeypatch) -> None:
    from storyteller.chat.agent import make_client

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "secret-from-env")
    c = make_client(ChatConfig(base_url="http://localhost:11434"))
    assert str(c.base_url).startswith("http://localhost:11434") and c.auth_token is None and c.api_key == "ollama"


# --- persistence ----------------------------------------------------------------------------------------------------

def test_conversation_persists_history_book_and_scope(ws) -> None:
    script = [message(tool("get_summary", {"trace_id": ws.w38.trace_id})),
              message(text("It is {{F1}}.")),
              message(text("As said, {{F1}}."))]
    a, _ = agent(ws, script)
    svc = ChatService(ws, agent=a)
    c = svc.create("anna")
    ev = list(svc.send(c["id"], "W-38 lifetime emissions?", user="anna", focus="project:T1"))
    assert ev[-1]["type"] == "done" and ev[-1]["project"] == "T1"
    conv = svc.get(c["id"])
    assert conv["project_id"] == "T1" and conv["title"].startswith("W-38") and len(conv["turns"]) == 1
    # a new service (as after a restart) restores the history and the fact references
    a2, client2 = agent(ws, [message(text("As said, {{F1}}."))])
    svc2 = ChatService(ws, agent=a2)
    done = list(svc2.send(c["id"], "Repeat?", user="anna"))[-1]
    assert done["citation_ok"] and "{{F1}}" not in done["text"] and ws.w38.trace_id in done["text"]
    assert len(client2.calls[0]["messages"]) == 5     # 4 restored + the new question
    svc2.feedback(done["turn_id"], "anna", "up")
    with pytest.raises(ValueError):
        svc2.feedback(done["turn_id"], "anna", "meh")
    assert any(m["object_id"] == c["id"] for m in ws.catalog.execute(
        "SELECT object_id FROM project_members WHERE project_id='T1' AND object_kind='conversation'"))


# --- API ------------------------------------------------------------------------------------------------------------

def test_api_chat_flow(ws) -> None:
    from fastapi.testclient import TestClient

    from storyteller.api import create_app

    a, _ = agent(ws, [message(tool("get_summary", {"trace_id": ws.w38.trace_id})), message(text("It is {{F1}}."))])
    ws.__dict__["chat"] = ChatService(ws, agent=a)
    client = TestClient(create_app(ws))
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me").headers["content-type"].startswith("application/problem+json")
    assert client.post("/api/auth/login", json={"user": "anna", "password": "demo"}).status_code == 200
    cid = client.post("/api/conversations", json={}).json()["id"]
    with client.stream("POST", "/api/chat", json={"conversation_id": cid, "message": "W-38?"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    done = events[-1]
    assert done["type"] == "done" and done["citation_ok"] and "consistency_ok" in done and "consistency" in done
    assert client.get(f"/api/conversations/{cid}").json()["turns"][0]["done"]["text"] == done["text"]
    marker = done["citations"]["citations"][0]["marker"]
    ev = client.get("/api/evidence", params={"marker": marker}).json()
    assert ev["kind"] == "trace" and ev["step"]["depends_on"]
    assert client.get(f"/api/calcs/{ws.w38.trace_id}").json()["trace_id"] == ws.w38.trace_id
    assert client.get("/api/documents", params={"status": "expired"}).json()
    assert client.post("/api/narratives/x/approve", json={}).status_code == 403    # analysts cannot approve
    # the project chip: a conversation's scope can be changed, or cleared to company level
    c2 = client.post("/api/conversations", json={"project": "T1"}).json()["id"]
    r = client.patch(f"/api/conversations/{c2}", json={"project": "T2"})
    assert r.status_code == 200 and r.json()["project_id"] == "T2"
    in_project = lambda pid: {row[0] for row in ws.catalog.execute(
        "SELECT object_id FROM project_members WHERE project_id=? AND object_kind='conversation'", (pid,))}
    assert c2 in in_project("T2") and c2 not in in_project("T1")
    assert client.patch(f"/api/conversations/{c2}", json={"project": None}).json()["project_id"] is None
    assert c2 not in in_project("T2")
    assert client.patch(f"/api/conversations/{c2}", json={"project": "NOPE"}).status_code == 404
    client.post("/api/auth/login", json={"user": "henrik", "password": "demo"})
    assert client.patch(f"/api/conversations/{c2}", json={"project": "T1"}).status_code == 403   # not the owner
    client.post("/api/auth/login", json={"user": "admin", "password": "demo"})
    assert client.post("/api/conversations", json={}).status_code == 403            # admins do not chat


# --- citation normalisation (shared with answers and narratives) ----------------------------------------------------

def _resolver():
    from decimal import Decimal

    from storyteller.chat.markers import DictResolver, Resolved

    class R(DictResolver):
        def document_text(self, path):
            return {"sustainability/Q2.md": "the figure stands at 26,627,911 tCO2e for the year to date"}.get(path)

    return R({"{{fact:supplier.S37.pcf}}": Resolved(marker="{{fact:supplier.S37.pcf}}", kind="fact",
                                                     value=Decimal("1.07"), unit="tCO2e/t", label="pcf")})


def test_full_marker_without_number_gets_its_value() -> None:
    from storyteller.chat.facts import FactBook, finalise

    fin = finalise("The footprint is {{fact:supplier.S37.pcf}}.", FactBook(), _resolver())
    assert "1.07 tCO2e/t {{fact:supplier.S37.pcf}}" in fin.text and fin.report.ok


def test_repeated_unit_after_a_reference_is_dropped() -> None:
    from storyteller.chat.facts import FactBook, finalise

    fin = finalise("It is 1.07 tCO2e/t {{fact:supplier.S37.pcf}} tCO2e/t.", FactBook(), _resolver())
    assert fin.text.count("tCO2e/t") == 1 and fin.report.ok


def test_document_quote_counts_only_if_the_document_says_it() -> None:
    from storyteller.chat.citations import check_citations

    r = _resolver()
    ok = check_citations("The Q2 update reported 26,627,911 tCO2e [sustainability/Q2.md#Scope 3].", r)
    assert ok.ok and ok.citations[0].status == "document"
    bad = check_citations("The Q2 update reported 26,700,000 tCO2e [sustainability/Q2.md#Scope 3].", r)
    assert not bad.ok
    outdated = check_citations("The old note said 26,627,911 tCO2e [sustainability/archive/v2.md].", r)
    assert not outdated.ok


def test_the_model_is_told_the_project_scope_and_what_the_focus_is(ws) -> None:
    a, client = agent(ws, [message(text("The tender asks for the W-32DF figures."))])
    run(a, [], "What does the tender ask for?", project="T1", focus="document:sales/tender_request_NordShip.md")
    sent = client.calls[0]["messages"][0]["content"]
    assert sent.startswith("[Scope: this conversation is about project T1 (Tender T1: NordShip feeder newbuilding).")
    assert "K1 (NordShip AS, customer)" in sent and "W-32DF (product)" in sent
    assert "sales/tender_request_NordShip.md" in sent.split("[Focus:")[0]          # among the project's documents
    assert "[Focus: document sales/tender_request_NordShip.md: NordShip AS" in sent and "read_document" in sent
    assert sent.endswith("\nWhat does the tender ask for?")

    a, client = agent(ws, [message(text("It is a W-38 use-phase result."))])
    run(a, [], "What is this?", focus=f"trace:{ws.w38.trace_id}")
    sent = client.calls[0]["messages"][0]["content"]
    assert "[Scope" not in sent                                                    # company level: no scope line
    assert f"[Focus: calculation {ws.w38.trace_id}: module cat11_use_phase (" in sent and "get_summary" in sent
