"""Claim guard (plan 5.6 post-check 3, 5.7): only approved claims from the claim register may be used.

A text *uses* a claim when it contains the claim's wording (not just its id) in a sentence that does not
reject it. Rejected and pending claims are reported with the register's reason; approved claims may be
quoted verbatim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from storyteller.entities.index import EntityIndex

_REFUSED = re.compile(r"\b(rejected|must not|not (?:currently |yet |been )?approved|unapproved|cannot|can ?not|can't|"
                      r"should not|shouldn't|not (?:be )?used|not (?:allowed|permitted|supported|possible)|avoid|"
                      r"do not|don't|never|retract|withdraw|correct(?:ed|ion)?)\b",
                      re.IGNORECASE)


@dataclass
class ClaimUse:
    claim: str
    status: str
    reason: str
    text: str             # the claim wording
    start: int            # sentence span in the checked text
    end: int

    def message(self) -> str:
        why = f": {self.reason}" if self.reason else ""
        return (f"uses claim {self.claim} ('{self.text}'), which the claim register marks {self.status}{why}. "
                f"Remove it.")


class ClaimGuard:
    def __init__(self, index: EntityIndex):
        self.index = index
        self.claims = {e.id: e for e in index.entities.values() if e.type == "claim"}

    def approved_texts(self) -> list[str]:
        return [e.name for e in self.claims.values() if e.attrs.get("status") == "approved"]

    def approved(self) -> list[tuple[str, str, str]]:
        """(id, text, basis) of approved claims, for prompts."""
        return [(e.id, e.name, e.attrs.get("basis", "")) for e in self.claims.values()
                if e.attrs.get("status") == "approved"]

    def violations(self, text: str) -> list[ClaimUse]:
        from storyteller.chat.consistency import split_sentences

        sentences = split_sentences(text)   # marker-aware: a '.' inside {{fact:a.b}} does not end a sentence
        out: list[ClaimUse] = []
        seen: set[tuple[str, int]] = set()
        for s, _e, eid in self.index.mention_spans(text):
            c = self.claims.get(eid)
            if c is None or c.attrs.get("status") == "approved" or text[s:_e].lower() == eid.lower():
                continue
            start, end = next(((a, b) for a, b in sentences if a <= s < b), (s, _e))
            if _REFUSED.search(text[start:end]) or (eid, start) in seen:
                continue
            seen.add((eid, start))
            out.append(ClaimUse(eid, c.attrs.get("status", "unknown"), c.attrs.get("reason", ""), c.name,
                                start, end))
        return out
