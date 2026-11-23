"""Phase 2 acceptance on the real stage-137 corpus (fake embeddings, no LLM). Skipped without the corpus."""

from __future__ import annotations

import pytest

from storyteller.db import CATALOG_SCHEMA, connect
from storyteller.guard import is_forbidden, watch_opens
from storyteller.ingest.pipeline import build_catalog
from storyteller.llm import FakeLLM
from storyteller.orchestrator.retrieval import Retriever
from storyteller.profile import load_profile
from storyteller.projects.index import members
from storyteller.settings import load_settings

WS = load_settings().workspace()
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not WS.corpus_path.exists(), reason="wartsilli-corpus not found")]

# Hand-checked T1 members (until truth/projects.json exists, plan 9.3)
T1_DOCUMENTS = {
    "fleet/service_reports/V11_service_report_2025.md",
    "fleet/telemetry/V11_Saimaa_Runner_2025.csv",
    "meetings/2025-08-21_assumptions_workshop.txt",
    "meetings/2025-11-13_tender_kickoff_NordShip.txt",
    "rnd/FAT_report_W-32DF.md",
    "rnd/testbed_W-32DF_FAT.csv",
    "sales/deliveries_2025.xlsx",
    "sales/email_customer_W-32DF_offer.eml",
    "sales/tender_answer_NordShip_DRAFT.md",
    "sales/tender_request_NordShip.md",
    "sustainability/claim_register.xlsx",
    "sustainability/methodology_note_cat11_v3.md",
}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    profile = load_profile(WS.profile)
    con = connect(tmp_path_factory.mktemp("cat") / "catalog.sqlite", CATALOG_SCHEMA)
    with watch_opens() as opened:
        docs, idx, _ = build_catalog(con, WS.corpus_path, profile, FakeLLM())
    return con, profile, {d.id: d for d in docs}, idx, opened


def test_ingest_reads_no_forbidden_path(built) -> None:
    *_, opened = built
    assert not [p for p in opened if is_forbidden(p)]


def test_archived_epds_expired_and_v2_superseded(built) -> None:
    _, _, docs, _, _ = built
    for f in ("procurement/archive/EPD_summary_S24_2021.md", "procurement/archive/EPD_summary_S31_2021.md"):
        assert docs[f].status == "expired", docs[f].status_reason
    v2 = docs["sustainability/archive/methodology_note_cat11_v2.md"]
    assert v2.status == "superseded" and v2.superseded_by == "sustainability/methodology_note_cat11_v3.md"
    assert docs["sustainability/methodology_note_cat11_v3.md"].status == "current"
    assert sum(d.status != "current" for d in docs.values()) == 3


def test_every_file_typed_by_rule(built) -> None:
    _, _, docs, _, _ = built
    assert {d.doc_type_by for d in docs.values()} == {"rule"}
    assert not [d.id for d in docs.values() if d.doc_type == "other"]


def test_entities_and_aliases(built) -> None:
    _, _, _, idx, _ = built
    assert idx.resolve("Supplier E") == "S05" and idx.resolve("Hanse Feeder") == "V05"
    assert idx.resolve("Merchant - Container") == "container" and idx.resolve("container vessels") == "container"
    assert idx.resolve("Energy - Baseload") == "power_plant"
    assert ("V20", "engine_type", "W-38") in idx.relations
    counts = {t: sum(e.type == t for e in idx.entities.values()) for t in ("supplier", "vessel", "product", "facility")}
    assert counts == {"supplier": 40, "vessel": 20, "product": 10, "facility": 6}


def test_q10_both_epds_retrieved_with_status(built) -> None:
    con, profile, _, idx, _ = built
    r = Retriever(con, profile, idx, FakeLLM()).search("Which EPD value is valid for Supplier AE Oy?")
    assert r.entities == ["S31"]
    status = {h.doc_id: h.status for h in r.hits}
    assert status.get("procurement/EPD_summary_S31.md") == "current"
    assert status.get("procurement/archive/EPD_summary_S31_2021.md") == "expired"
    ranked = [h.doc_id for h in r.hits]
    assert ranked.index("procurement/EPD_summary_S31.md") < ranked.index("procurement/archive/EPD_summary_S31_2021.md")


def test_project_detection_and_boost(built) -> None:
    con, profile, _, idx, _ = built
    retr = Retriever(con, profile, idx, FakeLLM())
    r = retr.search("What running hours does the T1 tender assume?")
    assert r.project == "T1" and r.project_detected
    assert all(h.in_project is not None for h in r.hits)
    strict = retr.search("running hours", project="T1", scope_mode="strict")
    assert strict.hits and all(h.in_project for h in strict.hits)


def test_t1_members_match_hand_checked_list(built) -> None:
    con, *_ = built
    docs = {m["object_id"] for m in members(con, "T1", "document")}
    assert docs == T1_DOCUMENTS
    assert {m["object_id"] for m in members(con, "T1", "entity")} == {"K1", "W-32DF"}
