"""The claim register as the app sees it: the register document's claims (claim_register.xlsx, read at ingest) plus
claims the app added (detected in a narrative draft, or proposed by hand), with decisions on top.

The register document stays the source it is: the app never rewrites it. A decision (approve / reject, with a reason,
audited) is stored in the app and overrides the document's status, the same way a manual value sits on top of the
documents. ``apply`` writes the effective claims into the entity index, so the claim guard, the content planner and
the approval gate all see them.

Detection (``detect``): after a draft is written, the model reads its sentences and names those that make an
environmental or performance claim beyond stating a cited figure, matching paraphrases of registered claims. New
claims enter the register as pending, with the narrative and sentence as their source.
"""

from __future__ import annotations

import re
import sqlite3
from typing import TYPE_CHECKING

from pydantic import create_model

from storyteller.facts.store import audit, now
from storyteller.llm import chat_json
from storyteller.writer.answer import load_prompt

if TYPE_CHECKING:
    from storyteller.entities.index import EntityIndex
    from storyteller.workspace import Workspace

CLAIMS_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_claims (
  id TEXT PRIMARY KEY, text TEXT NOT NULL, basis TEXT,
  source_kind TEXT NOT NULL,            -- narrative | manual
  source_id TEXT, sentence TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_decisions (
  id INTEGER PRIMARY KEY, claim_id TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
  user TEXT NOT NULL, at TEXT NOT NULL
);
"""
STATUSES = ("approved", "rejected", "pending")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", text.lower()).strip()


class ClaimRegister:
    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self.con.executescript(CLAIMS_SCHEMA)

    # -- effective claims -------------------------------------------------------------------------------------------
    def apply(self, idx: EntityIndex) -> None:
        """Add the app's claims to the entity index and apply the latest decision per claim."""
        for r in self.con.execute("SELECT * FROM app_claims ORDER BY id"):
            idx.add(r["id"], "claim", r["text"], [r["text"]], source=r["source_id"] or "app")
            e = idx.entities[r["id"]]
            e.attrs.update({"status": "pending", "source": r["source_kind"], "source_id": r["source_id"] or "",
                            "sentence": r["sentence"] or "", "basis": r["basis"] or "", "created_by": r["created_by"],
                            "created_at": r["created_at"]})
        for r in self.con.execute("SELECT * FROM claim_decisions WHERE id IN (SELECT MAX(id) FROM claim_decisions "
                                  "GROUP BY claim_id)"):
            e = idx.entities.get(r["claim_id"])
            if e is not None and e.type == "claim":
                e.attrs.update({"status": r["status"], "reason": r["reason"], "decided_by": r["user"],
                                "decided_at": r["at"]})

    @staticmethod
    def claims(idx: EntityIndex) -> list[dict]:
        out = []
        for e in sorted((e for e in idx.entities.values() if e.type == "claim"), key=lambda e: (e.id[:2] == "AC", e.id)):
            a = e.attrs
            out.append({"id": e.id, "text": e.name, **{k: v for k, v in a.items() if v not in (None, "")},
                        "source": a.get("source") or "register"})
        return out

    # -- changes ----------------------------------------------------------------------------------------------------
    def _next_id(self) -> str:
        n = [int(r[0][2:]) for r in self.con.execute("SELECT id FROM app_claims") if r[0][2:].isdigit()]
        return f"AC{max(n, default=0) + 1:02d}"

    def find(self, idx: EntityIndex, text: str) -> str | None:
        """An existing claim with the same wording (punctuation and case ignored)."""
        key = _norm(text)
        return next((e.id for e in idx.entities.values() if e.type == "claim" and _norm(e.name) == key), None)

    def propose(self, idx: EntityIndex, text: str, user: str, *, source_kind: str = "manual",
                source_id: str | None = None, sentence: str | None = None, basis: str | None = None,
                reason: str = "") -> tuple[str, bool]:
        """Add a pending claim (or return the existing one with the same wording). Returns (id, created)."""
        text = text.strip()
        if len(text) < 8:
            raise ValueError("a claim needs a full statement")
        existing = self.find(idx, text)
        if existing:
            return existing, False
        cid = self._next_id()
        with self.con:
            self.con.execute("INSERT INTO app_claims VALUES (?,?,?,?,?,?,?,?)",
                             (cid, text, basis, source_kind, source_id, sentence, user, now()))
            audit(self.con, user, "claim.proposed", "claim", cid, text=text, source=source_kind, source_id=source_id,
                  reason=reason)
        return cid, True

    def decide(self, idx: EntityIndex, claim_id: str, status: str, reason: str, user: str) -> None:
        e = idx.entities.get(claim_id)
        if e is None or e.type != "claim":
            raise KeyError(f"unknown claim {claim_id}")
        if status not in ("approved", "rejected"):
            raise ValueError("status must be approved or rejected")
        if not reason.strip():
            raise ValueError("a reason is required")
        with self.con:
            self.con.execute("INSERT INTO claim_decisions(claim_id, status, reason, user, at) VALUES (?,?,?,?,?)",
                             (claim_id, status, reason.strip(), user, now()))
            audit(self.con, user, f"claim.{status}", "claim", claim_id, text=e.name, reason=reason.strip(),
                  previous=e.attrs.get("status"))


# -- detection in drafts ---------------------------------------------------------------------------------------------
def detect(ws: Workspace, sentences: list[str], idx: EntityIndex) -> list[dict]:
    """The model's reading of a draft: which sentences make a claim, worded how, matching which registered claim.
    Returns [{sentence: int, claim: str, existing: str}] for valid sentence numbers (raises LLMError)."""
    registered = [e for e in idx.entities.values() if e.type == "claim"]
    item = create_model("Item", sentence=(int, ...), claim=(str, ...), existing=(str, ""))
    schema = create_model("Claims", items=(list[item], []))
    prompt = load_prompt("detect_claims.md").substitute(
        company=ws.profile.company,
        register="\n".join(f"- {e.id} ({e.attrs.get('status', 'unknown')}): {e.name}" for e in registered) or "(none)",
        sentences="\n".join(f"{i}. {s}" for i, s in enumerate(sentences, 1)))
    out = chat_json(ws.llm, [{"role": "user", "content": prompt}], schema)
    ids = {e.id for e in registered}
    return [{"sentence": it.sentence, "claim": it.claim.strip(), "existing": it.existing if it.existing in ids else ""}
            for it in out.items if 1 <= it.sentence <= len(sentences) and it.claim.strip()]
