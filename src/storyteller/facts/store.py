"""Fact store: extracted facts and their resolution into one value per key (plan 5.4).

Ranking: manual overrides first, then plausible before implausible, current before outdated, the
source-rule precedence of the document type, version and date. Agreeing current sources (within the
rule's tolerance) become extra evidence; competing values become ``Alternative``s with the reason they
lost. A *current* plausible source that disagrees with the winner is a conflict (a data issue);
outdated sources only become labelled alternatives.

Projects (plan 5.9): for attributes with ``project_override: true`` a project may hold its own value.
``get(key, project=P)`` returns P's value if there is one (basis ``project_assumption``, the company
winner as its alternative), else the company value. Without a project, always the company value: project
facts never enter company-level resolution (rule 6).
"""

from __future__ import annotations

import fnmatch
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from storyteller.facts.extract import ENTITY_PREFIXES, Fact, entity_of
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
  doc_id       TEXT NOT NULL,          -- '' for manual and profile entries
  locator      TEXT,
  quote        TEXT NOT NULL,          -- for manual entries: the reason
  extracted_by TEXT NOT NULL,          -- rule:* | store:* | llm | profile | manual | confirmed (fact suggestion)
  confidence   REAL NOT NULL DEFAULT 1.0,
  qualifiers_json TEXT NOT NULL DEFAULT '{}',
  project_id   TEXT,                   -- NULL = company level; set only for project assumptions
  added_by     TEXT, added_at TEXT
);
CREATE INDEX IF NOT EXISTS facts_key ON facts(key);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  object_kind TEXT NOT NULL, object_id TEXT NOT NULL, project_id TEXT, details_json TEXT NOT NULL DEFAULT '{}'
);
"""

_STATUS = {"current": "current", "superseded": "superseded", "expired": "expired"}
MANUAL = ("manual", "profile")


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
    conflicts: list[Fact] = field(default_factory=list)          # current, plausible, disagreeing
    implausible: list[tuple[Fact, str]] = field(default_factory=list)
    project: str | None = None

    def short(self) -> str:
        v = self.value if self.is_text else f"{self.value.normalize():f}"  # type: ignore[union-attr]
        return f"{self.key} = {v} {self.unit or ''}".strip()


def attribute_type(key: str) -> str:
    """'supplier.S05.pcf' -> 'supplier.pcf'; 'product.W-38.sfoc@50' -> 'product.sfoc'; others unchanged."""
    parts = key.split("@")[0].split(".")
    if len(parts) > 2 and parts[0] in ENTITY_PREFIXES and parts[0] != "assumption":
        return ".".join([parts[0], *parts[2:]])
    return ".".join(parts)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def save_facts(con: sqlite3.Connection, facts: list[Fact]) -> None:
    """Replace all derived facts (rules, store, LLM, profile); manual entries and values a person confirmed from a
    document (fact suggestions) are kept."""
    con.execute("DELETE FROM facts WHERE extracted_by NOT IN ('manual', 'confirmed')")
    con.executemany(
        "INSERT INTO facts(key, entity_id, value, unit, is_text, doc_id, locator, quote, extracted_by, confidence, "
        "qualifiers_json, project_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(f.key, f.entity_id, f.value, f.unit, int(f.is_text), f.doc_id, f.locator, f.quote, f.extracted_by,
          f.confidence, json.dumps(f.qualifiers), f.project_id) for f in facts],
    )


def audit(con: sqlite3.Connection, actor: str, action: str, kind: str, object_id: str,
          project: str | None = None, **details) -> None:
    con.execute("INSERT INTO audit(at, actor, action, object_kind, object_id, project_id, details_json) "
                "VALUES (?,?,?,?,?,?,?)", (now(), actor, action, kind, object_id, project,
                                           json.dumps(details, default=str)))


def add_manual_fact(con: sqlite3.Connection, key: str, value: str, unit: str | None, reason: str, user: str,
                    project: str | None = None, basis: str | None = None) -> None:
    """A manual override (company level) or project assumption (with project); always with a reason, audited."""
    if not reason.strip():
        raise ValueError("A manual value needs a reason")
    is_text = False
    try:
        value = str(Decimal(str(value)))
    except ArithmeticError:
        is_text = True
    q = {"basis": basis or ("project_assumption" if project else "reported")}
    with con:
        con.execute("DELETE FROM facts WHERE key=? AND extracted_by='manual' AND project_id IS ?", (key, project))
        con.execute("INSERT INTO facts(key, entity_id, value, unit, is_text, doc_id, locator, quote, extracted_by, "
                    "confidence, qualifiers_json, project_id, added_by, added_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, entity_of(key), value, unit, int(is_text), "", None, reason, "manual", 1.0, json.dumps(q),
                     project, user, now()))
        audit(con, user, "project_assumption.set" if project else "fact.override", "fact", key, project,
              value=value, unit=unit, reason=reason)


def remove_manual_fact(con: sqlite3.Connection, key: str, reason: str, user: str, project: str | None = None) -> bool:
    with con:
        n = con.execute("DELETE FROM facts WHERE key=? AND extracted_by='manual' AND project_id IS ?",
                        (key, project)).rowcount
        if n:
            audit(con, user, "project_assumption.delete" if project else "fact.override_removed", "fact", key,
                  project, reason=reason)
    return bool(n)


class FactStore:
    def __init__(self, con: sqlite3.Connection, profile: Profile):
        self.con, self.profile = con, profile
        self.docs = {r["id"]: dict(r) for r in con.execute(
            "SELECT id, doc_type, status, status_reason, doc_date, version FROM documents")}
        self.facts: dict[str, list[Fact]] = {}
        self.project_facts: dict[tuple[str, str], list[Fact]] = {}
        for r in con.execute("SELECT * FROM facts ORDER BY id"):
            f = Fact(r["key"], r["value"], r["unit"], bool(r["is_text"]), r["doc_id"], r["locator"], r["quote"],
                     r["extracted_by"], json.loads(r["qualifiers_json"]), r["entity_id"], r["confidence"],
                     r["project_id"])
            if f.project_id:
                self.project_facts.setdefault((f.project_id, f.key), []).append(f)
            else:
                self.facts.setdefault(f.key, []).append(f)

    # -- lookup -------------------------------------------------------------------------------------
    def find_keys(self, pattern: str = "*") -> list[str]:
        return sorted(k for k in self.facts if fnmatch.fnmatchcase(k, pattern))

    def project_keys(self, project: str) -> list[str]:
        return sorted(k for p, k in self.project_facts if p == project)

    def candidates(self, key: str, where: dict[str, str] | None = None) -> list[Fact]:
        out = self.facts.get(key, [])
        if where:
            out = [f for f in out if all(f.qualifiers.get(k) == v for k, v in where.items())]
        return out

    def get(self, key: str, where: dict[str, str] | None = None, project: str | None = None) -> ResolvedFact | None:
        company = self._resolve(self.candidates(key, where), key)
        if not project:
            return company
        _, rule = self._rule(key)
        pcands = self.project_facts.get((project, key), [])
        if not pcands or not rule.get("project_override"):
            return company
        pr = self._resolve(pcands, key)
        assert pr is not None
        alts = list(pr.alternatives)
        if company is not None and not company.is_text and not pr.is_text:
            src = pr.winner.doc_id or f"{pr.winner.extracted_by} entry"
            alts.append(Alternative(value=company.value, unit=company.unit or "", evidence=company.evidence[0],
                                    reason=f"overridden for project {project}: {src}"))
        q = {**pr.qualifiers.explicit(), "basis": "project_assumption", "project": project}
        pr.alternatives, pr.qualifiers, pr.project = tuple(alts), Qualifiers(**q), project
        return pr

    def tolerance(self, key: str) -> dict:
        """The source rule's tolerance for a key: values within it agree (no conflict)."""
        _, rule = self._rule(key)
        return rule.get("tolerance") or self.profile.source_rules.get("default", {}).get("tolerance", {})

    # -- resolution ---------------------------------------------------------------------------------
    def _resolve(self, cands: list[Fact], key: str) -> ResolvedFact | None:
        if not cands:
            return None
        rule_name, rule = self._rule(key)
        precedence = rule.get("precedence") or self.profile.source_rules.get("default", {}).get("precedence", [])
        tol = rule.get("tolerance") or self.profile.source_rules.get("default", {}).get("tolerance", {})
        plaus = {id(f): self.plausibility(f) for f in cands}
        ranked = sorted(cands, key=lambda f: (plaus[id(f)] is not None, *self._rank(f, precedence)))
        win = ranked[0]
        evidence = [self._evidence(win)]
        alternatives, conflicts, implausible = [], [], []
        for f in ranked[1:]:
            ev = self._evidence(f)
            diag = plaus[id(f)]
            if diag is not None:
                implausible.append((f, diag))
            if _agrees(win, f, tol) and diag is None:
                # only sources the rule recognises for this attribute corroborate (a customer email that repeats
                # the methodology's assumption is not evidence for it)
                if ev.status == "current" and self._doc_type(f) in precedence \
                        and all(e.source != ev.source or e.locator != ev.locator for e in evidence):
                    evidence.append(ev)
                continue
            if not f.is_text and not win.is_text:
                reason = f"implausible: {diag}" if diag else self._why_lost(win, f, rule_name, precedence)
                alternatives.append(Alternative(value=f.decimal, unit=f.unit or "", evidence=ev, reason=reason))
            # a manual winner is a deliberate decision: the values it overrules are not open conflicts
            if diag is None and ev.status == "current" and f.extracted_by not in MANUAL \
                    and win.extracted_by not in MANUAL:
                conflicts.append(f)
        if plaus[id(win)] is not None:
            implausible.insert(0, (win, plaus[id(win)]))
        q = {k: v for k, v in win.qualifiers.items() if k in Qualifiers.model_fields}
        return ResolvedFact(
            key=key, value=win.value if win.is_text else win.decimal, unit=win.unit, is_text=win.is_text,
            evidence=tuple(evidence), alternatives=tuple(alternatives), qualifiers=Qualifiers(**q),
            rule=rule_name, winner=win, candidates=ranked, conflicts=conflicts, implausible=implausible,
        )

    def plausibility(self, f: Fact) -> str | None:
        """None if plausible (or no range is defined), else a diagnosis."""
        if f.is_text:
            return None
        at = attribute_type(f.key)
        rng = self.profile.plausibility.get(at) or next(
            (r for p, r in self.profile.plausibility.items() if "*" in p and fnmatch.fnmatchcase(f.key, p)), None)
        if not rng:
            return None
        lo, hi, unit = Decimal(str(rng["min"])), Decimal(str(rng["max"])), rng.get("unit")
        v = f.decimal
        if lo <= v <= hi:
            return None
        diag = f"{v.normalize():f} {f.unit or unit} is outside the plausible range {lo}-{hi} {unit}"
        if lo <= v / 1000 <= hi:
            diag += f"; probably kg/t labelled as t/t (would be {(v / 1000).normalize():f} {unit})"
        return diag

    def _rule(self, key: str) -> tuple[str, dict]:
        at = attribute_type(key)
        rules = self.profile.source_rules
        if at in rules:
            return at, rules[at]
        for pattern, rule in rules.items():
            if pattern != "default" and fnmatch.fnmatchcase(at, pattern):
                return pattern, rule
        return "default", rules.get("default", {})

    def _doc_type(self, f: Fact) -> str:
        return self.docs.get(f.doc_id, {}).get("doc_type", "")

    def _rank(self, f: Fact, precedence: list[str]) -> tuple:
        if f.extracted_by in MANUAL:
            return (-1, 0, 0, 0, "")
        d = self.docs.get(f.doc_id, {})
        status_rank = 0 if d.get("status") == "current" else 1
        dt = d.get("doc_type", "")
        prec = precedence.index(dt) if dt in precedence else len(precedence)
        version = -int(d["version"]) if (d.get("version") or "").isdigit() else 0
        neg_date = -date.fromisoformat(d["doc_date"]).toordinal() if d.get("doc_date") else 0
        return (status_rank, prec, version, neg_date, f.doc_id)

    def _why_lost(self, win: Fact, f: Fact, rule_name: str, precedence: list[str]) -> str:
        if win.extracted_by in MANUAL:
            return f"manual value set: {win.quote}"
        d, w = self.docs.get(f.doc_id, {}), self.docs.get(win.doc_id, {})
        if d.get("status") != "current":
            return f"{d.get('status')}: {d.get('status_reason')}"
        if d.get("doc_type") != w.get("doc_type"):
            return f"{w.get('doc_type')} preferred over {d.get('doc_type')} (source rule {rule_name})"
        if d.get("version") != w.get("version"):
            return f"older version (v{d.get('version')}) than {win.doc_id} (v{w.get('version')})"
        return f"older document than {win.doc_id}"

    def _evidence(self, f: Fact) -> Evidence:
        if f.extracted_by in MANUAL:
            who = "manual entry" if f.extracted_by == "manual" else "company profile"
            return Evidence(source=f"{who}" + (f" ({f.project_id})" if f.project_id else ""), status="current",
                            quote=f.quote[:240])
        d = self.docs.get(f.doc_id, {})
        return Evidence(source=f.doc_id, locator=f.locator, status=_STATUS.get(d.get("status", ""), "unknown"),
                        doc_date=date.fromisoformat(d["doc_date"]) if d.get("doc_date") else None,
                        quote=f.quote[:240])


def _agrees(a: Fact, b: Fact, tol: dict) -> bool:
    if a.is_text or b.is_text:
        return a.is_text and b.is_text and a.value.strip().lower() == b.value.strip().lower()
    return values_agree(a.decimal, a.unit, b.decimal, b.unit, tol)


def values_agree(x: Decimal, x_unit: str | None, y: Decimal, y_unit: str | None, tol: dict) -> bool:
    """Two numbers agree when their units match and they differ by no more than the rule's tolerance."""
    if (x_unit or "") != (y_unit or ""):
        return False
    diff = abs(x - y)
    if diff == 0:
        return True
    if "abs" in tol and diff <= Decimal(str(tol["abs"])):
        return True
    return "rel" in tol and diff <= Decimal(str(tol["rel"])) * max(abs(x), abs(y))
