"""Where a missing value would come from (data requests): the document types that state the attribute, the entity's
document of that type if there is one, and the people or organisations to ask. Inferred from the profile and the
catalog only; nothing here is configured per company yet, so a suggestion says why it is made.

- document types: a type whose ``fields`` list the attribute type, or whose extraction rules (``extract``,
  ``aggregates``, ``llm_extract``) write keys of that shape; ordered by the source rule's precedence
- recipients: the author of the entity's document of that type (it exists but does not state the value), else the
  people who write that type for other entities; a supplier or customer the key is about. Authors become
  ``person:`` entities the same way entity discovery makes them.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from storyteller.entities.index import _NOT_PERSON, _PERSON, slug
from storyteller.facts.extract import entity_of
from storyteller.facts.store import attribute_type

if TYPE_CHECKING:
    from storyteller.profile import DocType
    from storyteller.workspace import Workspace

PARTY_TYPES = {"supplier", "customer"}      # entities that are themselves someone to ask


@dataclass
class DocTypeHint:
    id: str
    label: str
    doc_id: str | None = None           # the entity's current document of this type, if any
    doc_title: str | None = None


@dataclass
class Recipient:
    kind: str                           # entity
    id: str
    name: str
    why: str
    doc_id: str | None = None           # the document of theirs that does not state the value
    doc_title: str | None = None


@dataclass
class Sources:
    doc_types: list[DocTypeHint] = field(default_factory=list)
    recipients: list[Recipient] = field(default_factory=list)


def _templates(node: Any) -> list[str]:
    """Every key template an extraction rule writes ('attribute' and 'fact' values, at any depth)."""
    out: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("attribute", "fact") and isinstance(v, str):
                out.append(v)
            else:
                out += _templates(v)
    elif isinstance(node, list):
        for v in node:
            out += _templates(v)
    return out


def _states(t: DocType, key: str) -> bool:
    """Whether documents of this type can state the fact key (without its '@' point and '|' filter)."""
    plain = key.partition("|")[0].split("@")[0]
    at = attribute_type(plain)
    if any(fnmatch.fnmatchcase(at, f) or fnmatch.fnmatchcase(plain, f) for f in t.fields):
        return True
    for tpl in _templates([t.extract, t.aggregates, t.llm_extract or {}]):
        pattern = re.sub(r"\{[^}]*\}", "*", tpl.split("@")[0])
        # a template whose attribute is a placeholder ('supplier.{doc_entity}.{row}') would match every attribute of
        # the entity type: those rules are covered by the type's fields
        if pattern.rsplit(".", 1)[-1] != "*" and fnmatch.fnmatchcase(plain, pattern):
            return True
    return False


def person_id(author: str | None) -> tuple[str, str] | None:
    """('person:petri_salo', 'Petri Salo') for 'Petri Salo, Senior Test Engineer'; None for a department or no
    author (the same rule entity discovery uses)."""
    if not author:
        return None
    m = _PERSON.match(author.strip())
    if not m or _NOT_PERSON.search(author):
        return None
    return "person:" + slug(m.group(1)), m.group(1)


def suggest_sources(ws: Workspace, fact_key: str) -> Sources:
    profile, idx = ws.profile, ws.entity_index
    key = fact_key.partition("|")[0]
    entity = entity_of(key.replace("*", "x"))

    rule_name, rule = ws.facts._rule(key)
    precedence = list(rule.get("precedence") or [])
    types = [t for t in profile.doc_types if _states(t, key)]
    if rule_name != "default" and precedence:      # an attribute's own rule names the sources it accepts
        types = [t for t in types if t.id in precedence]
    types.sort(key=lambda t: precedence.index(t.id) if t.id in precedence else len(precedence))

    plain = key.split("@")[0]
    attr = attribute_type(plain)
    stating = {f.doc_id for k, fs in ws.facts.facts.items()     # documents stating it for other entities
               if fnmatch.fnmatchcase(attribute_type(k.split("@")[0]), attr) for f in fs}

    out = Sources()
    seen: set[str] = set()

    def add(rid: str, name: str, why: str, doc: Any = None) -> None:
        if rid not in seen and rid in idx.entities:
            seen.add(rid)
            out.recipients.append(Recipient("entity", rid, name, why, doc["id"] if doc else None,
                                            (doc["title"] or doc["id"]) if doc else None))

    for t in types:
        label = t.label or t.id
        rows = [r for r in ws.catalog.execute(
            "SELECT id, title, author, main_entity, status FROM documents WHERE doc_type=? "
            "ORDER BY status != 'current', doc_date DESC, id", (t.id,))]
        current = [r for r in rows if r["status"] == "current"]
        if t.main_entity:                                  # one document per entity (an EPD, a FAT report)
            own = next((r for r in current if entity and r["main_entity"] == entity), None)
        else:                                                # shared documents: the one that states the attribute
            own = next((r for r in current if r["id"] in stating), None)
        out.doc_types.append(DocTypeHint(t.id, label, own["id"] if own else None,
                                         (own["title"] or own["id"]) if own else None))
        if own is not None:
            p = person_id(own["author"])
            if p:
                add(p[0], p[1], f"wrote {own['title'] or own['id']} ({label}), which does not state it", own)
            continue
        none_for = f"; there is none for {entity}" if entity and t.main_entity else ""
        for r in sorted(rows, key=lambda r: r["id"] not in stating):
            p = person_id(r["author"])
            if p:
                add(p[0], p[1], f"writes the {label} documents{none_for}")

    if entity and entity in idx.entities and idx.entities[entity].type in PARTY_TYPES:
        e = idx.entities[entity]
        add(e.id, e.name or e.id, f"the {e.type} the value is about")
    return out
