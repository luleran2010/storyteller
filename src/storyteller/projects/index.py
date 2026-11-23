"""Project index (plan 5.9): projects are categories over any objects.

Phase 2 covers rule-based membership of documents and entities, manual additions and exclusions.
Rule members are recomputed from scratch; manual members and exclusions survive recomputation.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from storyteller.ingest.catalog import CatalogDoc
from storyteller.profile import Profile, glob_match


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sync_projects(con: sqlite3.Connection, profile: Profile) -> None:
    for p in profile.projects:
        period = p.period or {}
        con.execute(
            """INSERT INTO projects(id, name, kind, status, period_from, period_to, definition_json, updated_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, kind=excluded.kind, status=excluded.status,
                 period_from=excluded.period_from, period_to=excluded.period_to,
                 definition_json=excluded.definition_json, updated_at=excluded.updated_at""",
            (p.id, p.name, p.kind, p.status, str(period.get("from") or "") or None, str(period.get("to") or "") or None,
             p.model_dump_json(), _now()),
        )


def rule_members(profile: Profile, docs: list[CatalogDoc],
                 links: list[tuple[str, str, str, int]]) -> dict[str, dict[tuple[str, str], str]]:
    """project id -> {(object_kind, object_id): reason} from the profile rules."""
    by_entity: dict[str, list[tuple[str, str]]] = {}
    for doc_id, eid, role, _ in links:
        by_entity.setdefault(eid, []).append((doc_id, role))
    out: dict[str, dict[tuple[str, str], str]] = {}
    for p in profile.projects:
        m: dict[tuple[str, str], str] = {}
        for d in docs:
            for g in p.rules.paths:
                if glob_match(d.id, g):
                    m.setdefault(("document", d.id), f"path {g}")
                    break
            if d.doc_type in p.rules.doc_types and d.status == "current":
                m.setdefault(("document", d.id), f"shared doc type {d.doc_type}")
        for ref in p.rules.entities:
            m.setdefault(("entity", ref.id), "listed entity")
            for doc_id, role in by_entity.get(ref.id, []):
                if ref.link == "main" and role != "main":
                    continue
                m.setdefault(("document", doc_id), f"entity {ref.id} ({role})")
        out[p.id] = m
    return out


def recompute_rule_members(con: sqlite3.Connection, profile: Profile, docs: list[CatalogDoc],
                           links: list[tuple[str, str, str, int]]) -> None:
    con.execute("DELETE FROM project_members WHERE origin = 'rule'")
    excluded = {(r[0], r[1], r[2]) for r in con.execute(
        "SELECT project_id, object_kind, object_id FROM project_members WHERE origin IN ('excluded', 'manual')")}
    now = _now()
    for pid, members in rule_members(profile, docs, links).items():
        for (kind, oid), reason in members.items():
            if (pid, kind, oid) in excluded:
                continue
            # a rule match replaces a pending suggestion or a derived membership of the same object
            con.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)",
                        (pid, kind, oid, "rule", reason, "profile", now))


NOT_MEMBERS = ("fact", "issue", "claim")     # they come from the project's documents (projects.scope)


def _member_kind(kind: str) -> None:
    if kind in NOT_MEMBERS:
        raise ValueError(f"a {kind} is not a project member: it comes from the project's documents")


def add_member(con: sqlite3.Connection, project_id: str, kind: str, object_id: str, reason: str, user: str) -> None:
    _member_kind(kind)
    if not reason.strip():
        raise ValueError("A manual membership needs a reason")
    con.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)",
                (project_id, kind, object_id, "manual", reason, user, _now()))


def exclude_member(con: sqlite3.Connection, project_id: str, kind: str, object_id: str, reason: str, user: str) -> None:
    """Manual removal; stored as an exclusion so recomputation does not re-add it."""
    _member_kind(kind)
    if not reason.strip():
        raise ValueError("Removing a member needs a reason")
    con.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)",
                (project_id, kind, object_id, "excluded", reason, user, _now()))


def members(con: sqlite3.Connection, project_id: str, kind: str | None = None,
            include_excluded: bool = False) -> list[sqlite3.Row]:
    q = "SELECT * FROM project_members WHERE project_id = ?"
    args: list = [project_id]
    if kind:
        q += " AND object_kind = ?"
        args.append(kind)
    if not include_excluded:
        q += " AND origin NOT IN ('excluded', 'suggested')"
    return list(con.execute(q + " ORDER BY object_kind, object_id", args))


def projects_of(con: sqlite3.Connection, kind: str, object_id: str) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT project_id FROM project_members WHERE object_kind=? AND object_id=? "
        "AND origin NOT IN ('excluded', 'suggested') ORDER BY project_id", (kind, object_id))]


def definition(con: sqlite3.Connection, project_id: str) -> dict:
    row = con.execute("SELECT definition_json FROM projects WHERE id=?", (project_id,)).fetchone()
    return json.loads(row[0]) if row else {}
