"""Narratives (plan 5.7) on the real corpus with a scripted model: plan checks, claim guard, soft gate, PDF."""

from __future__ import annotations

import json

import pytest

from storyteller.chat.book import resolver_for
from storyteller.chat.consistency import Lexicon
from storyteller.chat.facts import FactBook
from storyteller.llm import FakeLLM
from storyteller.settings import load_settings
from storyteller.workspace import Workspace
from storyteller.writer.claims import ClaimGuard
from storyteller.writer.narrative import ApprovalBlocked, _Ctx

SETTINGS = load_settings()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not SETTINGS.workspace().corpus_path.exists(), reason="wartsilli-corpus not found")]

LOOKUP_PLAN = '{"route": "narrative", "calculations": [], "coverage": []}'


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws5")})
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest()
    return w


def ref_of(n: dict, marker_part: str) -> str:
    """F-number of the book marker containing ``marker_part`` (book order is deterministic)."""
    for i, m in enumerate(n["book"], 1):
        if marker_part in m:
            return f"F{i}"
    raise AssertionError(f"{marker_part} not in book {n['book']}")


def test_plan_draft_claim_guard_and_soft_gate(ws) -> None:
    ns = ws.narratives
    n = ns.create("Customer statement on W-32DF fuel efficiency", "customer", None, "jussi")
    # planner, then the content plan (bindings refer to the book built for W-32DF)
    ws._llm = FakeLLM([LOOKUP_PLAN, ('{"statements": [{"id": "c1", "kind": "value", "bindings": ["F6"], '
                                    '"intent": "test-bed SFOC at 75% load"}]}')])
    n = ns.plan(n["id"])
    assert n["status"] == "planned" and n["plan"][0]["bindings"] == ["F6"] and not n["plan_flags"]
    assert ref_of(n, "sfoc@75") == "F6"

    bad = ("At 75% load the W-32DF consumes {{F6}} on the test bed. "
           "The W-32DF is a zero-emission ready engine. In 2019 the value was {{F6}}.")
    ws._llm = FakeLLM([bad, bad])                       # the repair round does not fix it
    n = ns.draft(n["id"])
    assert "zero-emission" not in n["text"] and n["removed"][0]["claim"] == "C02"
    assert "183 g/kWh {{fact:product.W-32DF.sfoc@75}}" in n["text"]
    flags = n["consistency"]["flags"]
    assert [f["check"] for f in flags] == ["C5"]       # "In 2019" vs a 2025 value
    assert all(c["status"] == "ok" for c in n["citations"])

    ns.submit(n["id"], "", "anna")
    with pytest.raises(ApprovalBlocked) as e:
        ns.approve(n["id"], [], "heidi")
    assert [f["id"] for f in e.value.open_flags] == [flags[0]["id"]]
    with pytest.raises(ApprovalBlocked):
        ns.approve(n["id"], [{"flag_id": flags[0]["id"], "reason": "   "}], "heidi")   # a reason is required
    n = ns.approve(n["id"], [{"flag_id": flags[0]["id"], "reason": "historic value quoted on purpose"}], "heidi")
    assert n["status"] == "approved" and n["overrides"][0]["user"] == "heidi"
    assert n["consistency"]["flags"][0]["override"]["reason"] == "historic value quoted on purpose"
    row = ws.catalog.execute("SELECT * FROM audit WHERE action='narrative.approve' AND object_id=?",
                             (n["id"],)).fetchone()
    assert json.loads(row["details_json"])["overrides"][0]["flag_id"] == flags[0]["id"]
    assert ns.outdated(n["id"]) == []
    pdf = ns.export_pdf(n["id"])
    assert pdf.startswith(b"%PDF")


def test_plan_checks(ws) -> None:
    resolver = resolver_for(ws)
    book = FactBook()
    for m in ("{{fact:product.W-32DF.sfoc@75}}", "{{fact:assumption.container.load}}", "{{fact:supplier.S06.pcf}}"):
        book.add_marker(resolver, m)
    ctx = _Ctx(book, resolver, ClaimGuard(ws.entity_index), Lexicon.load(ws.profile.root))
    statements = [
        {"id": "c1", "kind": "change", "bindings": ["F1", "F3"], "intent": "SFOC change"},          # C2
        {"id": "c2", "kind": "value", "bindings": ["F2"], "intent": "container load is 65%"},       # C4
        {"id": "c3", "kind": "value", "bindings": ["F2"], "intent": "the methodology assumes 65%"},  # ok
        {"id": "c4", "kind": "value", "bindings": ["F9"], "intent": "x"},                            # binding
        {"id": "c5", "kind": "value", "bindings": [], "intent": "say the W-32DF is zero-emission ready"},  # claim
    ]
    got = {(f["statement"], f["check"]) for f in ws.narratives.check_plan(statements, ctx)}
    assert got == {("c1", "C2"), ("c2", "C4"), ("c4", "binding"), ("c5", "claim")}


def test_answer_uses_fact_references_and_sentence_checks(ws) -> None:
    """5.6 post-checks 3-4: answers expand {{Fn}}, render sources, and carry the consistency report."""
    ws._llm = FakeLLM(['{"route": "lookup", "calculations": [], "coverage": []}',
                       "The EPD value for Supplier F Oy is {{F1}}. In 2019 it was {{F1}}."])
    ans = ws.ask("What carbon footprint should be used for Supplier F Oy?", detect_project=False)
    assert "{{fact:supplier.S06.pcf}}" in ans.answer_marked
    assert "1.76 tCO2e/t [procurement/EPD_summary_S06.md]" in ans.answer
    assert ans.citation_ok is True and ans.consistency_ok is False
    assert [f["check"] for f in ans.consistency["flags"]] == ["C5"]
    ws._llm = FakeLLM()
