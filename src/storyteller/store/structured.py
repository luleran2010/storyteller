"""Structured store (plan 5.5, 4a): every CSV/XLSX table in SQLite, a table registry, completeness checks.

Tables of the same document type are unioned into one SQL table with ``source_file`` and
``entity_id`` columns. Two-column label/value sheets are stored long (item, value). Columns are
normalised (``SFOC_g/kWh`` -> ``sfoc_g_kwh``) and their units parsed into the registry. Values keep
NUMERIC affinity for SQL; calculation inputs never come from here as floats, they come from facts.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from storyteller.facts.extract import Fact
from storyteller.ingest.catalog import CatalogDoc
from storyteller.ingest.loaders import Table
from storyteller.profile import Profile

STORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS store_tables (
  name TEXT PRIMARY KEY, doc_type TEXT NOT NULL, layout TEXT NOT NULL,      -- wide | long
  columns_json TEXT NOT NULL, units_json TEXT NOT NULL, labels_json TEXT NOT NULL,
  source_files_json TEXT NOT NULL, row_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS completeness (
  table_name TEXT NOT NULL, series TEXT NOT NULL, entity_id TEXT NOT NULL, source_file TEXT NOT NULL,
  period TEXT NOT NULL, frequency TEXT NOT NULL, expected INTEGER NOT NULL, present INTEGER NOT NULL,
  present_json TEXT NOT NULL, missing_json TEXT NOT NULL,
  PRIMARY KEY (table_name, entity_id, source_file)
);
"""
SYSTEM_COLUMNS = ("source_file", "entity_id")


def norm_col(name: str) -> str:
    s = re.sub(r"%", " pct ", name.lower())
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "col"


def parse_unit(header: str) -> str | None:
    m = re.search(r"\(([^)]+)\)\s*$", header)
    if m:
        return m.group(1).strip()
    m = re.search(r"_([^_]+)$", header)
    if m and (not m.group(1).isalpha() or len(m.group(1)) <= 3):
        return m.group(1)
    m = re.search(r"\b(EUR|USD|MWh|kWh|t)\s*$", header)
    return m.group(1) if m else None


def _is_long(t: Table) -> bool:
    return len(t.header) == 2 and t.header[0].lower() in {"question", "item", "attribute", "parameter", "field"}


@dataclass
class _Group:
    name: str
    doc_type: str
    layout: str
    columns: list[str]
    units: dict[str, str | None]
    labels: dict[str, str]
    rows: list[tuple]
    files: list[str]


def build_store(con: sqlite3.Connection, docs: list[CatalogDoc], profile: Profile) -> list[Fact]:
    """(Re)build the store; returns completeness facts (``<type>.<entity>.<series>_months``)."""
    groups: dict[str, _Group] = {}
    for d in docs:
        if not d.is_table or not d.loaded:
            continue
        multi = len(d.loaded.tables) > 1
        for i, t in enumerate(d.loaded.tables):
            if len(t.rows) < 2:
                continue
            name = d.doc_type if not multi or i == 0 else f"{d.doc_type}__{norm_col(t.name)}"
            long = _is_long(t)
            g = groups.get(name)
            if g is None:
                g = groups[name] = _Group(name, d.doc_type, "long" if long else "wide", [], {}, {}, [], [])
            g.files.append(d.id)
            if long:
                for label, value in t.key_values().items():
                    if label == t.header[0]:
                        continue
                    g.rows.append({"item": label, "value": value, "unit": parse_unit(label),
                                   "source_file": d.id, "entity_id": d.main_entity})
            else:
                cols = [norm_col(h) for h in t.header]
                for h, c in zip(t.header, cols):
                    if c not in g.columns:
                        g.columns.append(c)
                        g.units[c] = parse_unit(h)
                        g.labels[c] = h
                for r in t.rows[1:]:
                    row = dict(zip(cols, r))
                    row.update(source_file=d.id, entity_id=d.main_entity)
                    g.rows.append(row)

    with con:
        for r in list(con.execute("SELECT name FROM store_tables")):
            con.execute(f'DROP TABLE IF EXISTS "{r[0]}"')
        con.execute("DELETE FROM store_tables")
        con.execute("DELETE FROM completeness")
        for g in groups.values():
            cols = ["item", "value", "unit"] if g.layout == "long" else g.columns
            all_cols = [*cols, *SYSTEM_COLUMNS]
            col_defs = ", ".join(f'"{c}" NUMERIC' for c in all_cols)
            con.execute(f'CREATE TABLE "{g.name}" ({col_defs})')
            con.executemany(f'INSERT INTO "{g.name}" VALUES ({",".join("?" * len(all_cols))})',
                            [tuple(_val(row.get(c)) for c in all_cols) for row in g.rows])
            con.execute("INSERT INTO store_tables VALUES (?,?,?,?,?,?,?,?)",
                        (g.name, g.doc_type, g.layout, json.dumps(all_cols), json.dumps(g.units),
                         json.dumps(g.labels), json.dumps(sorted(set(g.files))), len(g.rows)))
        facts = _completeness(con, docs, profile, groups)
    return facts


