"""LLM project suggestions for documents that match no rule (plan 5.9 step 4, phase 9).

The model sees the active projects (id, name, kind, aliases, rule summary) and a batch of unassigned documents
(title, type, date, main entity, opening text) and proposes, per document, the projects it belongs to (enum of
project ids, with a one-line reason), or none. Suggestions are stored with ``origin = 'suggested'``: every scope
query (retrieval, facts, traces, issues, project member lists) ignores them until a user confirms one, which turns
it into a ``manual`` membership (audited). Rejecting stores an exclusion, so the suggestion is not made again.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from pydantic import Field, create_model

from storyteller.facts.store import audit
from storyteller.llm import LLMError, chat_json

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

BATCH = 12
TEXT_CHARS = 600
PROMPT = """You sort documents of $company into projects. A project is a named set of documents and other objects \
(a tender, a customer engagement, a report). Suggest a project for a document only if the document clearly belongs \
to it: it names the project, its customer, its vessel or its specific request. Shared material (methodology notes, \
general product data, other customers) does not belong to a project. Most documents belong to no project: then \
return an empty list for it.

Projects:
$projects

Documents:
$documents

Return JSON: for every document number, the list of project ids it belongs to (usually empty), each with a one-line \
reason quoting what in the document links it to the project."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def unassigned(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """Current documents with no rule, manual or derived membership, no pending suggestion and no exclusion."""
    return list(con.execute(
        "SELECT id, doc_type, title, doc_date, main_entity, text FROM documents WHERE status='current' AND id NOT IN "
        "(SELECT object_id FROM project_members WHERE object_kind='document') ORDER BY id"))


def _project_lines(con: sqlite3.Connection) -> tuple[list[str], str]:
    rows = con.execute("SELECT id, name, kind, definition_json FROM projects WHERE status='active' ORDER BY id")
    ids, lines = [], []
    for r in rows:
        d = json.loads(r["definition_json"])
        rules = d.get("rules", {})
        ents = [e if isinstance(e, str) else e.get("id") for e in rules.get("entities", [])]
        ids.append(r["id"])
        lines.append(f"- {r['id']}: {r['name']} ({r['kind']}); also called {', '.join(d.get('aliases', [])) or '-'}; "
                     f"linked entities {', '.join(ents) or '-'}; path rules {', '.join(rules.get('paths', [])) or '-'}")
    return ids, "\n".join(lines)


def suggest(ws: Workspace, *, batch: int = BATCH, limit: int | None = None, progress=None) -> list[dict]:
    """Ask the model for suggestions for unassigned documents and store them. Returns the stored suggestions."""
    say = progress or (lambda m: None)
    con = ws.catalog
    ids, projects = _project_lines(con)
    if not ids:
        return []
    item = create_model("Suggestion", project=(Literal[tuple(ids)], ...), reason=(str, Field(max_length=300)))
    docs = unassigned(con)[:limit] if limit else unassigned(con)
    stored: list[dict] = []
    for i in range(0, len(docs), batch):
        chunk = docs[i:i + batch]
        per_doc = create_model("Answer", **{f"d{n}": (list[item], []) for n in range(1, len(chunk) + 1)})
        doc_lines = "\n\n".join(
            f"[d{n}] {d['id']} ({d['doc_type']}, {d['doc_date'] or 'no date'}; main entity {d['main_entity'] or '-'})"
            f"\nTitle: {d['title'] or '-'}\n{' '.join((d['text'] or '').split())[:TEXT_CHARS]}"
            for n, d in enumerate(chunk, 1))
        prompt = PROMPT.replace("$company", ws.profile.company).replace("$projects", projects) \
                       .replace("$documents", doc_lines)
        say(f"suggesting projects for documents {i + 1}-{i + len(chunk)} of {len(docs)}")
        try:
            ans = chat_json(ws.llm, [{"role": "user", "content": prompt}], per_doc, max_tokens=2048)
        except LLMError as e:
            say(f"  skipped: {e}")
            continue
        with con:
            for n, d in enumerate(chunk, 1):
                for s in getattr(ans, f"d{n}"):
                    con.execute("INSERT OR IGNORE INTO project_members VALUES (?,?,?,?,?,?,?)",
                                (s.project, "document", d["id"], "suggested", s.reason.strip(), "llm", now()))
                    stored.append({"project": s.project, "document": d["id"], "reason": s.reason.strip()})
    return stored


def confirm(con: sqlite3.Connection, project: str, kind: str, object_id: str, user: str, reason: str = "") -> None:
    """A user confirms a suggestion: it becomes a manual membership and enters the project scope."""
    row = _suggestion(con, project, kind, object_id)
    why = f"confirmed suggestion: {row['reason']}" + (f" ({reason})" if reason else "")
    with con:
        con.execute("UPDATE project_members SET origin='manual', reason=?, added_by=?, added_at=? WHERE project_id=? "
                    "AND object_kind=? AND object_id=?", (why, user, now(), project, kind, object_id))
        audit(con, user, "project.suggestion_confirmed", kind, object_id, project)


def reject(con: sqlite3.Connection, project: str, kind: str, object_id: str, user: str, reason: str) -> None:
    """A user rejects a suggestion: stored as an exclusion, so it is not suggested again."""
    if not reason.strip():
        raise ValueError("Rejecting a suggestion needs a reason")
    _suggestion(con, project, kind, object_id)
    with con:
        con.execute("UPDATE project_members SET origin='excluded', reason=?, added_by=?, added_at=? WHERE project_id=? "
                    "AND object_kind=? AND object_id=?", (f"rejected suggestion: {reason}", user, now(), project, kind,
                                                          object_id))
        audit(con, user, "project.suggestion_rejected", kind, object_id, project)


def _suggestion(con: sqlite3.Connection, project: str, kind: str, object_id: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM project_members WHERE project_id=? AND object_kind=? AND object_id=? "
                      "AND origin='suggested'", (project, kind, object_id)).fetchone()
    if row is None:
        raise KeyError(f"no suggestion of {kind} {object_id} for project {project}")
    return row
