"""Citation offsets point at the written number itself (the frontend renders chips and flags from them)."""

from __future__ import annotations

from decimal import Decimal

from storyteller.chat.citations import check_citations, numbers
from storyteller.chat.markers import DictResolver, Resolved

MARKER = "{{s12:a::scope1_total}}"
RESOLVER = DictResolver({MARKER: Resolved(marker=MARKER, kind="trace", value=Decimal("18593.62"), unit="tCO2e",
                                          label="Scope 1")})


def test_number_offsets_exclude_a_leading_space() -> None:
    for text in ("- **Scope 1 emissions:** 18,594 tCO2e", "Total: 18,594 tCO2e", "is 18,594 tCO2e", "(18,594 tCO2e)"):
        [n] = [n for n in numbers(text) if n.text == "18,594"]
        assert text[n.start:n.end] == "18,594", text


def test_written_start_points_at_the_written_number() -> None:
    for text in (f"- **Scope 1 emissions:** 18,594 tCO2e {MARKER} in 2025.", f"Scope 1: 18,594 tCO2e {MARKER}.",
                 f"Scope 1 is 18,594 tCO2e {MARKER}."):
        r = check_citations(text, RESOLVER)
        c = r.citations[0]
        assert c.status == "ok", text
        assert text[c.written_start:c.written_start + len(c.written)] == c.written == "18,594", text


def test_uncited_number_offsets_match_their_text() -> None:
    text = "Scope 1: 18,594 tCO2e, more than **Scope 2:** 8,379 tCO2e."
    r = check_citations(text, RESOLVER)
    assert r.uncited
    for u in r.uncited:
        assert text[u.start:u.end] == u.text


def test_made_up_references_are_problems_not_text() -> None:
    """A field name or claim id written as a reference would reach the reader as raw braces."""
    for text in ("Emissions are higher by {{ref_change}} ({{ref_change_pct}}).", "Approved wording: {{C04}}."):
        r = check_citations(text, RESOLVER)
        assert not r.ok and r.problems, text
        assert all(c.status == "invalid" and text[c.start:c.end] == c.marker for c in r.citations), text
    r = check_citations(f"Scope 1 is 18,594 tCO2e {MARKER}.", RESOLVER)
    assert r.ok and [c.status for c in r.citations] == ["ok"]


class _ClaimResolver(DictResolver):
    def claim_texts(self) -> list[str]:
        return ["W-46F has the lowest specific fuel consumption in the Wartsilli portfolio: 179 g/kWh at 75% load."]


def test_numbers_in_an_approved_claims_wording_need_no_reference() -> None:
    resolver = _ClaimResolver({})
    quoted = 'Its approved wording: "W-46F has the lowest specific fuel consumption in the Wartsilli portfolio: ' \
             '179 g/kWh at 75% load."'
    assert check_citations(quoted, resolver).ok
    loose = "The W-46F uses 179 g/kWh at 75% load."     # not the approved wording: still uncited
    assert {u.text for u in check_citations(loose, resolver).uncited} >= {"179"}