def _val(v):
    if v is None or v == "":
        return None
    return v


def _completeness(con: sqlite3.Connection, docs: list[CatalogDoc], profile: Profile,
                  groups: dict[str, _Group]) -> list[Fact]:
    facts: list[Fact] = []
    year = profile.reporting_year
    for d in docs:
        series = profile.doc_type(d.doc_type).series
        if not series or not d.main_entity or not d.loaded or d.doc_type not in groups:
            continue
        col = norm_col(series["period_column"])
        rows = [r for r in groups[d.doc_type].rows if r["source_file"] == d.id]
        present = sorted({str(r.get(col))[:7] for r in rows if str(r.get(col) or "").startswith(str(year))})
        expected = [f"{year}-{m:02d}" for m in range(1, 13)]
        missing = [m for m in expected if m not in present]
        name = series.get("name", d.doc_type)
        con.execute("INSERT OR REPLACE INTO completeness VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (d.doc_type, name, d.main_entity, d.id, str(year), series.get("frequency", "monthly"),
                     len(expected), len(present), json.dumps(present), json.dumps(missing)))
        quote = (f"{len(present)} of {len(expected)} months present in {year}"
                 + (f"; missing {', '.join(missing)}" if missing else ""))
        key = series.get("fact", "{doc_type}.{entity}.{name}_months").format(
            doc_type=d.doc_type, entity=d.main_entity, name=name)
        facts.append(Fact(key, str(len(present)), "months", False, d.id, f"column {series['period_column']}", quote,
                          "store:completeness", {"period": str(year), "basis": "calculated"}, d.main_entity))
    for d in docs:   # aggregates run for every table type that declares them, with or without a series
        aggs = profile.doc_type(d.doc_type).aggregates
        if not aggs or not d.main_entity or d.doc_type not in groups:
            continue
        rows = [r for r in groups[d.doc_type].rows if r["source_file"] == d.id]
        for agg in aggs:
            facts += _aggregate(agg, rows, d, str(year))
    return facts


def _dec(v) -> Decimal | None:
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


def _aggregate(agg: dict, rows: list[dict], d: CatalogDoc, period: str) -> list[Fact]:
    """Facts computed by code from a table: weighted_mean, sum, group_sum or group_count (one per group value)."""
    kind, col = agg.get("kind"), norm_col(agg["column"])
    q = {"period": period, "basis": "calculated"}
    key = agg["fact"]

    def fact(k: str, value: Decimal, note: str) -> Fact:
        return Fact(k, f"{value.normalize():f}" if value == value.to_integral() else str(value), agg.get("unit"),
                    False, d.id, f"column {agg['column']}", note, "store:aggregate", q, d.main_entity)

    if kind == "weighted_mean":
        wcol = norm_col(agg.get("weight", ""))
        pairs = [(v, w) for r in rows if (v := _dec(r.get(col))) is not None
                 and (w := _dec(r.get(wcol)) if wcol else Decimal(1)) is not None]
        total_w = sum((w for _, w in pairs), Decimal(0))
        if not pairs or total_w == 0:
            return []
        places = int(agg.get("decimals", 2))
        value = (sum((v * w for v, w in pairs), Decimal(0)) / total_w).quantize(Decimal(1).scaleb(-places))
        return [fact(key.format(entity=d.main_entity), value,
                     f"{agg.get('label', kind)} of {agg['column']} over {len(pairs)} rows")]
    if kind == "sum":
        vals = [v for r in rows if (v := _dec(r.get(col))) is not None]
        if not vals:
            return []
        return [fact(key.format(entity=d.main_entity), sum(vals, Decimal(0)),
                     f"sum of {agg['column']} over {len(vals)} rows")]
    if kind == "group_sum":
        gcol = norm_col(agg["group_by"])
        groups: dict[str, list[Decimal]] = {}
        for r in rows:
            v = _dec(r.get(col))
            if v is not None and r.get(gcol):
                groups.setdefault(str(r[gcol]), []).append(v)
        return [fact(key.format(entity=d.main_entity, group=g), sum(vs, Decimal(0)),
                     f"sum of {agg['column']} over {len(vs)} rows with {agg['group_by']} = {g}")
                for g, vs in sorted(groups.items())]
    if kind == "group_count":
        gcol = norm_col(agg["group_by"])
        counts: dict[str, int] = {}
        for r in rows:
            if r.get(gcol):
                counts[str(r[gcol])] = counts.get(str(r[gcol]), 0) + 1
        return [fact(key.format(entity=d.main_entity, group=g), Decimal(n), f"{n} rows with {agg['group_by']} = {g}")
                for g, n in sorted(counts.items())]
    return []


def completeness_report(con: sqlite3.Connection, entity_id: str, series: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM completeness WHERE entity_id = ?", [entity_id]
    if series:
        q, args = q + " AND series = ?", [*args, series]
    return [{**dict(r), "present": json.loads(r["present_json"]), "missing": json.loads(r["missing_json"]),
             "present_count": r["present"]} for r in con.execute(q, args)]
