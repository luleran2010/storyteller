"""Project assumptions and derived memberships of facts and issues (plan 5.4, 5.9).

A fact read from a document that belongs to a project, whose type the project lists in
``assumption_sources``, for an attribute with ``project_override: true``, becomes a *project* fact: it
is moved out of company-level resolution (rule 6). Assumptions declared in projects.yaml are added as
project facts with origin ``profile``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from storyteller.facts.extract import Fact, entity_of
from storyteller.facts.store import FactStore, now
from storyteller.profile import Profile


def split_project_facts(profile: Profile, facts: list[Fact], doc_types: dict[str, str],
                        doc_projects: dict[str, set[str]], store_rules: FactStore | None = None) -> list[Fact]:
    """Return the fact list with project-sourced assumptions moved to their projects, plus profile assumptions."""
    rules = store_rules
    out: list[Fact] = []
    for f in facts:
        moved = False
        for p in profile.projects:
            if (f.doc_id and doc_types.get(f.doc_id) in p.assumption_sources and p.id in doc_projects.get(f.doc_id, ())
                    and rules is not None and rules._rule(f.key)[1].get("project_override")):
                out.append(replace(f, project_id=p.id, qualifiers={**f.qualifiers, "basis": "project_assumption"}))
                moved = True
        if not moved:
            out.append(f)
    for p in profile.projects:
        for a in p.assumptions:
            out.append(Fact(a.key, str(a.value), a.unit, False, "", None, a.reason, "profile",
                            {"basis": "project_assumption"}, entity_of(a.key), 1.0, p.id))
    return out


def derive_memberships(con: sqlite3.Connection, store: FactStore, issues: list) -> int:
    """Facts join the projects of their winning document and of their entity; issues those of their fact."""
    doc_projects: dict[str, set[str]] = {}
    ent_projects: dict[str, set[str]] = {}
    for pid, kind, oid in con.execute("SELECT project_id, object_kind, object_id FROM project_members "
                                      "WHERE origin NOT IN ('excluded','suggested')"):
        if kind == "document":
            doc_projects.setdefault(oid, set()).add(pid)
        elif kind == "entity":
            ent_projects.setdefault(oid, set()).add(pid)
    excluded = {(r[0], r[1], r[2]) for r in con.execute(
        "SELECT project_id, object_kind, object_id FROM project_members WHERE origin='excluded'")}
    rows: dict[tuple[str, str, str], str] = {}
    fact_projects: dict[str, set[str]] = {}
    for key in store.find_keys():
        r = store.get(key)
        if r is None:
            continue
        ps = {}
        for pid in doc_projects.get(r.winner.doc_id, ()):
            ps[pid] = f"evidence {r.winner.doc_id}"
        ent = entity_of(key)
        for pid in ent_projects.get(ent or "", ()):
            ps.setdefault(pid, f"entity {ent}")
        fact_projects[key] = set(ps)
        for pid, reason in ps.items():
            rows[(pid, "fact", key)] = reason
    for (pid, key) in store.project_facts:
        rows[(pid, "fact", key)] = "project assumption"
    for i in issues:
        for pid in fact_projects.get(i.fact_key or "", set()) | ({i.project_id} if i.project_id else set()):
            rows[(pid, "issue", i.id)] = f"fact {i.fact_key}" if i.fact_key else "project"
        if i.type == "coverage":
            for pid in ent_projects.get(i.entity_id or "", ()):
                rows[(pid, "issue", i.id)] = f"entity {i.entity_id}"
    t = now()
    with con:
        con.execute("DELETE FROM project_members WHERE origin='derived' AND object_kind IN ('fact','issue')")
        for (pid, kind, oid), reason in rows.items():
            if (pid, kind, oid) not in excluded:
                con.execute("INSERT OR IGNORE INTO project_members VALUES (?,?,?,?,?,?,?)",
                            (pid, kind, oid, "derived", reason, "system", t))
    return len(rows)
