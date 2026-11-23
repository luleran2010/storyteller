"""Phase 4 unit tests: resolution with plausibility, tolerance, conflicts, overrides,
LLM extraction validation and the issue lifecycle. A small in-memory catalog, the real profile rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from storyteller.db import CATALOG_SCHEMA, connect
from storyteller.entities.index import EntityIndex
from storyteller.facts.extract import Fact
from storyteller.facts.issues import ISSUES_SCHEMA, Issue, compute_issues, resolve_issue, sync_issues
from storyteller.facts.llm_extract import LLMExtractor
from storyteller.facts.store import FACTS_SCHEMA, FactStore, add_manual_fact, remove_manual_fact, save_facts
from storyteller.ingest.catalog import CatalogDoc
from storyteller.llm import FakeLLM
from storyteller.profile import load_profile
from storyteller.settings import REPO_ROOT

PROFILE = load_profile(REPO_ROOT / "profiles" / "wartsilli")
DOCS = [  # id, doc_type, status, version, date
    ("procurement/EPD_summary_S06.md", "epd", "current", None, "2025-03-10"),
    ("procurement/questionnaires/S06_carbon_questionnaire.xlsx", "questionnaire", "current", None, None),
    ("procurement/questionnaires/S25_carbon_questionnaire.xlsx", "questionnaire", "current", None, None),
    ("procurement/EPD_summary_S25.md", "epd", "current", None, "2025-03-10"),
    ("procurement/archive/EPD_summary_S31_2021.md", "epd", "expired", None, "2021-07-01"),
    ("procurement/EPD_summary_S31.md", "epd", "current", None, "2025-03-10"),
    ("sustainability/methodology_note_cat11_v3.md", "methodology_note", "current", "3", "2025-09-30"),
    ("sales/tender_request_NordShip.md", "tender_request", "current", None, "2025-11-10"),
]


def fact(key, value, unit, doc, by="rule:test", **q) -> Fact:
    return Fact(key, value, unit, False, doc, None, f"{key}: {value}", by, q)


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "c.sqlite", CATALOG_SCHEMA + FACTS_SCHEMA + ISSUES_SCHEMA)
    for doc_id, dt, status, version, d in DOCS:
        c.execute("INSERT INTO documents(id, path, format, doc_type, doc_type_by, is_table, doc_date, version, status,"
                  " status_reason, content_hash, text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (doc_id, doc_id, "md", dt, "rule", 0, d, version, status, status, "h", ""))
    save_facts(c, [
        fact("supplier.S06.pcf", "1.76", "tCO2e/t", DOCS[0][0]),
        fact("supplier.S06.pcf", "2.11", "tCO2e/t", DOCS[1][0]),
        fact("supplier.S25.pcf", "1200", "tCO2e/t", DOCS[2][0]),
        fact("supplier.S25.pcf", "1.2", "tCO2e/t", DOCS[3][0]),
        fact("supplier.S31.pcf", "1.95", "tCO2e/t", DOCS[4][0]),
        fact("supplier.S31.pcf", "1.73", "tCO2e/t", DOCS[5][0]),
        fact("assumption.container.hours", "6000", "h/yr", DOCS[6][0], basis="assumption"),
    ])
    return c


def test_epd_wins_and_questionnaire_is_a_conflict(con) -> None:
    r = FactStore(con, PROFILE).get("supplier.S06.pcf")
    assert r.value == D("1.76") and r.rule == "supplier.pcf"
    (alt,) = r.alternatives
    assert alt.value == D("2.11") and "epd preferred over questionnaire" in alt.reason
    assert [f.value for f in r.conflicts] == ["2.11"]


def test_implausible_value_loses_with_kg_diagnosis(con) -> None:
    store = FactStore(con, PROFILE)
    r = store.get("supplier.S25.pcf")
    assert r.value == D("1.2") and not r.conflicts
    (f, diag), = r.implausible
    assert f.value == "1200" and "probably kg/t labelled as t/t (would be 1.2 tCO2e/t)" in diag
    assert r.alternatives[0].reason.startswith("implausible:")


def test_expired_source_is_an_alternative_not_a_conflict(con) -> None:
    r = FactStore(con, PROFILE).get("supplier.S31.pcf")
    assert r.value == D("1.73") and not r.conflicts
    assert r.alternatives[0].evidence.status == "expired"


def test_tolerance_counts_close_values_as_agreeing(con) -> None:
    save_facts(con, [fact("supplier.S99.pcf", "1.76", "tCO2e/t", DOCS[0][0]),
                     fact("supplier.S99.pcf", "1.77", "tCO2e/t", DOCS[1][0])])   # within rel 1% -> agrees
    r = FactStore(con, PROFILE).get("supplier.S99.pcf")
    assert not r.conflicts and len(r.evidence) == 2


def test_manual_override_wins_needs_reason_and_is_audited(con) -> None:
    with pytest.raises(ValueError):
        add_manual_fact(con, "supplier.S06.pcf", "1.80", "tCO2e/t", " ", "heidi")
    add_manual_fact(con, "supplier.S06.pcf", "1.80", "tCO2e/t", "Supplier sent corrected EPD", "heidi")
    r = FactStore(con, PROFILE).get("supplier.S06.pcf")
    assert r.value == D("1.80") and r.evidence[0].source == "manual entry" and not r.conflicts
    assert remove_manual_fact(con, "supplier.S06.pcf", "corrected EPD arrived", "heidi")
    assert FactStore(con, PROFILE).get("supplier.S06.pcf").value == D("1.76")
    save_facts(con, [])        # re-ingest keeps manual entries, replaces derived ones
    add_manual_fact(con, "supplier.S06.pcf", "1.80", "tCO2e/t", "again", "heidi")
    save_facts(con, [fact("supplier.S06.pcf", "1.76", "tCO2e/t", DOCS[0][0])])
    assert FactStore(con, PROFILE).get("supplier.S06.pcf").value == D("1.80")


def test_a_project_has_the_issues_its_documents_induce() -> None:
    from storyteller.projects.scope import issue_projects

    docs = {"a.md": {"P"}, "b.md": {"P"}, "c.md": {"Q"}, "d.md": {"P", "Q"}}

    def conflict(*vals):
        win, *comp = vals
        return {"winner": {"value": win[1], "unit": "t", "doc": win[0]},
                "competing": [{"value": v, "unit": "t", "doc": d} for d, v in comp], "rule": "default"}

    # two of P's documents disagree: P's issue; Q has one side only
    assert issue_projects("conflict", conflict(("a.md", "1.0"), ("b.md", "2.0"), ("c.md", "3.0")), docs, PROFILE) == {
        "P": ["a.md", "b.md"]}
    # P's documents on the same side (within the rule's tolerance) do not conflict with each other
    assert issue_projects("conflict", conflict(("c.md", "1.0"), ("a.md", "2.0"), ("b.md", "2.001")), docs, PROFILE) == {}
    assert issue_projects("conflict", conflict(("c.md", "1.0"), ("d.md", "2.0")), docs, PROFILE) == {"Q": ["c.md", "d.md"]}
    # any other issue: the projects of its document
    assert issue_projects("plausibility", {"doc": "d.md"}, docs, PROFILE) == {"P": ["d.md"], "Q": ["d.md"]}
    assert issue_projects("coverage", {"doc": "x.md"}, docs, PROFILE) == {}


def test_issue_lifecycle(con) -> None:
    store = FactStore(con, PROFILE)
    issues = compute_issues(store, [])
    ids = {i.id for i in issues}
    assert "conflict:supplier.S06.pcf" in ids
    assert "plausibility:supplier.S25.pcf:procurement/questionnaires/S25_carbon_questionnaire.xlsx" in ids
    assert not any("S31" in i for i in ids)
    assert sync_issues(con, issues)["new"] == len(issues)
    resolve_issue(con, "conflict:supplier.S06.pcf", "Questionnaire is an internal estimate", "heidi")
    assert sync_issues(con, compute_issues(store, []))["reopened"] == 0          # same data: stays resolved
    save_facts(con, [*store.facts["supplier.S06.pcf"], fact("supplier.S06.pcf", "2.30", "tCO2e/t", DOCS[1][0])])
    assert sync_issues(con, compute_issues(FactStore(con, PROFILE), []))["reopened"] == 1   # data changed
    counts = sync_issues(con, [Issue("x", "conflict", "low", "x")])
    assert counts["closed"] >= 1
    row = con.execute("SELECT * FROM issues WHERE id='conflict:supplier.S06.pcf'").fetchone()
    assert row["status"] == "resolved" and row["resolution"] == "no longer detected"


def _doc(text: str) -> CatalogDoc:
    return CatalogDoc(id="procurement/email_S01_footprint.eml", path="", format="eml", doc_type="supplier_email",
                      doc_type_by="rule", is_table=False, title=None, author=None, doc_date=date(2025, 10, 9),
                      version=None, valid_until=None, main_entity="S01", content_hash="abc", text=text)


def test_llm_extraction_keeps_only_verbatim_values(tmp_path) -> None:
    idx = EntityIndex()
    idx.add("S01", "supplier", "Supplier A Oy")
    text = "Dear Laura,\nThe cradle-to-gate carbon footprint for these components is 1.55 tCO2e/t.\nRegards"
    reply = ('{"items": ['
             '{"attribute": "pcf", "entity": "S01", "value": 1.55, "unit": "tCO2e/t", '
             '"quote": "the cradle-to-gate  carbon footprint for these components is 1.55 tCO2e/t"},'
             '{"attribute": "pcf", "entity": "S01", "value": 1.31, "unit": "tCO2e/t", '
             '"quote": "The EPD states 1.31 tCO2e/t"},'
             '{"attribute": "pcf", "entity": "S01", "value": 2.0, "unit": "tCO2e/t", '
             '"quote": "The cradle-to-gate carbon footprint for these components is 1.55 tCO2e/t."}]}')
    llm = FakeLLM([reply])
    ex = LLMExtractor(llm, PROFILE, idx, tmp_path, "m")
    facts = ex.extract(_doc(text))
    assert [(f.key, f.value, f.extracted_by) for f in facts] == [("supplier.S01.pcf", "1.55", "llm")]
    assert sorted(r["reason"] for r in ex.rejected) == ["quote not found verbatim in the document",
                                                        "value does not appear in the quote"]
    ex.save()
    again = LLMExtractor(FakeLLM(), PROFILE, idx, tmp_path, "m").extract(_doc(text))   # served from the cache
    assert [f.value for f in again] == ["1.55"]
