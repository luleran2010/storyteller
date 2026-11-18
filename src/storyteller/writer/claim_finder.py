"""Claim suggestions (document page, "Find claims"): the model reads outgoing material (the document types the profile
lists in source_rules claim.*.usage_doc_types: sales emails, tender answers, marketing material) and names the sentences
that make an environmental or performance claim, matching paraphrases of registered claims. The same pattern as "Find
facts": nothing enters the register on its own. A person proposes a new claim (pending until the head of
sustainability decides), confirms that the sentence uses a registered claim, or rejects the suggestion. Every decision
needs a reason (optional for reject) and is audited.

A suggestion is kept only if its quote appears verbatim in the document. Proposed and confirmed uses show on the
Claims page as the documents a claim is used in.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from pydantic import create_model

from storyteller.facts.llm_extract import _ws
from storyteller.facts.store import audit, now
from storyteller.facts.suggest import SuggestionError, locate
from storyteller.llm import LLMError, chat_json
from storyteller.writer.answer import load_prompt

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

CLAIM_SUGGESTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS claim_suggestions (
  id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL, quote TEXT NOT NULL, claim TEXT NOT NULL,
  existing TEXT,                        -- the registered claim the model matched, if any
  locator TEXT,
  status TEXT NOT NULL,                 -- open | proposed | linked | rejected
  claim_id TEXT,                        -- proposed: the new claim; linked: the registered claim
  created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, reason TEXT
);
CREATE INDEX IF NOT EXISTS claim_suggestions_doc ON claim_suggestions(doc_id);
"""
MAX_TEXT = 12000


