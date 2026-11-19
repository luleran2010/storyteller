"""Data requests: someone is asked for a value a calculation needs and the facts do not have.

A request names the fact key (the binding, with any '|filter', as the calculation runner writes it), the project
scope, the calculation it is for, and who is asked: an app user, an entity (a person from the documents, a supplier, a
customer) or a name typed in. The app sends nothing: a request to someone without a login is a message the user sends
themselves.

There is no separate answer step. The value arrives the ways values always arrive (a manual value with a reason, or a
new document and re-ingest), and ``sync`` closes every open request whose binding now resolves, with the source of the
value. Every step is audited.
"""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING, Any

from storyteller.facts.store import audit, now

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

REQUESTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS data_requests (
  id INTEGER PRIMARY KEY,
  fact_key TEXT NOT NULL,               -- the binding, with any |filter, as the calculation runner writes it
  label TEXT NOT NULL,
  project_id TEXT,
  module TEXT, params_json TEXT,        -- the calculation it is for (optional)
  recipient_kind TEXT NOT NULL,         -- user | entity | text
  recipient_id TEXT,                    -- user id or entity id; empty for a typed name
  recipient_name TEXT NOT NULL,         -- as shown when the request was made
  message TEXT, due_date TEXT,
  status TEXT NOT NULL,                 -- open | answered | cancelled
  requested_by TEXT NOT NULL, created_at TEXT NOT NULL,
  closed_at TEXT, closed_by TEXT,
  answer_source TEXT,                   -- the document the value came from, or manual:<user>
  cancel_reason TEXT
);
CREATE INDEX IF NOT EXISTS data_requests_status ON data_requests(status);
"""
RECIPIENT_KINDS = ("user", "entity", "text")
STATUSES = ("open", "answered", "cancelled")


class RequestError(ValueError):
    """A request the workflow refuses; ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _row(r: sqlite3.Row) -> dict[str, Any]:
    d = dict(r)
    d["params"] = json.loads(d.pop("params_json") or "{}")
    return d


