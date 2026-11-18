"""Fact suggestions (document page, "Find facts"): the model proposes figures a document states beyond the profile's
rules. Nothing becomes a fact on its own: a person accepts a suggestion as a fact for this document, turns it into a
rule for the document type (learned_attributes.yaml), or rejects it. Every decision needs a reason and is audited.

A suggestion is kept only if its quote appears verbatim in the document and contains the number (the same check as
the profile's llm_extract), its entity is one the document is about, and its attribute name is a plain snake_case
name. A value that agrees with the value in use for the key (within the source rule's tolerance) is not suggested:
the document only repeats it. A value that disagrees is suggested with the value in use, as a conflict; it can still
be accepted, and then the conflict is a data issue at once. Accepted facts are stored with extracted_by='confirmed'
and survive re-ingest while their quote is still in the document.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import yaml
from pydantic import create_model

from storyteller.facts.extract import ENTITY_PREFIXES, Fact
from storyteller.facts.llm_extract import LLMExtractor, _number_in, _ws
from storyteller.facts.store import attribute_type, audit, now, values_agree
from storyteller.llm import LLMError, chat_json
from storyteller.writer.answer import load_prompt

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

SUGGESTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_suggestions (
  id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL, key TEXT NOT NULL, entity_id TEXT NOT NULL, label TEXT NOT NULL,
  value TEXT NOT NULL, unit TEXT, quote TEXT NOT NULL, locator TEXT,
  status TEXT NOT NULL,                 -- open | accepted | rule | rejected
  created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, reason TEXT
);
CREATE INDEX IF NOT EXISTS fact_suggestions_doc ON fact_suggestions(doc_id);
"""
LEARNED_FILE = "learned_attributes.yaml"
NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}(@[A-Za-z0-9.-]{1,20})?$")     # avg_load, sfoc@75 (at a load point)
NOT_SUBJECTS = {"claim", "person"}
MAX_ENTITIES = 12


def _point_order(p: str) -> tuple[int, float, str]:
    try:
        return (0, float(p), p)
    except ValueError:
        return (1, 0.0, p)


class SuggestionError(ValueError):
    """A request the suggestion workflow refuses (HTTP 422 / 409)."""


def doc_namespace(row: sqlite3.Row) -> SimpleNamespace:
    """A catalog row in the shape the extractors expect (id, doc_type, main_entity, text, content_hash, doc_date)."""
    d = row["doc_date"]
    return SimpleNamespace(id=row["id"], doc_type=row["doc_type"], main_entity=row["main_entity"], text=row["text"],
                           content_hash=row["content_hash"], doc_date=date.fromisoformat(d[:10]) if d else None)


_NOT_UNITS = {"of", "in", "and", "or", "the", "to", "for", "at", "on", "per", "by", "with", "from", "as", "is", "was",
              "were", "are", "so", "far", "this", "that", "a", "an"}


def unit_after(value: str, quote: str) -> str | None:
    """The unit written right after the number in the quote ('33,030 h' -> 'h', '59.8%' -> '%'), if any."""
    target = Decimal(value)
    for m in re.finditer(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(%|[A-Za-zµ°][\w/°²³µ·.-]{0,11})?",
                         quote):
        if Decimal(m.group(1).replace(",", "")) == target:
            unit = (m.group(2) or "").rstrip(".")
            return unit if unit and unit.lower() not in _NOT_UNITS else None
    return None


def locate(text: str, quote: str) -> str | None:
    """'Operational Data Summary, line 33': the line where the quote starts and the heading above it."""
    norm = _ws(quote)[:40]
    heading = None
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            heading = line.lstrip("# ").strip()
        if norm and norm in _ws(line):
            return f"{heading}, line {i}" if heading else f"line {i}"
    return None


# -- learned attributes (profile file written by the app) -------------------------------------------------------------
def load_learned(profile_dir: Path) -> dict:
    p = Path(profile_dir) / LEARNED_FILE
    data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return {"labels": dict((data or {}).get("labels") or {}), "rules": dict((data or {}).get("rules") or {})}


def save_learned(profile_dir: Path, data: dict) -> None:
    head = ("# Written by the app: fact suggestions accepted on a document page (labels) and turned into rules for a\n"
            "# document type (rules: merged into that type's llm_extract in document_types.yaml at load). Entries may\n"
            "# be edited or removed by hand; re-ingest afterwards.\n")
    body = yaml.safe_dump({"labels": data["labels"], "rules": data["rules"]}, sort_keys=False, allow_unicode=True,
                          width=120)
    (Path(profile_dir) / LEARNED_FILE).write_text(head + body, encoding="utf-8")


