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
