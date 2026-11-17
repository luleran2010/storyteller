"""Phase 4 unit tests: resolution with plausibility, tolerance, conflicts, project scope, overrides,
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
from storyteller.projects.assumptions import split_project_facts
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


def test_project_assumption_applies_only_in_its_project(con) -> None:
    add_manual_fact(con, "assumption.container.hours", "5200", "h/yr", "Customer operating profile", "anna",
                    project="T1")
    store = FactStore(con, PROFILE)
    company, t1, t2 = (store.get("assumption.container.hours", project=p) for p in (None, "T1", "T2"))
    assert company.value == D(6000) and t2.value == D(6000) and company.qualifiers.project is None
    assert t1.value == D(5200) and t1.qualifiers.basis == "project_assumption" and t1.qualifiers.project == "T1"
    assert "overridden for project T1" in t1.alternatives[-1].reason
    # attributes without project_override ignore project values (decision 9.2-8)
    add_manual_fact(con, "supplier.S06.pcf", "9.9", "tCO2e/t", "should not apply", "anna", project="T1")
    assert FactStore(con, PROFILE).get("supplier.S06.pcf", project="T1").value == D("1.76")
    actions = [r["action"] for r in con.execute("SELECT action FROM audit ORDER BY id")]
    assert actions == ["project_assumption.set", "project_assumption.set"]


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


def test_tender_request_values_move_to_the_project(con) -> None:
    store = FactStore(con, PROFILE)
    tender = fact("assumption.container.hours", "5200", "h/yr", DOCS[7][0], basis="assumption")
    other = fact("supplier.S06.pcf", "2.0", "tCO2e/t", DOCS[7][0])
    out = split_project_facts(PROFILE, [tender, other], {DOCS[7][0]: "tender_request"},
                              {DOCS[7][0]: {"T1"}}, store)
    moved = [f for f in out if f.project_id]
    assert [(f.key, f.project_id, f.qualifiers["basis"]) for f in moved] == [
        ("assumption.container.hours", "T1", "project_assumption")]
    assert any(f.key == "supplier.S06.pcf" and f.project_id is None for f in out)   # not overridable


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
