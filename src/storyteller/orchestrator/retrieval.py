"""Entity-aware retrieval with status labels and project scope (plan 5.3).

Score = cosine similarity + boosts. If a question mentions entity X, every chunk of a document
linked to X is a candidate, and the best chunk of every document whose *main* entity is X is
always included, so a current EPD and its expired predecessor both appear, labelled. Current
documents rank above superseded/expired ones, which stay in the set with their label. With a
project scope, members get a boost; non-members stay, labelled "not in project", unless
``scope_mode="strict"``.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from storyteller.entities.index import EntityIndex
from storyteller.profile import Profile

BOOST_MAIN_ENTITY = 0.12
BOOST_MENTION = 0.05
PENALTY_NOT_CURRENT = 0.06
BOOST_PROJECT = 0.06
MAX_CHUNKS_PER_DOC = 2
MAX_MAIN_CHUNKS = 4


@dataclass
class Hit:
    chunk_id: int
    doc_id: str
    doc_type: str
    doc_type_label: str
    title: str | None
    heading: str | None
    text: str
    score: float
    similarity: float
    status: str
    status_reason: str
    doc_date: str | None
    version: str | None
    main_entity: str | None
    is_table: bool
    in_project: bool | None = None          # None = no project scope
    why: list[str] = field(default_factory=list)


@dataclass
class RetrievalResult:
    query: str
    hits: list[Hit]
    entities: list[str]                     # canonical ids mentioned in the query
    project: str | None
    project_detected: bool = False
    entity_docs: dict[str, dict[str, str]] = field(default_factory=dict)   # mentioned entity -> doc -> role


class Retriever:
    def __init__(self, con: sqlite3.Connection, profile: Profile, index: EntityIndex, embedder, *,
                 query_prefix: str = ""):
        self.con, self.profile, self.index, self.embedder = con, profile, index, embedder
        self.query_prefix = query_prefix
        labels = {t.id: t.label or t.id for t in profile.doc_types}
        self.docs = {r["id"]: dict(r) | {"label": labels.get(r["doc_type"], r["doc_type"])}
                     for r in con.execute("SELECT id, doc_type, title, status, status_reason, doc_date, version, "
                                          "main_entity, is_table FROM documents")}
        rows = list(con.execute("SELECT id, doc_id, heading, text, embedding FROM chunks ORDER BY id"))
        self.chunks = [(r["id"], r["doc_id"], r["heading"], r["text"]) for r in rows]
        mat = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 1))
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self.matrix = mat / np.where(norms == 0, 1, norms)
        self.links: dict[str, dict[str, str]] = {}      # entity -> doc -> role
        for r in con.execute("SELECT doc_id, entity_id, role FROM doc_entities"):
            self.links.setdefault(r["entity_id"], {})[r["doc_id"]] = r["role"]
        self.project_aliases = {a.lower(): p.id for p in profile.projects for a in (p.id, p.name, *p.aliases)}

    # -- project scope --------------------------------------------------------------------------
    def detect_project(self, text: str) -> str | None:
        """A project named in the text ("for the T1 tender") sets the scope."""
        for alias in sorted(self.project_aliases, key=len, reverse=True):
            if re.search(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", text, re.IGNORECASE):
                return self.project_aliases[alias]
        return None

    def project_docs(self, project: str) -> set[str]:
        return {r[0] for r in self.con.execute(
            "SELECT object_id FROM project_members WHERE project_id=? AND object_kind='document' "
            "AND origin NOT IN ('excluded','suggested')", (project,))}

    # -- search ---------------------------------------------------------------------------------
    def search(self, query: str, *, top_k: int = 8, project: str | None = None,
               scope_mode: Literal["boost", "strict"] = "boost", extra_entities: list[str] | None = None,
               detect_project: bool = True) -> RetrievalResult:
        detected = False
        if project is None and detect_project:
            project = self.detect_project(query)
            detected = project is not None
        entities = list(dict.fromkeys([*self.index.find_mentions(query), *(extra_entities or [])]))
        members = self.project_docs(project) if project else set()

        qv = np.asarray(self.embedder.embed([self.query_prefix + query])[0], dtype=np.float32)
        qv = qv / (np.linalg.norm(qv) or 1)
        sims = self.matrix @ qv if len(self.chunks) else np.zeros(0)

        scored: list[Hit] = []
        for i, (cid, doc_id, heading, text) in enumerate(self.chunks):
            d = self.docs[doc_id]
            in_project = (doc_id in members) if project else None
            if project and scope_mode == "strict" and not in_project:
                continue
            sim = float(sims[i])
            score, why = sim, []
            for e in entities:
                role = self.links.get(e, {}).get(doc_id)
                if role == "main":
                    score += BOOST_MAIN_ENTITY
                    why.append(f"about {e}")
                elif role == "mention":
                    score += BOOST_MENTION
                    why.append(f"mentions {e}")
            if d["status"] != "current":
                score -= PENALTY_NOT_CURRENT
            if in_project:
                score += BOOST_PROJECT
                why.append(f"in project {project}")
            scored.append(Hit(cid, doc_id, d["doc_type"], d["label"], d["title"], heading, text, score, sim,
                              d["status"], d["status_reason"], d["doc_date"], d["version"], d["main_entity"],
                              bool(d["is_table"]), in_project, why))
        scored.sort(key=lambda h: h.score, reverse=True)

        picked: list[Hit] = []
        per_doc: dict[str, int] = {}
        for h in scored:
            if len(picked) >= top_k:
                break
            if per_doc.get(h.doc_id, 0) < MAX_CHUNKS_PER_DOC:
                picked.append(h)
                per_doc[h.doc_id] = per_doc.get(h.doc_id, 0) + 1
        # Entity coverage: every document whose main entity was mentioned is included, so version
        # alternatives (current vs expired EPD) are both visible with their status. A current one
        # contributes up to MAX_MAIN_CHUNKS chunks (its value is often not in the best-matching
        # chunk); an outdated one contributes its best chunk only.
        picked_ids = {h.chunk_id for h in picked}
        for e in entities:
            for doc_id, role in self.links.get(e, {}).items():
                if role != "main":
                    continue
                limit = MAX_MAIN_CHUNKS if self.docs[doc_id]["status"] == "current" else 1
                for h in (h for h in scored if h.doc_id == doc_id and h.chunk_id not in picked_ids):
                    if per_doc.get(doc_id, 0) >= limit:
                        break
                    h.why.append("entity coverage")
                    picked.append(h)
                    picked_ids.add(h.chunk_id)
                    per_doc[doc_id] = per_doc.get(doc_id, 0) + 1
        return RetrievalResult(query, picked, entities, project, detected,
                               {e: dict(self.links.get(e, {})) for e in entities})
