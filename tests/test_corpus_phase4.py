"""Phase 4 acceptance on the real corpus: issues, rule 6 and detection recall.

The workspace is built with the stand-in model. LLM extraction runs from the real workspace's extraction
cache when it exists (no model calls); without it, the email-based checks are skipped.
"""

from __future__ import annotations

import json
import shutil
from decimal import Decimal as D

import pytest

from storyteller.facts.issues import issues_for
from storyteller.facts.store import add_manual_fact
from storyteller.llm import FakeLLM
from storyteller.projects.index import exclude_member
from storyteller.projects.scope import project_facts
from storyteller.settings import load_settings
from storyteller.workspace import Workspace

SETTINGS = load_settings()
REAL = SETTINGS.workspace()
CACHE = REAL.cache_dir / "llm_extract.json"
pytestmark = [pytest.mark.corpus, pytest.mark.skipif(not REAL.corpus_path.exists(), reason="wartsilli-corpus not found")]
DEFECTS = REAL.corpus_path.parent / "eval" / "defects.json"     # offline test only (plan 7), never at runtime


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    data = tmp_path_factory.mktemp("ws4")
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": data})
    if CACHE.exists():
        (data / "cache").mkdir()
        shutil.copy(CACHE, data / "cache" / "llm_extract.json")
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest(extract_with_llm=True)
    return w


def ids(ws, **kw) -> set[str]:
    return {i["id"] for i in issues_for(ws.catalog, **kw)}


def test_questionnaire_conflicts_epd_wins(ws) -> None:
    for s in ("S06", "S21", "S30", "S37"):
        assert f"conflict:supplier.{s}.pcf" in ids(ws), s
    r = ws.facts.get("supplier.S06.pcf")
    assert r.value == D("1.76") and r.alternatives[0].value == D("2.11")


def test_unit_mismatches_flagged_and_epd_used(ws) -> None:
    plaus = ids(ws, type="plausibility")
    for s in ("S12", "S25"):
        assert any(f"supplier.{s}.pcf" in i for i in plaus), s
        r = ws.facts.get(f"supplier.{s}.pcf")
        assert r.winner.doc_id == f"procurement/EPD_summary_{s}.md"
        assert "probably kg/t" in r.implausible[0][1]


def test_service_report_contradicting_telemetry(ws) -> None:
    r = ws.facts.get("vessel.V11.avg_load")
    assert r.winner.doc_id.startswith("fleet/telemetry/V11_") and r.value == D("63.2")   # one decimal, as the monthly telemetry
    assert r.conflicts[0].doc_id == "fleet/service_reports/V11_service_report_2025.md"
    assert ws.facts.get("vessel.V20.avg_load").conflicts == []   # its service report agrees


def test_claim_usage_and_missing_context(ws) -> None:
    claims = ids(ws, type="unsupported_claim")
    assert claims == {"unsupported_claim:C02:sales/email_customer_K3_W-32DF.eml",
                      "unsupported_claim:C02:sales/email_customer_W-32DF_offer.eml"}   # the Kvarken draft rejects it
    assert ids(ws, type="missing_context") == {"missing_context:rnd/testbed_W-14_FAT.csv",
                                               "missing_context:rnd/testbed_W-31_FAT.csv"}


@pytest.mark.skipif(not CACHE.exists(), reason="no LLM extraction cache in the real workspace")
def test_email_conflicts_from_llm_extraction(ws) -> None:
    for s in ("S01", "S02", "S03"):
        assert f"conflict:supplier.{s}.pcf" in ids(ws), s
    load = ws.facts.get("assumption.container.load")
    assert load.value == D(65)
    assert {f.doc_id for f in load.conflicts} == {"sales/email_customer_K6_W-32DF.eml",
                                                  "sales/email_customer_W-32DF_offer.eml"}
    assert not [i for i in ids(ws) if "power_plant" in i or "cruise" in i]   # no false segment conflicts


def test_rule6_project_traces_stay_out_of_company_figures(ws) -> None:
    """Rule 6: a run in a project's scope uses the company values but is kept apart from company-level figures."""
    params = {"product": "W-32DF", "segment": "container"}
    company = ws.runner.run("cat11_use_phase", params)
    t1 = ws.runner.run("cat11_use_phase", params, project="T1")
    assert t1.trace_id != company.trace_id and t1.trace.qualifiers.project == "T1"
    assert t1.trace["hours"].value == company.trace["hours"].value == D(6000)
    assert t1.headline["co2e_total"].value == company.headline["co2e_total"].value

    reported = ws.traces.reported()
    assert reported and all(r["project_id"] is None for r in reported)
    assert t1.trace_id not in {r["trace_id"] for r in reported}

    # a changed value reaches both
    add_manual_fact(ws.catalog, "assumption.container.hours", "5000", "h/yr", "revised profile (test value)", "test")
    ws.__dict__.pop("facts", None)
    ws.__dict__.pop("runner", None)
    stale = ws.traces.mark_stale(ws.runner.current_hash)
    assert t1.trace_id in stale and company.trace_id in stale