class DataRequests:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.con: sqlite3.Connection = ws.catalog
        self.con.executescript(REQUESTS_SCHEMA)

    # -- reading -----------------------------------------------------------------------------------------------------
    def get(self, rid: int) -> dict[str, Any]:
        r = self.con.execute("SELECT * FROM data_requests WHERE id=?", (rid,)).fetchone()
        if r is None:
            raise KeyError(f"unknown request {rid}")
        return _row(r)

    def list(self, *, asked_by: str | None = None, asked_of: tuple[str, str | None] | None = None,
             status: str | None = None, project: str | None = None, fact_key: str | None = None
             ) -> list[dict[str, Any]]:
        """``asked_of`` is (user id, the user's person entity or None): requests to the user or to their person."""
        sql, args = "SELECT * FROM data_requests WHERE 1=1", []
        if asked_by:
            sql += " AND requested_by=?"
            args.append(asked_by)
        if asked_of:
            uid, person = asked_of
            sql += " AND ((recipient_kind='user' AND recipient_id=?) OR (recipient_kind='entity' AND recipient_id=?))"
            args += [uid, person or "\0"]
        if status:
            sql += " AND status=?"
            args.append(status)
        if project:
            sql += " AND project_id=?"
            args.append(project)
        if fact_key:
            sql += " AND fact_key=?"
            args.append(fact_key)
        return [_row(r) for r in self.con.execute(sql + " ORDER BY status != 'open', created_at DESC, id DESC", args)]

    # -- writing -----------------------------------------------------------------------------------------------------
    def create(self, *, fact_key: str, label: str, project: str | None, module: str | None,
               params: dict[str, Any] | None, recipient_kind: str, recipient_id: str | None, recipient_name: str,
               message: str | None, due_date: str | None, user: str) -> dict[str, Any]:
        if recipient_kind not in RECIPIENT_KINDS:
            raise RequestError(f"recipient_kind must be one of {list(RECIPIENT_KINDS)}")
        if not recipient_name.strip():
            raise RequestError("say who is asked (recipient_name)")
        if recipient_kind != "text" and not recipient_id:
            raise RequestError(f"a {recipient_kind} recipient needs recipient_id")
        if recipient_kind == "text":
            recipient_id = None
        from storyteller.calc.runner import ABSENT

        if self.ws.runner.current_hash(fact_key, project) != ABSENT:
            raise RequestError(f"{fact_key} already has a value", 409)
        dup = self.con.execute(
            "SELECT id FROM data_requests WHERE status='open' AND fact_key=? AND project_id IS ? AND recipient_kind=? "
            "AND COALESCE(recipient_id, recipient_name)=?",
            (fact_key, project, recipient_kind, recipient_id or recipient_name.strip())).fetchone()
        if dup:
            raise RequestError(f"{recipient_name} was already asked for {fact_key} (request {dup['id']})", 409)
        with self.con:
            cur = self.con.execute(
                "INSERT INTO data_requests(fact_key, label, project_id, module, params_json, recipient_kind, "
                "recipient_id, recipient_name, message, due_date, status, requested_by, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,'open',?,?)",
                (fact_key, label, project, module, json.dumps(params or {}, default=str), recipient_kind, recipient_id,
                 recipient_name.strip(), (message or "").strip() or None, due_date or None, user, now()))
            rid = cur.lastrowid
            audit(self.con, user, "request.create", "request", str(rid), project, fact_key=fact_key,
                  recipient=f"{recipient_kind}:{recipient_id or recipient_name.strip()}", module=module)
        return self.get(rid)

    def cancel(self, rid: int, reason: str, user: str) -> dict[str, Any]:
        r = self.get(rid)
        if r["status"] != "open":
            raise RequestError(f"request {rid} is {r['status']}, not open", 409)
        if not reason.strip():
            raise RequestError("a reason is required")
        with self.con:
            self.con.execute("UPDATE data_requests SET status='cancelled', closed_at=?, closed_by=?, cancel_reason=? "
                             "WHERE id=?", (now(), user, reason.strip(), rid))
            audit(self.con, user, "request.cancel", "request", str(rid), r["project_id"], fact_key=r["fact_key"],
                  reason=reason.strip())
        return self.get(rid)

    def sync(self) -> list[int]:
        """Close the open requests whose value resolves now (after an ingest or a manual value); their ids."""
        from storyteller.calc.runner import ABSENT

        runner, facts = self.ws.runner, self.ws.facts
        closed: list[int] = []
        rows = list(self.con.execute("SELECT * FROM data_requests WHERE status='open'"))
        if not rows:
            return closed
        with self.con:
            for r in rows:
                key, project = r["fact_key"], r["project_id"]
                if runner.current_hash(key, project) == ABSENT:
                    continue
                source = self._source(key, project, facts)
                self.con.execute("UPDATE data_requests SET status='answered', closed_at=?, closed_by='system', "
                                 "answer_source=? WHERE id=?", (now(), source, r["id"]))
                audit(self.con, "system", "request.answered", "request", str(r["id"]), project, fact_key=key,
                      source=source)
                closed.append(r["id"])
        return closed

    def _source(self, binding: str, project: str | None, facts) -> str | None:
        key, _, filt = binding.partition("|")
        where = dict(kv.split("=", 1) for kv in filt.split(",") if kv) if filt else {}
        keys = facts.find_keys(key) if "*" in key else [key]
        for k in keys:
            r = facts.get(k, where, project)
            if r is None:
                continue
            w = r.winner
            if w.extracted_by == "manual":
                row = self.con.execute("SELECT added_by FROM facts WHERE key=? AND extracted_by='manual' AND "
                                       "project_id IS ?", (k, w.project_id)).fetchone()
                return f"manual:{row['added_by'] if row else '?'}"
            return w.doc_id or (r.evidence[0].source if r.evidence else None)
        return None