class ClaimFinder:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.con: sqlite3.Connection = ws.catalog
        self.con.executescript(CLAIM_SUGGESTIONS_SCHEMA)

    def doc_types(self) -> list[str]:
        """Outgoing material: the document types whose claims count (source_rules claim.*.usage_doc_types)."""
        return list(self.ws.profile.source_rules.get("claim.*", {}).get("usage_doc_types") or [])

    # -- reading ---------------------------------------------------------------------------------------------------
    def _doc(self, doc_id: str) -> sqlite3.Row:
        row = self.con.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(f"unknown document {doc_id}")
        return row

    def _out(self, r: sqlite3.Row) -> dict:
        """A row with the matched or linked claim's wording and current status."""
        d = dict(r)
        e = self.ws.entity_index.entities.get(d["claim_id"] or d["existing"] or "")
        d["existing"] = d["existing"] or None
        d["claim_text"] = e.name if e is not None and e.type == "claim" else None
        d["claim_status"] = e.attrs.get("status") if e is not None and e.type == "claim" else None
        return d

    def list(self, doc_id: str) -> list[dict]:
        self._doc(doc_id)
        return [self._out(r) for r in self.con.execute(
            "SELECT * FROM claim_suggestions WHERE doc_id=? ORDER BY status != 'open', id", (doc_id,))]

    def get(self, sid: int) -> dict:
        row = self.con.execute("SELECT * FROM claim_suggestions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise KeyError(f"unknown suggestion {sid}")
        return self._out(row)

    def uses(self) -> dict[str, list[dict]]:
        """claim id -> the documents where a person proposed or confirmed it, with the sentence."""
        out: dict[str, list[dict]] = {}
        for r in self.con.execute("SELECT claim_id, doc_id, quote, locator FROM claim_suggestions "
                                  "WHERE status IN ('proposed', 'linked') AND claim_id IS NOT NULL ORDER BY id"):
            out.setdefault(r["claim_id"], []).append({"doc_id": r["doc_id"], "quote": r["quote"],
                                                      "locator": r["locator"]})
        return out

    # -- finding ---------------------------------------------------------------------------------------------------
    def find(self, doc_id: str, user: str) -> list[dict]:
        """Ask the model which sentences make a claim; keep those quoted verbatim and not decided before. Replaces the
        document's open suggestions (decided ones stay)."""
        row = self._doc(doc_id)
        types = self.doc_types()
        if row["doc_type"] not in types:
            raise SuggestionError(f"claims are found in outgoing material only; the profile lists {', '.join(types)} "
                                  "(source_rules claim.*.usage_doc_types)" if types else
                                  "the profile lists no outgoing material (source_rules claim.*.usage_doc_types)")
        idx = self.ws.entity_index
        registered = [e for e in idx.entities.values() if e.type == "claim"]
        item = create_model("Item", quote=(str, ...), claim=(str, ...), existing=(str, ""))
        schema = create_model("Claims", items=(list[item], []))
        prompt = load_prompt("find_claims.md").substitute(
            company=self.ws.profile.company,
            register="\n".join(f"- {e.id} ({e.attrs.get('status', 'unknown')}): {e.name}" for e in registered)
            or "(none)",
            text=row["text"][:MAX_TEXT])
        try:
            out = chat_json(self.ws.llm, [{"role": "user", "content": prompt}], schema)
        except LLMError as e:
            raise SuggestionError(f"the model could not read the document: {e}") from None
        ids = {e.id for e in registered}
        text = _ws(row["text"])
        decided = {_ws(r["quote"]) for r in self.con.execute(
            "SELECT quote FROM claim_suggestions WHERE doc_id=? AND status != 'open'", (doc_id,))}
        keep, seen = [], set()
        for it in out.items:
            quote, claim = it.quote.strip(), it.claim.strip()
            q = _ws(quote)
            if len(q) < 12 or q not in text or len(claim) < 8 or q in decided or q in seen:
                continue
            seen.add(q)
            keep.append((quote[:400], claim[:240], it.existing if it.existing in ids else None,
                         locate(row["text"], quote)))
        with self.con:
            self.con.execute("DELETE FROM claim_suggestions WHERE doc_id=? AND status='open'", (doc_id,))
            self.con.executemany("INSERT INTO claim_suggestions(doc_id, quote, claim, existing, locator, status, "
                                 "created_at) VALUES (?,?,?,?,?,'open',?)", [(doc_id, *k, now()) for k in keep])
            audit(self.con, user, "claim.suggestions_found", "document", doc_id, found=len(keep))
        return self.list(doc_id)

    # -- decisions -------------------------------------------------------------------------------------------------
    def _open(self, sid: int, reason: str, need_reason: bool = True) -> dict:
        s = self.get(sid)
        if s["status"] != "open":
            raise SuggestionError(f"this suggestion was already decided ({s['status']})")
        if need_reason and not reason.strip():
            raise SuggestionError("a reason is required")
        return s

    def _decide(self, sid: int, status: str, claim_id: str | None, reason: str, user: str) -> None:
        self.con.execute("UPDATE claim_suggestions SET status=?, claim_id=?, decided_by=?, decided_at=?, reason=? "
                         "WHERE id=?", (status, claim_id, user, now(), reason.strip(), sid))

    def propose(self, sid: int, reason: str, user: str) -> dict:
        """The claim enters the register as pending, with the document and sentence as its source. If the register
        already holds the same wording, the sentence is recorded as a use of that claim instead."""
        s = self._open(sid, reason)
        cid, created = self.ws.claim_register.propose(
            self.ws.entity_index, s["claim"], user, source_kind="document", source_id=s["doc_id"],
            sentence=s["quote"], reason=reason.strip())
        with self.con:
            self._decide(sid, "proposed" if created else "linked", cid, reason, user)
            if not created:
                audit(self.con, user, "claim.use_confirmed", "claim", cid, document=s["doc_id"], quote=s["quote"],
                      reason=reason.strip())
        self.ws.refresh_claim_issues()          # also drops the cached index: the new pending claim is in it now
        return self.get(sid)

    def link(self, sid: int, reason: str, user: str) -> dict:
        """Confirm that the sentence uses the registered claim the model matched."""
        s = self._open(sid, reason)
        if not s["existing"]:
            raise SuggestionError("the model matched no registered claim: propose it as a new claim instead")
        with self.con:
            self._decide(sid, "linked", s["existing"], reason, user)
            audit(self.con, user, "claim.use_confirmed", "claim", s["existing"], document=s["doc_id"],
                  quote=s["quote"], reason=reason.strip())
        self.ws.refresh_claim_issues()          # a use of an unapproved claim is a data issue
        return self.get(sid)

    def reject(self, sid: int, reason: str, user: str) -> dict:
        s = self._open(sid, reason, need_reason=False)
        with self.con:
            self._decide(sid, "rejected", None, reason, user)
            audit(self.con, user, "claim.suggestion_rejected", "document", s["doc_id"], quote=s["quote"],
                  claim=s["claim"], reason=reason.strip())
        return self.get(sid)
