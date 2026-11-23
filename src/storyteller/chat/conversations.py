"""Persisted conversations (plan 5.8): history, fact references and project scope survive a restart.

Tables in app.sqlite:
    conversations(id, workspace, user, title, project_id, created_at, updated_at)
    messages(conversation_id, seq, role, content_json)       the agent's message history, append-only
    fact_books(conversation_id, json)                         the fact references, in order (F1, F2, ...)
    turns(id, conversation_id, seq, user, message, focus, done_json, created_at)   what the UI shows; feedback target
    chat_feedback(id, turn_id, user, kind, flag_id, comment, created_at)
"""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from storyteller.chat.facts import FactBook
from storyteller.chat.markers import MarkerError

if TYPE_CHECKING:
    from storyteller.chat.agent import Agent
    from storyteller.workspace import Workspace

CHAT_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, workspace TEXT NOT NULL, user TEXT NOT NULL, title TEXT, project_id TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  conversation_id TEXT NOT NULL, seq INTEGER NOT NULL, role TEXT NOT NULL, content_json TEXT NOT NULL,
  PRIMARY KEY (conversation_id, seq)
);
CREATE TABLE IF NOT EXISTS fact_books (conversation_id TEXT PRIMARY KEY, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS turns (
  id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, seq INTEGER NOT NULL, user TEXT NOT NULL,
  message TEXT NOT NULL, focus TEXT, done_json TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id TEXT NOT NULL, user TEXT NOT NULL, kind TEXT NOT NULL,
  flag_id TEXT, comment TEXT, created_at TEXT NOT NULL
);
"""
FEEDBACK_KINDS = ("up", "down", "flag_wrong")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Busy(RuntimeError):
    pass


class ChatService:
    def __init__(self, ws: Workspace, agent: Agent | None = None):
        self.ws = ws
        self.con = ws.app
        self.con.executescript(CHAT_SCHEMA)
        self._agent = agent
        self._locks: dict[str, threading.Lock] = {}

    @property
    def agent(self) -> Agent:
        if self._agent is None:
            from storyteller.chat.agent import Agent

            self._agent = Agent(self.ws)
        return self._agent

    # -- conversations ----------------------------------------------------------------------------------------------
    def create(self, user: str, project: str | None = None, title: str | None = None) -> dict:
        if project:
            self._check_project(project)
        cid = uuid.uuid4().hex[:12]
        t = now()
        with self.con:
            self.con.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?)",
                             (cid, self.ws.ws.id, user, title, project, t, t))
        if project:
            self._member(project, cid)
        return self.get(cid)

    def _check_project(self, project: str) -> None:
        if not self.ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (project,)).fetchone():
            raise KeyError(f"unknown project {project}")

    def _member(self, project: str, cid: str) -> None:
        with self.ws.catalog:
            self.ws.catalog.execute("INSERT OR IGNORE INTO project_members VALUES (?,?,?,?,?,?,?)",
                                    (project, "conversation", cid, "derived", "conversation in this project scope",
                                     "system", now()))

    def set_project(self, cid: str, project: str | None) -> dict:
        """Change the conversation's scope (the composer's project chip): the next message is answered in it."""
        self.get(cid)
        if project:
            self._check_project(project)
        with self.con:
            self.con.execute("UPDATE conversations SET project_id=?, updated_at=? WHERE id=?", (project, now(), cid))
        with self.ws.catalog:
            self.ws.catalog.execute("DELETE FROM project_members WHERE object_kind='conversation' AND object_id=? "
                                    "AND origin='derived'", (cid,))
        if project:
            self._member(project, cid)
        return self.get(cid)

    def list(self, user: str | None = None, project: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM conversations WHERE 1=1", []
        if user:
            q, args = q + " AND user=?", [*args, user]
        if project:
            q, args = q + " AND project_id=?", [*args, project]
        return [dict(r) for r in self.con.execute(q + " ORDER BY updated_at DESC", args)]

    def get(self, cid: str) -> dict:
        row = self.con.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
        if row is None:
            raise KeyError(f"unknown conversation {cid}")
        turns = [{**{k: r[k] for k in ("id", "seq", "user", "message", "focus", "created_at")},
                  "done": json.loads(r["done_json"]) if r["done_json"] else None}
                 for r in self.con.execute("SELECT * FROM turns WHERE conversation_id=? ORDER BY seq", (cid,))]
        return {**dict(row), "turns": turns}

    def delete(self, cid: str) -> None:
        self.get(cid)
        with self.con:
            for table in ("messages", "fact_books", "turns"):
                self.con.execute(f"DELETE FROM {table} WHERE conversation_id=?", (cid,))
            self.con.execute("DELETE FROM conversations WHERE id=?", (cid,))
        with self.ws.catalog:
            self.ws.catalog.execute("DELETE FROM project_members WHERE object_kind='conversation' AND object_id=?",
                                    (cid,))

    # -- state ------------------------------------------------------------------------------------------------------
    def history(self, cid: str) -> list[dict]:
        return [{"role": r["role"], "content": json.loads(r["content_json"])}
                for r in self.con.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY seq", (cid,))]

    def book(self, cid: str) -> FactBook:
        """Restore the fact references in their original order, so {{F3}} keeps meaning the same value."""
        row = self.con.execute("SELECT json FROM fact_books WHERE conversation_id=?", (cid,)).fetchone()
        book = FactBook()
        for marker in json.loads(row["json"]) if row else []:
            try:
                book.add_marker(self.agent.resolver, marker)
            except MarkerError:     # the trace or fact is gone: keep the numbering of later references
                book.skip()
        book.start_turn()
        return book

    def _save(self, cid: str, messages: list[dict], start: int, book: FactBook) -> None:
        with self.con:
            self.con.executemany("INSERT OR REPLACE INTO messages VALUES (?,?,?,?)",
                                 [(cid, i, m["role"], json.dumps(m["content"], ensure_ascii=False, default=str))
                                  for i, m in enumerate(messages) if i >= start])
            self.con.execute("INSERT OR REPLACE INTO fact_books VALUES (?,?)",
                             (cid, json.dumps([f.marker for f in book.facts.values()])))

    # -- a turn -----------------------------------------------------------------------------------------------------
    def send(self, cid: str, message: str, *, user: str, focus: str | None = None,
             run: str = "chat") -> Iterator[dict[str, Any]]:
        """Stream one turn's events and persist history, fact references and the final answer."""
        conv = self.get(cid)
        lock = self._locks.setdefault(cid, threading.Lock())
        if not lock.acquire(blocking=False):
            raise Busy("This conversation is still answering the previous message.")
        try:
            project = conv["project_id"]
            if focus and focus.startswith("project:"):     # a project focus sets the conversation's scope
                project = focus.split(":", 1)[1]
                self._check_project(project)
                if project != conv["project_id"]:
                    with self.con:
                        self.con.execute("UPDATE conversations SET project_id=? WHERE id=?", (project, cid))
                    self._member(project, cid)
            messages = self.history(cid)
            start = len(messages)
            book = self.book(cid)
            tid = uuid.uuid4().hex[:12]
            seq = len(conv["turns"])
            done = None
            for ev in self.agent.run(messages, message, focus=focus, book=book, project=project, run=run):
                if ev["type"] == "done":
                    done = {**ev, "turn_id": tid, "project": project}
                    ev = done
                yield ev
            self._save(cid, messages, start, book)
            with self.con:
                self.con.execute("INSERT INTO turns VALUES (?,?,?,?,?,?,?,?)",
                                 (tid, cid, seq, user, message, focus,
                                  json.dumps(done, ensure_ascii=False, default=str) if done else None, now()))
                title = conv["title"] or message[:60]
                self.con.execute("UPDATE conversations SET title=?, updated_at=? WHERE id=?", (title, now(), cid))
        finally:
            lock.release()

    def feedback(self, turn_id: str, user: str, kind: str, flag_id: str | None = None,
                 comment: str | None = None) -> None:
        if kind not in FEEDBACK_KINDS:
            raise ValueError(f"kind must be one of {FEEDBACK_KINDS}")
        if not self.con.execute("SELECT 1 FROM turns WHERE id=?", (turn_id,)).fetchone():
            raise KeyError(f"unknown message {turn_id}")
        with self.con:
            self.con.execute("INSERT INTO chat_feedback(turn_id, user, kind, flag_id, comment, created_at) "
                             "VALUES (?,?,?,?,?,?)", (turn_id, user, kind, flag_id, comment, now()))
