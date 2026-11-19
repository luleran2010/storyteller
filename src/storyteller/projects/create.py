"""Create a project in the app (frontend plan 3.8 "Create project"): name, kind, period and initial rules, with a
preview of the members the rules give before saving.

A project is part of the company profile: it is appended to ``projects.yaml`` (the file keeps its comments; the
entry says who created it), so a re-ingest keeps it. It is also written to the catalog at once, with its rule
members (documents by path, by listed entity and by shared document type, as at ingest) and the memberships derived
from them (facts and issues of its documents and entities, calculations whose evidence is one of its documents).

Assumption sources (documents whose assumptions become project assumptions) are kept in the definition but only take
effect at the next ingest, when facts are split between company level and projects.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import ValidationError

from storyteller.facts.store import audit, now
from storyteller.profile import ProjectDef
from storyteller.projects.index import rule_members, sync_projects

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

PROJECTS_FILE = "projects.yaml"
ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")


class ProjectError(ValueError):
    """A definition the app refuses; ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def definition(raw: dict[str, Any], ws: Workspace, *, new: bool = True) -> ProjectDef:
    """A checked project definition from the request fields (id, name, kind, aliases, period, rules,
    assumption_sources)."""
    pid = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()
    if not ID.match(pid):
        raise ProjectError("the id starts with a letter and has at most 32 letters, digits, '-' or '_'")
    if not name:
        raise ProjectError("a project needs a name")
    if new and (pid.lower() in {p.id.lower() for p in ws.profile.projects} or ws.catalog.execute(
            "SELECT 1 FROM projects WHERE lower(id)=lower(?)", (pid,)).fetchone()):
        raise ProjectError(f"there is already a project {pid}", 409)
    rules = dict(raw.get("rules") or {})
    paths = [p.strip() for p in rules.get("paths") or [] if str(p).strip()]
    types = {t.id for t in ws.profile.doc_types}
    unknown = [t for t in [*(rules.get("doc_types") or []), *(raw.get("assumption_sources") or [])] if t not in types]
    if unknown:
        raise ProjectError(f"unknown document types: {', '.join(unknown)}")
    entities = []
    for e in rules.get("entities") or []:
        ref = e if isinstance(e, dict) else {"id": e}
        if ref.get("id") not in ws.entity_index.entities:
            raise ProjectError(f"unknown entity {ref.get('id')}")
        entities.append({"id": ref["id"], "link": ref.get("link") or "any"})
    period = {k: v for k, v in (raw.get("period") or {}).items() if v}
    payload = {"id": pid, "name": name, "kind": (str(raw.get("kind") or "").strip() or None),
               "aliases": [a.strip() for a in raw.get("aliases") or [] if str(a).strip()],
               "period": period or None, "status": "active",
               "rules": {"paths": paths, "entities": entities, "doc_types": list(rules.get("doc_types") or [])},
               "assumption_sources": list(raw.get("assumption_sources") or [])}
    try:
        p = ProjectDef.model_validate(payload)
    except ValidationError as e:
        raise ProjectError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from None
    if p.period and p.period.get("from") and p.period.get("to") and p.period["from"] > p.period["to"]:
        raise ProjectError("the period ends before it starts")
    return p


def _docs_and_links(con: sqlite3.Connection) -> tuple[list[Any], list[tuple[str, str, str, int]]]:
    docs = [SimpleNamespace(id=r["id"], doc_type=r["doc_type"], status=r["status"])
            for r in con.execute("SELECT id, doc_type, status FROM documents")]
    links = [(r["doc_id"], r["entity_id"], r["role"], r["mentions"])
             for r in con.execute("SELECT doc_id, entity_id, role, mentions FROM doc_entities")]
    return docs, links


def preview(ws: Workspace, p: ProjectDef) -> dict[tuple[str, str], str]:
    """{(object_kind, object_id): reason} the project's rules would add, as ingest computes them."""
    docs, links = _docs_and_links(ws.catalog)
    return rule_members(SimpleNamespace(projects=[p]), docs, links)[p.id]   # type: ignore[arg-type]


def _yaml_entry(p: ProjectDef, user: str) -> str:
    d: dict[str, Any] = {"id": p.id, "name": p.name}
    if p.kind:
        d["kind"] = p.kind
    if p.aliases:
        d["aliases"] = p.aliases
    if p.period:
        d["period"] = {k: v for k, v in p.period.items()}
    d["status"] = p.status
    rules: dict[str, Any] = {}
    if p.rules.paths:
        rules["paths"] = p.rules.paths
    if p.rules.entities:
        rules["entities"] = [r.id if r.link == "any" else {"id": r.id, "link": r.link} for r in p.rules.entities]
    if p.rules.doc_types:
        rules["doc_types"] = p.rules.doc_types
    if rules:
        d["rules"] = rules
    d["assumption_sources"] = p.assumption_sources
    body = yaml.safe_dump([d], sort_keys=False, allow_unicode=True, default_flow_style=None, width=110)
    return f"# created in the app by {user} on {date.today().isoformat()}\n{body}"


def append_to_profile(profile_dir: Path, p: ProjectDef, user: str) -> None:
    path = Path(profile_dir) / PROJECTS_FILE
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")     # one blank line before the entry
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(sep + _yaml_entry(p, user))


def create(ws: Workspace, p: ProjectDef, user: str) -> dict[tuple[str, str], str]:
    """Save the project (profile and catalog) with its rule and derived members; returns the rule members."""
    from storyteller.workspace import _DERIVED

    members = preview(ws, p)
    profile_dir = ws.profile.root
    con, t = ws.catalog, now()
    with con:       # the catalog rows are kept only if the profile was written (the last step)
        sync_projects(con, SimpleNamespace(projects=[p]))   # type: ignore[arg-type]
        for (kind, oid), reason in members.items():
            con.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)",
                        (p.id, kind, oid, "rule", reason, "profile", t))
        docs = {oid for kind, oid in members if kind == "document"}
        traces = {r["trace_id"] for r in ws.store.execute("SELECT trace_id, sources_json, evidence_source FROM calc_inputs")
                  if docs & ({r["evidence_source"]} | set(json.loads(r["sources_json"] or "[]")))}
        for tid in sorted(traces):
            con.execute("INSERT OR IGNORE INTO project_members VALUES (?,?,?,?,?,?,?)",
                        (p.id, "trace", tid, "derived", "evidence in a project document", "system", t))
        audit(con, user, "project.create", "project", p.id, p.id, name=p.name, project_kind=p.kind,
              rules=json.loads(p.rules.model_dump_json()), assumption_sources=p.assumption_sources,
              members=len(members))
        append_to_profile(profile_dir, p, user)
    for name in ("profile", *_DERIVED):          # the profile now lists the project
        ws.__dict__.pop(name, None)
    ws.refresh_issues()                           # facts and issues of its documents and entities join it
    return members
