"""Phase 2 unit tests: globbing, header parsing, status derivation, chunking, aliases, project membership."""

from __future__ import annotations

from datetime import date

import pytest

from storyteller.db import CATALOG_SCHEMA, connect
from storyteller.entities.index import EntityIndex
from storyteller.ingest.catalog import CatalogDoc, chunk_text, derive_status, parse_header, series_key
from storyteller.ingest.loaders import LoadedFile, parse_email
from storyteller.profile import DocType, glob_match, load_profile
from storyteller.projects.index import add_member, exclude_member, members, recompute_rule_members
from storyteller.settings import REPO_ROOT

PROFILE = load_profile(REPO_ROOT / "profiles" / "wartsilli")


@pytest.mark.parametrize("path, pattern, ok", [
    ("procurement/EPD_summary_S05.md", "procurement/**/EPD_summary_*.md", True),
    ("procurement/archive/EPD_summary_S24_2021.md", "procurement/**/EPD_summary_*.md", True),
    ("procurement/email_S05_footprint.eml", "procurement/**/EPD_summary_*.md", False),
    ("procurement/questionnaires/S06_carbon_questionnaire.xlsx", "procurement/*.xlsx", False),
    ("sustainability/archive/methodology_note_cat11_v2.md", "sustainability/**", True),
    ("sales/tender_request_NordShip.md", "sales/*NordShip*", True),
])
def test_glob_match(path: str, pattern: str, ok: bool) -> None:
    assert glob_match(path, pattern) is ok


def _doc(id, doc_type, *, main=None, version=None, d=None, valid=None, title=None, series=None) -> CatalogDoc:
    return CatalogDoc(id=id, path=id, format="md", doc_type=doc_type, doc_type_by="rule", is_table=False,
                      title=title, author=None, doc_date=d, version=version, valid_until=valid,
                      main_entity=main, series=series, archived_location="archive/" in id)


def test_version_comes_from_title_only() -> None:
    dt = DocType(id="methodology_note", header=["author", "date", "version"])
    f = LoadedFile("x.md", "md", "# Methodology note: Cat 11 (v2)\n\nAuthor: A B, Analyst\nDate: 2024-03-15\n\n"
                   "| Version | v4 planned |\nWe moved from v1 to v2; v3 is in review.")
    h = parse_header(f, dt)
    assert (h["version"], h["doc_date"], h["author"]) == ("2", date(2024, 3, 15), "A B, Analyst")
    assert series_key(h["title"]) == "methodology note: cat 11"


def test_valid_until_only_where_declared() -> None:
    text = "# Re: footprint\n\nThe EPD value is valid until 2027-12-31."
    assert parse_header(LoadedFile("e.eml", "eml", text), DocType(id="e", header=["date"]))["valid_until"] is None
    assert parse_header(LoadedFile("e.md", "md", text), DocType(id="epd", header=["valid_until"]))[
        "valid_until"] == date(2027, 12, 31)


def test_email_headers() -> None:
    h, body = parse_email("X-Synthetic: test\n\nFrom: Laura M, Buyer\nTo: X\nDate: 2025-10-09 08:40\n"
                          "Subject: Re: data\n\nDear Sofia,\nBody.")
    assert h["From"] == "Laura M, Buyer" and h["Subject"] == "Re: data" and body.startswith("Dear Sofia")


def test_status_expired_superseded_current() -> None:
    old = _doc("procurement/archive/EPD_summary_S24_2021.md", "epd", main="S24", d=date(2021, 7, 1),
               valid=date(2024, 6, 30))
    new = _doc("procurement/EPD_summary_S24.md", "epd", main="S24", d=date(2025, 3, 10), valid=date(2027, 1, 1))
    v2 = _doc("sustainability/archive/m_v2.md", "methodology_note", version="2", d=date(2024, 3, 15), series="m")
    v3 = _doc("sustainability/m_v3.md", "methodology_note", version="3", d=date(2025, 9, 30), series="m")
    s12 = _doc("sustainability/m_s12.md", "methodology_note", d=date(2025, 10, 1), series="other")
    q1 = _doc("sustainability/Q1.md", "management_update", d=date(2025, 4, 1))
    q3 = _doc("sustainability/Q3.md", "management_update", d=date(2025, 11, 1))
    derive_status([old, new, v2, v3, s12, q1, q3], PROFILE)
    assert old.status == "expired" and old.superseded_by == new.id and "2024-06-30" in old.status_reason
    assert new.status == "current"
    assert v2.status == "superseded" and v2.superseded_by == v3.id and "v3 replaces v2" in v2.status_reason
    assert v3.status == s12.status == "current"            # different series
    assert q1.status == q3.status == "current"             # updates for different periods never supersede


def test_chunks_carry_headings_and_respect_size() -> None:
    text = "# Title\n\n## Section A\n\n" + "\n\n".join(f"Paragraph {i} " + "x" * 300 for i in range(8))
    chunks = chunk_text(text, 1200, 200)
    assert len(chunks) > 1 and all(len(c) <= 1800 for _, c in chunks)
    assert chunks[0][0] in ("Title", "Section A") and chunks[-1][0] == "Section A"


def test_aliases_and_longest_match() -> None:
    idx = EntityIndex([" Oy"])
    idx.add("S01", "supplier", "Supplier A Oy")
    idx.add("S40", "supplier", "Supplier AN Oy")
    idx.add("W-38", "product")
    idx.add("K3", "customer", "Aurora Cruises Oy", ["Aurora"])
    idx.add("V03", "vessel", "Aurora Spirit")
    m = idx.find_mentions("Supplier AN and Supplier A Oy; the W38 on Aurora Spirit for Aurora Cruises.")
    assert m == {"S40": 1, "S01": 1, "W-38": 1, "V03": 1, "K3": 1}
    assert idx.resolve("supplier a") == "S01" and idx.resolve("NordShip") is None


def test_ambiguous_alias_is_ignored() -> None:
    idx = EntityIndex()
    idx.add("X1", "vessel", "Polaris")
    idx.add("X2", "customer", "Polaris")
    assert idx.find_mentions("Polaris") == {}


def test_manual_exclusion_survives_recompute(tmp_path) -> None:
    con = connect(tmp_path / "c.sqlite", CATALOG_SCHEMA)
    docs = [_doc("sales/tender_request_NordShip.md", "tender_request"), _doc("sales/other.md", "other")]
    for d in docs:
        d.status = "current"
    recompute_rule_members(con, PROFILE, docs, [])
    assert "sales/tender_request_NordShip.md" in {m["object_id"] for m in members(con, "T1", "document")}
    exclude_member(con, "T1", "document", "sales/tender_request_NordShip.md", "not part of this bid", "anna")
    add_member(con, "T1", "document", "sales/other.md", "pricing context", "anna")
    recompute_rule_members(con, PROFILE, docs, [])
    ids = {m["object_id"]: m["origin"] for m in members(con, "T1", "document")}
    assert "sales/tender_request_NordShip.md" not in ids and ids["sales/other.md"] == "manual"
    with pytest.raises(ValueError):
        add_member(con, "T1", "document", "x", "  ", "anna")
