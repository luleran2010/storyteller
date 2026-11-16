"""Fact store: extracted facts and their resolution into one value per key (plan 5.4, phase 3 subset).

Resolution ranks candidates by document status (current first), the source-rule precedence of
their document type, version and date. Agreeing current sources become extra evidence; competing
values become ``Alternative``s with the reason they lost. Phase 4 adds conflicts as issues,
plausibility checks, LLM-extracted facts and project assumptions behind the same ``get``.
"""

from __future__ import annotations

import fnmatch
import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from storyteller.facts.extract import Fact
from storyteller.profile import Profile
from storyteller.tracecalc import Alternative, Evidence, Qualifiers

FACTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
  id           INTEGER PRIMARY KEY,
  key          TEXT NOT NULL,
  entity_id    TEXT,
  value        TEXT NOT NULL,
  unit         TEXT,
  is_text      INTEGER NOT NULL,
  doc_id       TEXT NOT NULL,
  locator      TEXT,
  quote        TEXT NOT NULL,
  extracted_by TEXT NOT NULL,
  confidence   REAL NOT NULL DEFAULT 1.0,
  qualifiers_json TEXT NOT NULL DEFAULT '{}',
  project_id   TEXT
);
CREATE INDEX IF NOT EXISTS facts_key ON facts(key);
"""

_STATUS = {"current": "current", "superseded": "superseded", "expired": "expired"}


@dataclass
class ResolvedFact:
    key: str
    value: Decimal | str
    unit: str | None
    is_text: bool
    evidence: tuple[Evidence, ...]
    alternatives: tuple[Alternative, ...]
    qualifiers: Qualifiers
    rule: str
    winner: Fact
    candidates: list[Fact]

    def short(self) -> str:
        v = self.value if self.is_text else f"{self.value.normalize():f}"  # type: ignore[union-attr]
        return f"{self.key} = {v} {self.unit or ''}".strip()


def attribute_type(key: str) -> str:
    """'supplier.S05.pcf' -> 'supplier.pcf'; 'product.W-38.sfoc@50' -> 'product.sfoc'; others unchanged."""
    from storyteller.facts.extract import ENTITY_PREFIXES

    parts = key.split("@")[0].split(".")
    if len(parts) > 2 and parts[0] in ENTITY_PREFIXES and parts[0] != "assumption":
        return ".".join([parts[0], *parts[2:]])
    return ".".join(parts)


def save_facts(con: sqlite3.Connection, facts: list[Fact]) -> None:
    con.execute("DELETE FROM facts WHERE extracted_by LIKE 'rule:%' OR extracted_by LIKE 'store:%'")
    con.executemany(
        "INSERT INTO facts(key, entity_id, value, unit, is_text, doc_id, locator, quote, extracted_by, confidence, "
        "qualifiers_json, project_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(f.key, f.entity_id, f.value, f.unit, int(f.is_text), f.doc_id, f.locator, f.quote, f.extracted_by,
          f.confidence, json.dumps(f.qualifiers), f.project_id) for f in facts],
    )


class FactStore:
    def __init__(self, con: sqlite3.Connection, profile: Profile):
        self.con, self.profile = con, profile
        self.docs = {r["id"]: dict(r) for r in con.execute(
            "SELECT id, doc_type, status, status_reason, doc_date, version FROM documents")}
        self.facts: dict[str, list[Fact]] = {}
        for r in con.execute("SELECT * FROM facts WHERE project_id IS NULL ORDER BY id"):
            f = Fact(r["key"], r["value"], r["unit"], bool(r["is_text"]), r["doc_id"], r["locator"], r["quote"],
                     r["extracted_by"], json.loads(r["qualifiers_json"]), r["entity_id"], r["confidence"])
            self.facts.setdefault(f.key, []).append(f)

    # -- lookup -------------------------------------------------------------------------------------
    def keys(self, pattern: str = "*") -> list[str]:
        return sorted(k for k in self.facts if fnmatch.fnmatchcase(k, pattern))

    def candidates(self, key: str, where: dict[str, str] | None = None) -> list[Fact]:
        out = self.facts.get(key, [])
        if where:
            out = [f for f in out if all(f.qualifiers.get(k) == v for k, v in where.items())]
        return out

    def get(self, key: str, where: dict[str, str] | None = None) -> ResolvedFact | None:
        cands = self.candidates(key, where)
        if not cands:
            return None
        rule_name, rule = self._rule(key)
        precedence = rule.get("precedence") or self.profile.source_rules.get("default", {}).get("precedence", [])
        ranked = sorted(cands, key=lambda f: self._rank(f, precedence))
        win = ranked[0]
        evidence = [self._evidence(win)]
        alternatives = []
        for f in ranked[1:]:
            same = (f.value.strip().lower() == win.value.strip().lower()) if win.is_text else (
                not f.is_text and f.decimal == win.decimal and (f.unit or "") == (win.unit or ""))
            ev = self._evidence(f)
            if same:
                if ev.status == "current" and all(e.source != ev.source or e.locator != ev.locator for e in evidence):
                    evidence.append(ev)
            elif not f.is_text and not win.is_text:
                alternatives.append(Alternative(value=f.decimal, unit=f.unit or "", evidence=ev,
                                                reason=self._why_lost(win, f, rule_name, precedence)))
        q = dict(win.qualifiers)
        return ResolvedFact(
            key=key, value=win.value if win.is_text else win.decimal, unit=win.unit, is_text=win.is_text,
            evidence=tuple(evidence), alternatives=tuple(alternatives),
            qualifiers=Qualifiers(**{k: v for k, v in q.items() if k in Qualifiers.model_fields}),
            rule=rule_name, winner=win, candidates=ranked,
        )

    # -- ranking --------------------------------------------------------------------------------------
    def _rule(self, key: str) -> tuple[str, dict]:
        at = attribute_type(key)
        rules = self.profile.source_rules
        if at in rules:
            return at, rules[at]
        for pattern, rule in rules.items():
            if pattern != "default" and fnmatch.fnmatchcase(at, pattern):
                return pattern, rule
        return "default", rules.get("default", {})

    def _rank(self, f: Fact, precedence: list[str]) -> tuple:
        d = self.docs.get(f.doc_id, {})
        status_rank = 0 if d.get("status") == "current" else 1
        dt = d.get("doc_type", "")
        prec = precedence.index(dt) if dt in precedence else len(precedence)
        version = -int(d["version"]) if (d.get("version") or "").isdigit() else 0
        neg_date = -date.fromisoformat(d["doc_date"]).toordinal() if d.get("doc_date") else 0
        return (status_rank, prec, version, neg_date, f.doc_id)

    def _why_lost(self, win: Fact, f: Fact, rule_name: str, precedence: list[str]) -> str:
        d, w = self.docs.get(f.doc_id, {}), self.docs.get(win.doc_id, {})
        if d.get("status") != "current":
            return f"{d.get('status')}: {d.get('status_reason')}"
        if d.get("doc_type") != w.get("doc_type"):
            return f"{w.get('doc_type')} preferred over {d.get('doc_type')} (source rule {rule_name})"
        if d.get("version") != w.get("version"):
            return f"older version (v{d.get('version')}) than {win.doc_id} (v{w.get('version')})"
        return f"older document than {win.doc_id}"

    def _evidence(self, f: Fact) -> Evidence:
        d = self.docs.get(f.doc_id, {})
        return Evidence(source=f.doc_id, locator=f.locator, status=_STATUS.get(d.get("status", ""), "unknown"),
                        doc_date=date.fromisoformat(d["doc_date"]) if d.get("doc_date") else None,
                        quote=f.quote[:240])
