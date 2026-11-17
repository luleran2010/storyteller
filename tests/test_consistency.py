"""Sentence consistency checks (plan 5.10): fixture recall/precision per check and unit tests."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from storyteller.chat.citations import check_citations
from storyteller.chat.consistency import CHECKS, default_checker, split_sentences
from storyteller.chat.facts import FactBook, finalise, render_citations
from storyteller.chat.markers import DictResolver, Resolved

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "consistency" / "fixtures.json").read_text(encoding="utf-8"))


def resolver() -> DictResolver:
    table = {}
    for marker, m in FIXTURES["markers"].items():
        table[marker] = Resolved(marker=marker, kind=m["kind"], value=Decimal(m["value"]), unit=m["unit"],
                                 label=m["label"], mode=m.get("mode", "value"), qualifiers=m["qualifiers"],
                                 status=m.get("status", "current"), sources=m.get("sources", ["docs/doc.md"]),
                                 step_kind=m.get("step_kind"), is_change=m.get("is_change", False))
    return DictResolver(table)


CHECKER = default_checker()


def flags_for(text: str) -> set[str]:
    report = check_citations(text, resolver())
    assert all(c.status != "unknown" for c in report.citations), [c.message for c in report.citations]
    return {f.check for f in CHECKER.check(text, report).flags}


def test_fixture_set_is_large_enough() -> None:
    cases = FIXTURES["cases"]
    assert len(cases) >= 60
    for check in CHECKS:
        assert sum(check in c["expect"] for c in cases) >= 5, check
    assert sum(not c["expect"] for c in cases) >= 30


def test_recall_and_precision_per_check() -> None:
    stats = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CHECKS}
    details = []
    for case in FIXTURES["cases"]:
        got, want = flags_for(case["text"]), set(case["expect"])
        for c in CHECKS:
            if c in got and c in want:
                stats[c]["tp"] += 1
            elif c in got:
                stats[c]["fp"] += 1
                details.append(f"false {c}: {case['id']}")
            elif c in want:
                stats[c]["fn"] += 1
                details.append(f"missed {c}: {case['id']}")
    for c in CHECKS:
        s = stats[c]
        recall = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 1.0
        precision = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 1.0
        assert recall >= 0.9 and precision >= 0.95, (c, recall, precision, details)


def test_correct_sentences_false_flag_rate_below_5_percent() -> None:
    ok = [c for c in FIXTURES["cases"] if not c["expect"]]
    false = [c["id"] for c in ok if flags_for(c["text"])]
    assert len(false) / len(ok) < 0.05, false


def test_flag_ids_are_stable_and_offsets_cover_the_sentence() -> None:
    text = ("Scope 1 emissions were 18,594 tCO2e {{s12:a1::scope1_total}}. "
            "In 2024, Scope 1 emissions were 18,594 tCO2e {{s12:a1::scope1_total}}.")
    r1 = CHECKER.check(text, check_citations(text, resolver()))
    r2 = CHECKER.check(text, check_citations(text, resolver()))
    assert [f.model_dump() for f in r1.flags] == [f.model_dump() for f in r2.flags]
    (f,) = r1.flags
    assert f.id == "s2-C5" and text[f.start:f.end].startswith("In 2024") and not r1.ok


def test_sentence_split_keeps_markers_and_decimals() -> None:
    text = "The value is 1.76 tCO2e/t {{fact:supplier.S06.pcf}}. Next one, e.g. W-38.\n- bullet {{x::y.z}} end"
    spans = [text[s:e] for s, e in split_sentences(text)]
    assert spans == ["The value is 1.76 tCO2e/t {{fact:supplier.S06.pcf}}.", "Next one, e.g. W-38.",
                     "- bullet {{x::y.z}} end"]


def test_approved_claim_text_is_not_reframed() -> None:
    checker = default_checker(approved_claims=["At 75% load, W-32DF uses 3.7% less fuel than W-26"])
    text = "At 75% load, W-32DF uses 3.7% less fuel than W-26 {{fact:supplier.S06.pcf}}."
    assert checker.check(text, check_citations(text, resolver())).ok


def test_factbook_expands_references_and_renders_sources() -> None:
    r = resolver()
    book = FactBook()
    ref = book.add(r.resolve("{{fact:supplier.S06.pcf}}"))
    fin = finalise(f"The EPD gives {{{{{ref}}}}} for Supplier F.", book, r)
    assert fin.text == "The EPD gives 1.76 tCO2e/t {{fact:supplier.S06.pcf}} for Supplier F."
    assert fin.report.ok
    auto = finalise("Scope 1 was 18,594 tCO2e.", _book_with(r, "{{s12:a1::scope1_total}}"), r)
    assert "{{s12:a1::scope1_total}}" in auto.text and auto.auto_cited == 1 and auto.report.ok
    assert render_citations(fin.text, r) == "The EPD gives 1.76 tCO2e/t [docs/doc.md] for Supplier F."


def _book_with(r, marker) -> FactBook:
    b = FactBook()
    b.add(r.resolve(marker))
    return b


@pytest.mark.parametrize("text, status", [
    ("Scope 1 was 18,594 tCO2e {{s12:a1::scope1_total}}.", "ok"),
    ("Scope 1 was 19,000 tCO2e {{s12:a1::scope1_total}}.", "mismatch"),
    ("See {{s12:a1::scope1_total}} for the total.", "ref"),
    ("Value 5 {{fact:nope}}.", "unknown"),
])
def test_citation_statuses(text, status) -> None:
    (c,) = check_citations(text, resolver()).citations
    assert c.status == status
