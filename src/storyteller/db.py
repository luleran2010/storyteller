"""SQLite helpers and the catalog schema (documents, chunks, entities, projects)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id            TEXT PRIMARY KEY,      -- corpus-relative path, '/'-separated
  path          TEXT NOT NULL,
  format        TEXT NOT NULL,
  doc_type      TEXT NOT NULL,
  doc_type_by   TEXT NOT NULL,         -- rule | keyword | llm | default
  is_table      INTEGER NOT NULL,
  title         TEXT,
  author        TEXT,
  doc_date      TEXT,
  version       TEXT,
  valid_until   TEXT,
  main_entity   TEXT,
  series        TEXT,                  -- title without version, for series supersession
  status        TEXT NOT NULL,         -- current | superseded | expired
  status_reason TEXT NOT NULL,
  superseded_by TEXT,
  archived_location INTEGER NOT NULL DEFAULT 0,
  content_hash  TEXT NOT NULL,
  text          TEXT NOT NULL          -- full text (tables: text rendering)
);
CREATE TABLE IF NOT EXISTS chunks (
  id        INTEGER PRIMARY KEY,
  doc_id    TEXT NOT NULL REFERENCES documents(id),
  seq       INTEGER NOT NULL,
  heading   TEXT,
  text      TEXT NOT NULL,
  embedding BLOB
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS entities (
  id     TEXT PRIMARY KEY,
  type   TEXT NOT NULL,
  name   TEXT NOT NULL,
  attrs_json TEXT NOT NULL DEFAULT '{}',
  discovered_from TEXT                 -- document id or 'seed'
);
CREATE TABLE IF NOT EXISTS aliases (
  alias     TEXT NOT NULL,             -- lower-cased match key
  display   TEXT NOT NULL,
  entity_id TEXT NOT NULL REFERENCES entities(id),
  PRIMARY KEY (alias, entity_id)
);
CREATE TABLE IF NOT EXISTS doc_entities (
  doc_id    TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  role      TEXT NOT NULL,             -- main | mention
  mentions  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (doc_id, entity_id)
);
CREATE TABLE IF NOT EXISTS entity_relations (
  entity_id TEXT NOT NULL, relation TEXT NOT NULL, target_id TEXT NOT NULL,
  PRIMARY KEY (entity_id, relation, target_id)
);
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT, status TEXT NOT NULL DEFAULT 'active',
  period_from TEXT, period_to TEXT, definition_json TEXT NOT NULL,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS project_members (
  project_id  TEXT NOT NULL,
  object_kind TEXT NOT NULL,           -- document | entity | trace | narrative | conversation (facts, issues and
                                       -- claims come from the project's documents: projects.scope)
  object_id   TEXT NOT NULL,
  origin      TEXT NOT NULL,           -- rule | derived | manual | suggested | excluded
  reason      TEXT,
  added_by    TEXT, added_at TEXT,
  PRIMARY KEY (project_id, object_kind, object_id)
);
"""


def ensure_columns(con: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    """Add columns that an older database lacks (CREATE TABLE IF NOT EXISTS does not alter tables)."""
    have = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
    for name, decl in columns.items():
        if have and name not in have:
            con.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {decl}')


def drop_columns(con: sqlite3.Connection, table: str, columns: list[str]) -> None:
    """Drop columns an older database still has."""
    have = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
    for name in columns:
        if name in have:
            con.execute(f'ALTER TABLE "{table}" DROP COLUMN "{name}"')


def connect(path: Path, schema: str | None = None) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    if schema:
        con.executescript(schema)
    return con
