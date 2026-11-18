"""What the chat model is told about the conversation's scope and the user's focus, at the top of each message.

The tools already work in the conversation's project (values with its project assumptions, its calculations, its
documents first), but the model has to know that it is in a project, what the project covers, and what a focus id
such as ``trace:fueleu_vessel:58340ed62e6e`` is, or it answers for the company and ignores the selection.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

NOT_SUBJECTS = {"claim", "person"}
MAX_ENTITIES = 20
MAX_DOCUMENTS = 12


def project_entities(ws: Workspace, pid: str) -> list[str]:
    """What a project's texts and answers are about: its entity members, the main entities of its documents, the
    entities those link to (a vessel's engine and operator; the vessels a customer operates), and the entities of
    types that belong to no project (profile entities.general_types). Unknown project: KeyError."""
    if not ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
        raise KeyError(f"unknown project {pid}")
    live = "AND m.origin NOT IN ('excluded', 'suggested')"
    core = {r[0] for r in ws.catalog.execute(
        f"SELECT m.object_id FROM project_members m WHERE m.project_id=? AND m.object_kind='entity' {live}", (pid,))}
    core |= {r[0] for r in ws.catalog.execute(
        f"SELECT d.main_entity FROM project_members m JOIN documents d ON d.id = m.object_id WHERE m.project_id=? "
        f"AND m.object_kind='document' AND d.main_entity IS NOT NULL {live}", (pid,))}
    idx = ws.entity_index
    expand = ws.profile.entities.expand_relations
    linked = {t for s, _r, t in idx.relations if s in core}
    linked |= {s for s, r, t in idx.relations if t in core and r in expand}
    general = set(ws.profile.entities.general_types)
    linked |= {e.id for e in idx.entities.values() if e.type in general}
    return sorted(e for e in core | linked if e in idx.entities and idx.entities[e].type not in NOT_SUBJECTS)


def scope_context(ws: Workspace, project: str | None) -> str:
    """'[Scope: project T1 …]' for a project conversation; empty at company level."""
    if not project:
        return ""
    row = ws.catalog.execute("SELECT name FROM projects WHERE id=?", (project,)).fetchone()
    if row is None:
        return ""
    idx = ws.entity_index
    general = set(ws.profile.entities.general_types)
    ents = [e for e in project_entities(ws, project) if idx.entities[e].type not in general]
    ent_text = ", ".join(f"{e} ({idx.entities[e].name}, {idx.entities[e].type})" if idx.entities[e].name != e
                         else f"{e} ({idx.entities[e].type})" for e in ents[:MAX_ENTITIES])
    docs = [r[0] for r in ws.catalog.execute(
        "SELECT object_id FROM project_members WHERE project_id=? AND object_kind='document' "
        "AND origin NOT IN ('excluded', 'suggested') ORDER BY object_id", (project,))]
    traces = len(ws.traces.list(project=project, superseded=False))
    assumptions = len(ws.facts.project_keys(project))
    lines = [(f"[Scope: this conversation is about project {project} ({row['name']}). Answer for this project unless "
              "the user asks about the company as a whole.")]
    if ent_text:
        lines.append(f"Its entities: {ent_text}.")
    if docs:
        more = f" and {len(docs) - MAX_DOCUMENTS} more" if len(docs) > MAX_DOCUMENTS else ""
        lines.append(f"Its documents ({len(docs)}): {', '.join(docs[:MAX_DOCUMENTS])}{more}.")
    lines.append(f"The tools work in this scope: get_fact gives the project's values ({assumptions} project "
                 f"assumption{'s' if assumptions != 1 else ''} replace company values), list_traces lists its "
                 f"{traces} calculation{'s' if traces != 1 else ''}, run_calc stores new ones in it, and "
                 "search_documents looks in its documents first. Use list_project for its full member list.]")
    return " ".join(lines)


def focus_context(ws: Workspace, focus: str | None) -> str:
    """'[Focus: …]' describing the object the user selected (a calculation, document, entity, narrative, issue,
    project), so the model knows what it is and which tool reads it. The raw id stays in the line."""
    if not focus or ":" not in focus:
        return ""
    kind, oid = focus.split(":", 1)
    desc = ""
    try:
        if kind == "trace":
            r = ws.traces.get_row(oid)
            if r is not None:
                head = "; ".join(f"{k} = {h['value']} {h['unit']}" for k, h in json.loads(r["headline_json"]).items())
                params = ", ".join(f"{k}={v}" for k, v in json.loads(r["params_json"] or "{}").items())
                state = "replaced by " + r["superseded_by"] if r["superseded_by"] else r["status"]
                desc = (f"calculation {oid}: module {r['module']} ({params}), {r['scenario']}, "
                        f"{'project ' + r['project_id'] if r['project_id'] else 'company level'}, period {r['period']}, "
                        f"{state}; headline {head}. Read it with get_summary / get_step (trace_id {oid}).")
        elif kind == "document":
            r = ws.catalog.execute("SELECT * FROM documents WHERE id=?", (oid,)).fetchone()
            if r is not None:
                desc = (f"document {oid}: {r['title'] or oid} ({r['doc_type']}, {r['doc_date'] or 'no date'}, "
                        f"{r['status']}{', about ' + r['main_entity'] if r['main_entity'] else ''}). "
                        f"Read it with read_document.")
        elif kind == "entity":
            if oid in ws.entity_index.entities:
                e = ws.entity_index.entities[oid]
                desc = f"entity {oid} ({e.type}): {ws.entity_index.describe(oid)}. Its values: get_fact."
        elif kind == "narrative":
            n = ws.narratives.get(oid)
            desc = (f"narrative {oid}: \"{n['request']}\" ({n['audience']} audience, {n['status']}"
                    f"{', project ' + n['project_id'] if n['project_id'] else ''}).")
        elif kind == "issue":
            r = ws.catalog.execute("SELECT summary, status FROM issues WHERE id=?", (oid,)).fetchone()
            if r is not None:
                desc = f"data issue {oid} ({r['status']}): {r['summary']}"
        elif kind == "project":
            r = ws.catalog.execute("SELECT name FROM projects WHERE id=?", (oid,)).fetchone()
            if r is not None:
                desc = f"project {oid} ({r['name']}); see the scope above."
    except KeyError:
        desc = ""
    return f"[Focus: {desc}]" if desc else f"[Focus: {focus}]"


def turn_context(ws: Workspace, project: str | None, focus: str | None) -> str:
    """The lines put before the user's message: scope, then focus (each only when set)."""
    return "\n".join(x for x in (scope_context(ws, project), focus_context(ws, focus)) if x)
