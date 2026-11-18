"""Entity index (plan 5.3): every mention of an entity, in any form, resolves to one canonical id.

Discovery runs on structured sources first (rules in entities.yaml), then seeds and document
authors. Mention detection is a longest-match dictionary scan over all aliases, case-insensitive,
with word boundaries (so "Supplier A" never matches inside "Supplier AN").
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from storyteller.ingest.catalog import CatalogDoc
from storyteller.profile import DiscoveryRule, Profile, TextRelationRule

_PERSON = re.compile(r"^([A-ZÅÄÖ][\w'-]+(?:\s+[A-ZÅÄÖ][\w'-]+){1,2})\s*,\s*(.+)$")
_NOT_PERSON = re.compile(r"\b(department|team|office|group|board)\b", re.IGNORECASE)


@dataclass
class Entity:
    id: str
    type: str
    name: str
    aliases: set[str] = field(default_factory=set)
    attrs: dict[str, str] = field(default_factory=dict)
    discovered_from: str = "seed"


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()  # Mäkelä -> Makela
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


class EntityIndex:
    def __init__(self, strip_suffixes: list[str] | None = None):
        self.entities: dict[str, Entity] = {}
        self.relations: set[tuple[str, str, str]] = set()
        self.strip_suffixes = strip_suffixes or []
        self._pattern: re.Pattern | None = None
        self._alias_map: dict[str, list[str]] = {}

    # -- building ---------------------------------------------------------------------------
    def add(self, id: str, type: str, name: str | None = None, aliases=(), attrs=None, source: str = "seed") -> Entity:
        id = id.strip()
        e = self.entities.get(id)
        if e is None:
            e = self.entities[id] = Entity(id, type, name or id, discovered_from=source)
        elif name and e.name == e.id:
            e.name = name
        for a in (id, name, *aliases):
            if a:
                self._add_alias(e, a)
        if attrs:
            e.attrs.update({k: v for k, v in attrs.items() if v})
        self._pattern = None
        return e

    def _add_alias(self, e: Entity, alias: str) -> None:
        alias = alias.strip()
        if len(alias) < 2:
            return
        e.aliases.add(alias)
        for suf in self.strip_suffixes:
            if alias.endswith(suf) and len(alias) > len(suf) + 1:
                e.aliases.add(alias[: -len(suf)].strip())
        if re.fullmatch(r"[A-Z]+-\d+\w*", alias):  # product codes: W-38 also written W38
            e.aliases.add(alias.replace("-", ""))

    def resolve(self, name: str) -> str | None:
        """Canonical id for an exact alias (case-insensitive), if unambiguous."""
        self._compile()
        ids = self._alias_map.get(name.strip().lower(), [])
        return ids[0] if len(ids) == 1 else None

    def subjects_of(self, target: str, relations: set[str]) -> list[str]:
        """Entities related to ``target`` by one of ``relations`` (for example the vessels a customer operates)."""
        return sorted(s for s, r, t in self.relations if t == target and r in relations)

    def describe(self, eid: str) -> str:
        """'Saimaa Runner; engine_type: W-31; operator: NordShip AS' (name and outgoing relations)."""
        e = self.entities[eid]
        rels = [f"{r}: {self.entities[t].name if t in self.entities else t}"
                for s, r, t in sorted(self.relations) if s == eid]
        return "; ".join([e.name, *rels])

    # -- mentions ---------------------------------------------------------------------------
    def _compile(self) -> None:
        if self._pattern is not None:
            return
        amap: dict[str, list[str]] = {}
        for e in self.entities.values():
            for a in e.aliases:
                ids = amap.setdefault(a.lower(), [])
                if e.id not in ids:
                    ids.append(e.id)
        self._alias_map = amap
        keys = sorted(amap, key=len, reverse=True)
        body = "|".join(re.escape(k) for k in keys) or r"(?!x)x"
        self._pattern = re.compile(rf"(?<![\w-])(?:{body})(?![\w-])", re.IGNORECASE)

    def find_mentions(self, text: str) -> Counter:
        """Entity id -> count. Ambiguous aliases (shared by several entities) are skipped."""
        self._compile()
        assert self._pattern is not None
        out: Counter = Counter()
        for m in self._pattern.finditer(text):
            ids = self._alias_map.get(m.group(0).lower(), [])
            if len(ids) == 1:
                out[ids[0]] += 1
        return out

    def mention_spans(self, text: str) -> list[tuple[int, int, str]]:
        self._compile()
        assert self._pattern is not None
        spans = []
        for m in self._pattern.finditer(text):
            ids = self._alias_map.get(m.group(0).lower(), [])
            if len(ids) == 1:
                spans.append((m.start(), m.end(), ids[0]))
        return spans

    # -- persistence ------------------------------------------------------------------------
    def save(self, con: sqlite3.Connection) -> None:
        con.execute("DELETE FROM aliases")
        con.execute("DELETE FROM entity_relations")
        con.execute("DELETE FROM entities")
        for e in self.entities.values():
            con.execute("INSERT INTO entities VALUES (?,?,?,?,?)",
                        (e.id, e.type, e.name, json.dumps(e.attrs, ensure_ascii=False), e.discovered_from))
            for a in sorted(e.aliases):
                con.execute("INSERT OR IGNORE INTO aliases VALUES (?,?,?)", (a.lower(), a, e.id))
        con.executemany("INSERT OR IGNORE INTO entity_relations VALUES (?,?,?)", sorted(self.relations))

    @classmethod
    def load(cls, con: sqlite3.Connection, strip_suffixes: list[str] | None = None) -> EntityIndex:
        idx = cls(strip_suffixes)
        for r in con.execute("SELECT * FROM entities"):
            idx.entities[r["id"]] = Entity(r["id"], r["type"], r["name"], attrs=json.loads(r["attrs_json"]),
                                           discovered_from=r["discovered_from"])
        for r in con.execute("SELECT display, entity_id FROM aliases"):
            idx.entities[r["entity_id"]].aliases.add(r["display"])
        idx.relations = {(r[0], r[1], r[2]) for r in con.execute("SELECT * FROM entity_relations")}
        return idx


# -- discovery --------------------------------------------------------------------------------


def discover(docs: list[CatalogDoc], profile: Profile) -> EntityIndex:
    cfg = profile.entities
    idx = EntityIndex(cfg.strip_suffixes)
    for s in cfg.seeds:
        idx.add(s.id, s.type, s.name, s.aliases, source="seed")
    for rule in cfg.discover:
        for d in docs:
            if d.doc_type == rule.doc_type and d.loaded is not None:
                _apply_rule(idx, rule, d)
    if cfg.people_from_author:
        for d in docs:
            _person_from(idx, d.author, d.id)
    for trule in cfg.text_relations:     # after all names are known: the target is found by its aliases
        for d in docs:
            if d.doc_type == trule.doc_type and d.main_entity and d.text:
                _text_relation(idx, trule, d)
    # deferred relations (e.g. vessel engine_type -> product) only keep entities that exist
    idx.relations = {r for r in idx.relations if r[0] in idx.entities and r[2] in idx.entities}
    return idx


def _text_relation(idx: EntityIndex, rule: TextRelationRule, d: CatalogDoc) -> None:
    for m in re.finditer(rule.pattern, d.text):
        targets = [eid for _s, _e, eid in idx.mention_spans(m.group("target"))
                   if idx.entities[eid].type == rule.target_type]
        if targets:
            idx.relations.add((d.main_entity, rule.relation, targets[0]))
            return


def _apply_rule(idx: EntityIndex, rule: DiscoveryRule, d: CatalogDoc) -> None:
    tables = d.loaded.tables if d.loaded else []
    if not tables:
        return
    t = tables[0]
    if rule.mode == "rows":
        for rec in t.records():
            names = [rec.get(n, "") for n in rule.names]
            if rule.id_from_alias:
                label = names[0] if names else ""
                if not label:
                    continue
                eid = idx.resolve(label) or slug(label)
            else:
                eid = rec.get(rule.id or "", "")
            if not eid:
                continue
            idx.add(eid, rule.type, names[0] if names and names[0] and not rule.id_from_alias else None,
                    [n for n in names if n], {k: rec.get(c, "") for k, c in rule.attrs.items()}, source=d.id)
    elif rule.mode == "key_value":
        kv = t.key_values()
        eid = d.main_entity if rule.id_from_file else kv.get(rule.id or "", "")
        if eid:
            names = [kv.get(n, "") for n in rule.names]
            idx.add(eid, rule.type, names[0] or None, [n for n in names if n],
                    {k: kv.get(c, "") for k, c in rule.attrs.items()}, source=d.id)
    elif rule.mode == "file":
        if not d.main_entity:
            return
        rec = (t.records() or [{}])[0]
        names = [rec.get(n, "") for n in rule.names]
        idx.add(d.main_entity, rule.type, names[0] if names and names[0] else None, [n for n in names if n],
                source=d.id)
        for rel, col in rule.relations.items():
            if rec.get(col):
                idx.relations.add((d.main_entity, rel, rec[col]))


def _person_from(idx: EntityIndex, author: str | None, source: str) -> None:
    if not author:
        return
    m = _PERSON.match(author.strip())
    if not m or _NOT_PERSON.search(author):
        return
    name, title = m.group(1), m.group(2)
    idx.add("person:" + slug(name), "person", name, attrs={"title": title}, source=source)


def link_documents(docs: list[CatalogDoc], idx: EntityIndex) -> list[tuple[str, str, str, int]]:
    """Resolve name-based main entities and collect (doc, entity, role, mentions) links."""
    links = []
    for d in docs:
        if d.main_entity_raw and d.main_entity_kind == "name":
            d.main_entity = idx.resolve(d.main_entity_raw)
        counts = idx.find_mentions(d.text)
        if d.main_entity:
            links.append((d.id, d.main_entity, "main", counts.pop(d.main_entity, 0)))
        links += [(d.id, eid, "mention", n) for eid, n in counts.items()]
    return links