class FactSuggester:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.con: sqlite3.Connection = ws.catalog
        self.con.executescript(SUGGESTIONS_SCHEMA)

    # -- reading ---------------------------------------------------------------------------------------------------
    def _doc(self, doc_id: str) -> sqlite3.Row:
        row = self.con.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(f"unknown document {doc_id}")
        return row

    def in_use(self, key: str, value: str, unit: str | None) -> tuple[dict | None, bool]:
        """The company-level value in use for the key, and whether ``value`` agrees with it (within the source rule's
        tolerance). (None, False) when the key has no value yet."""
        r = self.ws.facts.get(key)
        if r is None or r.is_text:
            return None, False
        ev = r.evidence[0] if r.evidence else None
        used = {"value": f"{r.value.normalize():f}", "unit": r.unit, "rule": r.rule,
                "source": ev.source if ev else None, "locator": ev.locator if ev else None,
                "manual": r.winner.extracted_by == "manual"}
        return used, values_agree(Decimal(value), unit, r.value, r.unit, self.ws.facts.tolerance(key))

    def _out(self, row: sqlite3.Row) -> dict:
        """A suggestion; an open one with the value in use when it disagrees (a conflict), checked against the facts
        as they are now."""
        d = dict(row)
        d["conflict"] = None
        if d["status"] == "open":
            used, agrees = self.in_use(d["key"], d["value"], d["unit"])
            if used is not None and not agrees:
                d["conflict"] = used
        return d

    def list(self, doc_id: str) -> list[dict]:
        self._doc(doc_id)
        return [self._out(r) for r in self.con.execute(
            "SELECT * FROM fact_suggestions WHERE doc_id=? ORDER BY status != 'open', id", (doc_id,))]

    def get(self, sid: int) -> dict:
        row = self.con.execute("SELECT * FROM fact_suggestions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise KeyError(f"unknown suggestion {sid}")
        return self._out(row)

    # -- finding ---------------------------------------------------------------------------------------------------
    def _entities(self, row: sqlite3.Row) -> list[str]:
        idx = self.ws.entity_index
        named = [row["main_entity"]] if row["main_entity"] in idx.entities else []
        named += [e for e, _n in idx.find_mentions(row["text"]).most_common() if e not in named]
        return [e for e in named if idx.entities[e].type in ENTITY_PREFIXES - {"assumption"}][:MAX_ENTITIES]

    def _entity(self, raw: str, entities: list[str]) -> str | None:
        """The entity the model named: an id from the list, also when copied with its type ("W-31 (product)") or
        given by name."""
        idx = self.ws.entity_index
        for cand in (raw.strip(), raw.split("(")[0].strip(), raw.split(":")[0].strip()):
            if cand in entities:
                return cand
        low = raw.split("(")[0].strip().lower()
        return next((e for e in entities if (idx.entities[e].name or "").lower() == low), None)

    def _known(self, types: set[str]) -> str:
        """Fact names in use for these entity types; names at a point (sfoc@75) with the points in use."""
        points: dict[str, set[str]] = {}
        for (k,) in self.con.execute("SELECT DISTINCT key FROM facts"):
            if k.split(".")[0] not in types:
                continue
            at = attribute_type(k)
            points.setdefault(at, set())
            if "@" in k:
                points[at].add(k.split("@", 1)[1])
        return "\n".join(f"- {at}@<point> (points in use: {', '.join(sorted(p, key=_point_order))})" if p else f"- {at}"
                         for at, p in sorted(points.items())) or "(none)"

    def find(self, doc_id: str, user: str) -> list[dict]:
        """Ask the model for figures the document states; keep the verified ones that are not already facts of this
        document. Replaces the document's open suggestions (decided ones stay)."""
        row = self._doc(doc_id)
        entities = self._entities(row)
        if not entities:
            raise SuggestionError("the document names no product, supplier, facility, vessel or customer to attach "
                                  "facts to")
        idx = self.ws.entity_index
        types = {idx.entities[e].type for e in entities}
        item = create_model("Item", entity=(str, ...), attribute=(str, ...), label=(str, ...), value=(float, ...),
                            unit=(str, ""), quote=(str, ...))
        schema = create_model("Suggestions", items=(list[item], []))
        prompt = load_prompt("suggest_facts.md").substitute(
            entities="\n".join(f"- {e} ({idx.entities[e].type}): {idx.entities[e].name}" for e in entities),
            known=self._known(types), text=row["text"][:12000])
        try:
            out = chat_json(self.ws.llm, [{"role": "user", "content": prompt}], schema)
        except LLMError as e:
            raise SuggestionError(f"the model could not read the document: {e}") from None
        existing = {(r["key"], r["value"]) for r in self.con.execute("SELECT key, value FROM facts WHERE doc_id=?",
                                                                      (doc_id,))}
        decided = {(r["key"], r["value"]) for r in self.con.execute(
            "SELECT key, value FROM fact_suggestions WHERE doc_id=? AND status != 'open'", (doc_id,))}
        text = _ws(row["text"])
        keep, seen = [], set()
        for it in out.items:
            it.entity = self._entity(it.entity, entities) or it.entity
            d = Decimal(str(it.value))
            value = str(d.to_integral_value()) if d == d.to_integral_value() else f"{d.normalize():f}"
            ok = (it.entity in entities and NAME.match(it.attribute) and _ws(it.quote) in text
                  and _number_in(value, it.quote))
            key = f"{idx.entities[it.entity].type}.{it.entity}.{it.attribute}" if ok else ""
            if not ok or (key, value) in existing or (key, value) in decided or (key, value) in seen:
                continue
            unit = it.unit.strip()[:20] or unit_after(value, it.quote)
            if self.in_use(key, value, unit)[1]:
                continue                # the document repeats the value in use: nothing new
            seen.add((key, value))
            keep.append((key, it.entity, it.label.strip()[:120] or it.attribute.replace("_", " "), value, unit,
                         it.quote.strip()[:300], locate(row["text"], it.quote)))
        with self.con:
            self.con.execute("DELETE FROM fact_suggestions WHERE doc_id=? AND status='open'", (doc_id,))
            self.con.executemany("INSERT INTO fact_suggestions(doc_id, key, entity_id, label, value, unit, quote, "
                                 "locator, status, created_at) VALUES (?,?,?,?,?,?,?,?,'open',?)",
                                 [(doc_id, *k, now()) for k in keep])
            audit(self.con, user, "fact.suggestions_found", "document", doc_id, found=len(keep))
        return self.list(doc_id)

    # -- decisions -------------------------------------------------------------------------------------------------
    def _open(self, sid: int, reason: str, need_reason: bool = True) -> dict:
        s = self.get(sid)
        if s["status"] != "open":
            raise SuggestionError(f"this suggestion was already decided ({s['status']})")
        if need_reason and not reason.strip():
            raise SuggestionError("a reason is required")
        return s

    def _decide(self, s: dict, status: str, reason: str, user: str) -> None:
        self.con.execute("UPDATE fact_suggestions SET status=?, decided_by=?, decided_at=?, reason=? WHERE id=?",
                         (status, user, now(), reason.strip(), s["id"]))

    def _label(self, s: dict) -> None:
        data = load_learned(self.ws.profile.root)
        data["labels"].setdefault(attribute_type(s["key"]), "{entity} " + s["label"])
        save_learned(self.ws.profile.root, data)
        from storyteller.facts.labels import _labels

        _labels.cache_clear()

    def accept(self, sid: int, reason: str, user: str) -> dict:
        """The value becomes a fact of this document (confirmed by a person), audited with the reason (and the value
        in use it conflicts with, if any)."""
        s = self._open(sid, reason)
        row = self._doc(s["doc_id"])
        period = str(date.fromisoformat(row["doc_date"][:10]).year) if row["doc_date"] else \
            str(self.ws.profile.reporting_year)
        with self.con:
            self.con.execute(
                "INSERT INTO facts(key, entity_id, value, unit, is_text, doc_id, locator, quote, extracted_by, "
                "confidence, qualifiers_json, project_id, added_by, added_at) VALUES (?,?,?,?,0,?,?,?,'confirmed',1.0,"
                "?,NULL,?,?)", (s["key"], s["entity_id"], s["value"], s["unit"], s["doc_id"], s["locator"], s["quote"],
                                json.dumps({"basis": "reported", "period": period}), user, now()))
            self._decide(s, "accepted", reason, user)
            audit(self.con, user, "fact.suggestion_accepted", "fact", s["key"], value=s["value"], unit=s["unit"],
                  document=s["doc_id"], quote=s["quote"], reason=reason.strip(), conflicts_with=s["conflict"])
        self._label(s)
        return self.get(sid)

    def make_rule(self, sid: int, reason: str, user: str) -> tuple[dict, int]:
        """Add the attribute to the document type's llm_extract (learned_attributes.yaml) and apply it to every
        document of the type now. Returns the suggestion and the number of facts the rule extracted."""
        s = self._open(sid, reason)
        row = self._doc(s["doc_id"])
        dt = self.ws.profile.doc_type(row["doc_type"])
        mode = "doc_entity" if s["entity_id"] == row["main_entity"] else self.ws.entity_index.entities[
            s["entity_id"]].type
        if dt.llm_extract and dt.llm_extract.get("entity") != mode:
            raise SuggestionError(f"{dt.label or dt.id} documents already extract values for "
                                  f"{dt.llm_extract.get('entity')}: accept this value as a fact instead")
        attribute = ".".join([s["key"].split(".")[0], "{entity}", *s["key"].split(".")[2:]])
        spec = {"attribute": attribute, "label": s["label"], "unit": s["unit"] or ""}
        if dt.llm_extract and any(a["attribute"] == attribute for a in dt.llm_extract["attributes"]):
            raise SuggestionError(f"{dt.label or dt.id} documents already have a rule for {attribute}")
        data = load_learned(self.ws.profile.root)
        data["rules"].setdefault(dt.id, []).append({**spec, "entity": mode, "added_by": user, "added_at": now(),
                                                    "reason": reason.strip()})
        save_learned(self.ws.profile.root, data)
        # the profile in memory gets the same rule the file now holds
        dt.llm_extract = dt.llm_extract or {"entity": mode, "attributes": [], "qualifiers": {"basis": "reported"}}
        dt.llm_extract["attributes"] = [*dt.llm_extract["attributes"], spec]
        facts = self._apply(dt.id, {**dt.llm_extract, "attributes": [spec]})
        with self.con:
            self._decide(s, "rule", reason, user)
            audit(self.con, user, "fact.rule_added", "document_type", dt.id, attribute=attribute, label=s["label"],
                  unit=s["unit"], from_document=s["doc_id"], reason=reason.strip(), facts=len(facts))
        self._label(s)
        return self.get(sid), len(facts)

    def _apply(self, doc_type: str, spec: dict) -> list[Fact]:
        """Run the new attribute over every current document of the type; the facts are replaced like all derived
        facts at the next ingest (the rule is in the profile by then)."""
        ex = LLMExtractor(self.ws.llm, self.ws.profile, self.ws.entity_index, self.ws.ws.cache_dir,
                          self.ws.settings.ollama.chat_model)
        original = self.ws.profile.doc_type(doc_type).llm_extract
        facts: list[Fact] = []
        try:
            self.ws.profile.doc_type(doc_type).llm_extract = spec       # only the new attribute
            for r in self.con.execute("SELECT * FROM documents WHERE doc_type=?", (doc_type,)).fetchall():
                facts += ex.extract(doc_namespace(r))
        finally:
            self.ws.profile.doc_type(doc_type).llm_extract = original
        ex.save()
        with self.con:
            self.con.executemany(
                "INSERT INTO facts(key, entity_id, value, unit, is_text, doc_id, locator, quote, extracted_by, "
                "confidence, qualifiers_json, project_id) VALUES (?,?,?,?,0,?,?,?,?,?,?,NULL)",
                [(f.key, f.entity_id, f.value, f.unit, f.doc_id, f.locator, f.quote, f.extracted_by, f.confidence,
                  json.dumps(f.qualifiers)) for f in facts])
        return facts

    def reject(self, sid: int, reason: str, user: str) -> dict:
        s = self._open(sid, reason, need_reason=False)
        with self.con:
            self._decide(s, "rejected", reason, user)
            audit(self.con, user, "fact.suggestion_rejected", "fact", s["key"], value=s["value"],
                  document=s["doc_id"], reason=reason.strip())
        return self.get(sid)


def revalidate_confirmed(con: sqlite3.Connection, texts: dict[str, str]) -> int:
    """After re-ingest: drop confirmed facts whose document is gone or no longer contains their quote (audited)."""
    dropped = 0
    for r in con.execute("SELECT id, key, doc_id, quote, value FROM facts WHERE extracted_by='confirmed'").fetchall():
        text = texts.get(r["doc_id"])
        if text is None or _ws(r["quote"]) not in _ws(text):
            con.execute("DELETE FROM facts WHERE id=?", (r["id"],))
            audit(con, "system", "fact.confirmed_dropped", "fact", r["key"], document=r["doc_id"], value=r["value"],
                  reason="the document no longer contains the quote")
            dropped += 1
    return dropped
