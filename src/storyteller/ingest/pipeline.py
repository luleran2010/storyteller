"""Build the catalog: load -> classify/header -> entities -> status -> chunks + embeddings -> projects."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from storyteller.entities.index import EntityIndex, discover, link_documents
from storyteller.ingest.catalog import CatalogDoc, build_doc, chunk_table_text, chunk_text, derive_status
from storyteller.ingest.loaders import iter_corpus, load_file
from storyteller.profile import Profile
from storyteller.projects.index import recompute_rule_members, sync_projects


@dataclass
class IngestStats:
    documents: int
    chunks: int
    entities: int
    by_status: dict[str, int]
    by_type: dict[str, int]
    facts: int = 0
    stale_traces: int = 0
    requests_answered: int = 0
    llm_rejected: int = 0
    issues: dict | None = None


def embed_text(doc: CatalogDoc, heading: str | None, text: str) -> str:
    """What gets embedded: title and heading give a chunk its context."""
    head = " | ".join(x for x in (doc.title, heading) if x)
    return f"{head}\n{text}" if head else text


def build_catalog(con: sqlite3.Connection, corpus: Path, profile: Profile, embedder, *,
                  chunk_chars: int = 1200, chunk_overlap: int = 200, doc_prefix: str = "",
                  classifier_llm=None, progress=None) -> tuple[list[CatalogDoc], EntityIndex, IngestStats]:
    say = progress or (lambda msg: None)
    files = iter_corpus(corpus)
    say(f"loading {len(files)} files")
    docs = [build_doc(load_file(corpus, p), profile, classifier_llm) for p in files]

    say("discovering entities")
    idx = discover(docs, profile)
    links = link_documents(docs, idx)
    derive_status(docs, profile)

    say("chunking")
    chunk_rows: list[tuple[str, int, str | None, str, str]] = []
    for d in docs:
        parts = chunk_table_text(d.text, chunk_chars) if d.is_table else chunk_text(d.text, chunk_chars, chunk_overlap)
        for seq, (heading, text) in enumerate(parts):
            chunk_rows.append((d.id, seq, heading, text, embed_text(d, heading, text)))

    say(f"embedding {len(chunk_rows)} chunks")
    vectors = embedder.embed([doc_prefix + r[4] for r in chunk_rows])

    say("writing catalog")
    with con:
        con.execute("DELETE FROM chunks")
        con.execute("DELETE FROM doc_entities")
        con.execute("DELETE FROM documents")
        for d in docs:
            con.execute(
                "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (d.id, d.path, d.format, d.doc_type, d.doc_type_by, int(d.is_table), d.title, d.author,
                 _iso(d.doc_date), d.version, _iso(d.valid_until), d.main_entity, d.series, d.status,
                 d.status_reason, d.superseded_by, int(d.archived_location), d.content_hash, d.text),
            )
        for (doc_id, seq, heading, text, _), vec in zip(chunk_rows, vectors):
            con.execute("INSERT INTO chunks(doc_id, seq, heading, text, embedding) VALUES (?,?,?,?,?)",
                        (doc_id, seq, heading, text, np.asarray(vec, dtype=np.float32).tobytes()))
        con.executemany("INSERT OR REPLACE INTO doc_entities VALUES (?,?,?,?)", links)
        idx.save(con)
        sync_projects(con, profile)
        recompute_rule_members(con, profile, docs, links)

    stats = IngestStats(
        documents=len(docs), chunks=len(chunk_rows), entities=len(idx.entities),
        by_status=_count(d.status for d in docs), by_type=_count(d.doc_type for d in docs),
    )
    return docs, idx, stats


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _count(items) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in items:
        out[i] = out.get(i, 0) + 1
    return dict(sorted(out.items()))