def test_project_facts_and_issues_come_from_its_documents(ws) -> None:
    key, note = "assumption.container.load", "sustainability/methodology_note_cat11_v3.md"
    assert note in project_facts(ws.facts, ws.catalog, "AR2025")[key]
    assert not ws.catalog.execute("SELECT 1 FROM project_members WHERE object_kind IN ('fact', 'issue')").fetchone()
    with pytest.raises(ValueError):          # a fact is not a member: it comes and goes with its document
        exclude_member(ws.catalog, "AR2025", "fact", key, "not needed in the report", "test")
    # the load conflict is between the methodology note and customer emails: only one side is an AR2025 document
    assert f"conflict:{key}" in {r["id"] for r in issues_for(ws.catalog)}
    assert f"conflict:{key}" not in {r["id"] for r in issues_for(ws.catalog, project="AR2025", profile=ws.profile)}
    # T1's documents use an unapproved claim: that issue is T1's
    assert any(r["type"] == "unsupported_claim" for r in issues_for(ws.catalog, project="T1", profile=ws.profile))

    # excluding the document takes its facts out of the project
    row = ws.catalog.execute("SELECT * FROM project_members WHERE project_id='AR2025' AND object_kind='document' "
                             "AND object_id=?", (note,)).fetchone()
    exclude_member(ws.catalog, "AR2025", "document", note, "not in the report", "test")
    try:
        assert note not in project_facts(ws.facts, ws.catalog, "AR2025").get(key, [])
    finally:
        with ws.catalog:
            ws.catalog.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)", tuple(row))


@pytest.mark.skipif(not DEFECTS.exists(), reason="defects.json not found")
def test_detection_recall_against_planted_defects(ws) -> None:
    """Offline recall test (plan 7): every planted defect that is a data problem is detected."""
    all_issues = list(ws.catalog.execute("SELECT * FROM issues WHERE status='open'"))
    docs = {r["id"]: dict(r) for r in ws.catalog.execute("SELECT id, status, main_entity, doc_type FROM documents")}

    def competing(i) -> set[str]:
        d = json.loads(i["details_json"])
        return {c["doc"] for c in d.get("competing", [])} | ({d["doc"]} if "doc" in d else set())

    def detected(dft: dict) -> bool:
        t, target, path = dft["type"], dft.get("target"), dft.get("path")
        if t == "conflicting_value":
            return any(i["type"] == "conflict" and ((target and f".{target}." in (i["fact_key"] or ""))
                                                    or (path and path in competing(i))) for i in all_issues)
        if t == "unit_mismatch":
            return any(i["type"] == "plausibility" and f".{target}." in i["fact_key"] for i in all_issues)
        if t == "missing_context":
            return any(i["type"] == "missing_context" and i["entity_id"] == target for i in all_issues)
        if t == "coverage_gap":
            return any(i["type"] == "coverage" and i["entity_id"] == target for i in all_issues)
        if t == "unsupported_claim":
            return any(i["type"] == "unsupported_claim" and ((path and path in competing(i)) or
                       (target and f"_{target}_" in i["id"])) for i in all_issues)
        if t == "outdated_version":
            if path and docs.get(path, {}).get("status") in ("expired", "superseded"):
                return True                        # an outdated document: caught by the catalog status
            if path or (target or "").startswith("K"):
                needle = path or f"email_customer_{target}_"
                return any(i["type"] == "conflict" and any(needle in c for c in competing(i)) for i in all_issues)
            return any(d["main_entity"] == target and d["doc_type"] == "epd" and d["status"] == "expired"
                       for d in docs.values())
        if t == "superseded_document":
            return docs.get(path, {}).get("status") == "superseded"
        return False   # tacit_only, incomplete_claim: not data issues (retrieval, claim guard in phase 5)

    defects = json.loads(DEFECTS.read_text(encoding="utf-8"))
    needs_llm = lambda d: (d.get("path") or "").endswith(".eml") or d.get("target") in ("S02", "S03", "K6")
    checkable = [d for d in defects if d["type"] not in ("tacit_only", "incomplete_claim")
                 and (CACHE.exists() or not needs_llm(d))]
    missed = [d for d in checkable if not detected(d)]
    assert not missed, missed
    assert len(checkable) >= (22 if CACHE.exists() else 15)
