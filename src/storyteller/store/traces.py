"""Trace storage (plan 5.5, 4c): one JSON file per calculation plus an index in the store.

Traces are never edited in place: a recomputation writes a new file and row. Results whose input
facts changed are marked ``stale``. Reported figures read only ``scenario='reported' AND
project_id IS NULL`` (rule 6).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from storyteller.tracecalc import Trace

TRACES_SCHEMA = """
CREATE TABLE IF NOT EXISTS calc_results (
  trace_id        TEXT PRIMARY KEY,
  module          TEXT NOT NULL,
  module_version  TEXT NOT NULL,      -- code version + reference document version, e.g. "1.0/v3"
  inputs_hash     TEXT NOT NULL,
  headline_id     TEXT NOT NULL,
  headline_value  TEXT NOT NULL,      -- Decimal as text, never float
  unit            TEXT NOT NULL,
  period          TEXT,
  scope           TEXT,
  scenario        TEXT NOT NULL DEFAULT 'reported',  -- reported | what_if
  project_id      TEXT,               -- NULL = company level (rule 6)
  run             TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'current',   -- current | stale
  params_json     TEXT NOT NULL DEFAULT '{}',
  headline_json   TEXT NOT NULL DEFAULT '{}',
  superseded_by   TEXT                -- a stale trace a recompute replaced: the new trace (the old one stays stored)
);
CREATE TABLE IF NOT EXISTS calc_inputs (
  trace_id TEXT, fact_key TEXT, fact_project_id TEXT, evidence_source TEXT, value_hash TEXT,
  value TEXT, unit TEXT, sources_json TEXT,   -- what the input was when the trace ran (shown when it goes stale)
  PRIMARY KEY (trace_id, fact_key)
);
"""
# columns added after the first release (traces stored before them have only the hash: "previous value not recorded")
CALC_INPUTS_COLUMNS = {"value": "TEXT", "unit": "TEXT", "sources_json": "TEXT"}
CALC_RESULTS_COLUMNS = {"superseded_by": "TEXT"}


def value_hash(value, unit, sources) -> str:
    return hashlib.sha256(json.dumps([str(value), unit or "", sorted(sources)]).encode()).hexdigest()[:16]


def trace_file(traces_dir: Path, trace_id: str) -> Path:
    return traces_dir / f"{trace_id.replace(':', '_')}.json"   # ':' is not allowed in Windows file names


class TraceStore:
    def __init__(self, con: sqlite3.Connection, traces_dir: Path):
        self.con, self.dir = con, traces_dir

    def get_row(self, trace_id: str) -> sqlite3.Row | None:
        return self.con.execute("SELECT * FROM calc_results WHERE trace_id=?", (trace_id,)).fetchone()

    def load(self, trace_id: str) -> Trace:
        return Trace.from_json(trace_file(self.dir, trace_id).read_text(encoding="utf-8"))

    def save(self, trace: Trace, *, module: str, module_version: str, inputs_hash: str, headline: dict,
             params: dict, scenario: str, project: str | None, run: str,
             inputs: list[tuple]) -> None:
        """``inputs``: (fact_key, fact project, first evidence source, value hash[, value, unit, sources])."""
        assert trace.id
        self.dir.mkdir(parents=True, exist_ok=True)
        trace_file(self.dir, trace.id).write_text(trace.to_json(), encoding="utf-8")
        _main_id, main = next(iter(headline.items()))
        q = trace.qualifiers
        with self.con:
            self.con.execute(
                "INSERT OR REPLACE INTO calc_results(trace_id, module, module_version, inputs_hash, headline_id, "
                "headline_value, unit, period, scope, scenario, project_id, run, created_at, status, params_json, "
                "headline_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (trace.id, module, module_version, inputs_hash, main.id, str(main.value), main.unit, q.period,
                 q.scope, scenario, project, run, datetime.now(UTC).isoformat(timespec="seconds"), "current",
                 json.dumps(params, default=str),
                 json.dumps({k: {"id": s.id, "value": str(s.value), "unit": s.unit} for k, s in headline.items()})),
            )
            self.con.execute("DELETE FROM calc_inputs WHERE trace_id=?", (trace.id,))
            self.con.executemany(
                "INSERT OR REPLACE INTO calc_inputs(trace_id, fact_key, fact_project_id, evidence_source, value_hash, "
                "value, unit, sources_json) VALUES (?,?,?,?,?,?,?,?)",
                [(trace.id, *i[:4], *(i[4:6] if len(i) > 4 else (None, None)),
                  json.dumps(i[6]) if len(i) > 6 and i[6] is not None else None) for i in inputs])

    def list(self, *, module: str | None = None, status: str | None = None, scenario: str | None = None,
             project: str | None | bool = False, superseded: bool = True) -> list[sqlite3.Row]:
        """``project=False``: any; ``None``: company level only; a string: that project. ``superseded=False`` leaves
        out stale traces a recompute has replaced (what still needs recomputing)."""
        q, args = "SELECT * FROM calc_results WHERE 1=1", []
        if not superseded:
            q += " AND superseded_by IS NULL"
        for col, v in (("module", module), ("status", status), ("scenario", scenario)):
            if v:
                q, args = q + f" AND {col}=?", [*args, v]
        if project is None:
            q += " AND project_id IS NULL"
        elif project:
            q, args = q + " AND project_id=?", [*args, project]
        return list(self.con.execute(q + " ORDER BY created_at DESC", args))

    def reported(self, module: str | None = None) -> list[sqlite3.Row]:
        """Company-level reported figures only (rule 6)."""
        return self.list(module=module, status="current", scenario="reported", project=None)

    def inputs_of(self, trace_id: str) -> list[sqlite3.Row]:
        return list(self.con.execute("SELECT * FROM calc_inputs WHERE trace_id=?", (trace_id,)))

    def supersede(self, old: str, new: str) -> None:
        """A recompute replaced the stale trace ``old`` with ``new``; ``old`` stays stored (and stale) for comparison
        and for texts that cite it."""
        with self.con:
            self.con.execute("UPDATE calc_results SET superseded_by=? WHERE trace_id=? AND trace_id != ?",
                             (new, old, new))
            self.con.execute("UPDATE calc_results SET superseded_by=NULL WHERE trace_id=?", (new,))

    def mark_stale(self, current_hash) -> list[str]:
        """``current_hash(fact_key, project) -> value hash | None``; results with a changed input become stale."""
        stale = []
        for r in self.list(status="current"):
            for i in self.inputs_of(r["trace_id"]):
                if current_hash(i["fact_key"], r["project_id"]) != i["value_hash"]:
                    stale.append(r["trace_id"])
                    break
        with self.con:
            self.con.executemany("UPDATE calc_results SET status='stale' WHERE trace_id=?", [(t,) for t in stale])
        return stale
