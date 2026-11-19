"""Where a missing value would come from (data requests): the document types that state the attribute, the entity's
document of that type if there is one, and the people or organisations to ask. Inferred from the profile and the
catalog only; nothing here is configured per company yet, so a suggestion says why it is made.

- document types: a type whose ``fields`` list the attribute type, or whose extraction rules (``extract``,
  ``aggregates``, ``llm_extract``) write keys of that shape; ordered by the source rule's precedence, and in a
  project scope the project's ``assumption_sources`` first (where the rule allows a project assumption)
- recipients: the author of the entity's document of that type (it exists but does not state the value), else the
  people who write that type for other entities; a supplier or customer the key is about; in a project scope, the
  project's customers. Authors become ``person:`` entities the same way entity discovery makes them.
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
    from storyteller.profile import DocType, ProjectDef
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


def suggest_sources(ws: Workspace, fact_key: str, project: str | None = None) -> Sources:
    profile, idx = ws.profile, ws.entity_index
    key = fact_key.partition("|")[0]
    entity = entity_of(key.replace("*", "x"))
    rule = ws.facts._rule(key)[1]
    proj: ProjectDef | None = None
    if project:
        try:
            proj = profile.project(project)
        except KeyError:
            proj = None
    in_project = bool(proj and rule.get("project_override"))

    rule_name, rule = ws.facts._rule(key)
    precedence = list(rule.get("precedence") or [])
    types = [t for t in profile.doc_types if _states(t, key)]
    if rule_name != "default" and precedence:      # an attribute's own rule names the sources it accepts
        types = [t for t in types if t.id in precedence]
    if in_project:
        precedence = [*proj.assumption_sources, *(p for p in precedence if p not in proj.assumption_sources)]
        types += [t for t in profile.doc_types if t.id in proj.assumption_sources and t not in types]
    elif proj is None:      # a project's own sources (tender requests) are no source for a company-level value
        project_only = {s for p in profile.projects for s in p.assumption_sources}
        types = [t for t in types if t.id not in project_only] or types
    types.sort(key=lambda t: precedence.index(t.id) if t.id in precedence else len(precedence))

    plain = key.split("@")[0]
    attr = attribute_type(plain)
    stating = {f.doc_id for k, fs in ws.facts.facts.items()     # documents stating it for other entities
               if fnmatch.fnmatchcase(attribute_type(k.split("@")[0]), attr) for f in fs}
    members: set[str] = set()
    if in_project:
        members = {r[0] for r in ws.catalog.execute(
            "SELECT object_id FROM project_members WHERE project_id=? AND object_kind='document' "
            "AND origin NOT IN ('excluded','suggested')", (project,))}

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
        if in_project and t.id in proj.assumption_sources:     # the project's own document of that type
            own = next((r for r in current if r["id"] in members), None)
        elif t.main_entity:                                  # one document per entity (an EPD, a FAT report)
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
    if in_project:
        for ref in proj.rules.entities:
            e = idx.entities.get(ref.id)
            if e is not None and e.type == "customer":
                src = ", ".join(proj.assumption_sources) or "its documents"
                add(e.id, e.name or e.id, f"customer of {proj.name}; project assumptions come from {src}")
    return out
