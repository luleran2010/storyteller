"""Deterministic fact extraction (phase 3) from rules in document_types.yaml.

Every fact keeps the verbatim row or match it was read from (``quote``), its location and the
document it came from. LLM extraction of prose arrives in phase 4 behind the same Fact model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from storyteller.entities.index import EntityIndex, slug
from storyteller.ingest.catalog import CatalogDoc
from storyteller.ingest.loaders import Table
from storyteller.profile import Profile

# a minus sign only counts when it is not a hyphen inside a code such as W-14
_NUMBER = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
_SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
ENTITY_PREFIXES = {"product", "supplier", "facility", "vessel", "customer", "assumption"}


@dataclass
class Fact:
    key: str
    value: str                      # Decimal as text, or text for text facts
    unit: str | None
    is_text: bool
    doc_id: str
    locator: str | None
    quote: str
    extracted_by: str
    qualifiers: dict[str, Any] = field(default_factory=dict)
    entity_id: str | None = None
    confidence: float = 1.0
    project_id: str | None = None

    @property
    def decimal(self) -> Decimal:
        return Decimal(self.value)


def entity_of(key: str) -> str | None:
    parts = key.split(".")
    return parts[1].split("@")[0] if len(parts) > 2 and parts[0] in ENTITY_PREFIXES else None


def parse_number(cell: str) -> tuple[str, str] | None:
    """First number in a cell (thousands separators removed) and the text after it (a unit, if any)."""
    m = _NUMBER.search(cell)
    if not m:
        return None
    try:
        value = str(Decimal(m.group(0).replace(",", "")))
    except InvalidOperation:
        return None
    rest = cell[m.end():].strip()
    unit = re.split(r"[(\[,;]", rest)[0].strip()
    return value, unit


def _clean(cell: str) -> str:
    return cell.replace("**", "").replace("__", "").strip()


# -- Markdown tables ----------------------------------------------------------------------------


@dataclass
class MdTable:
    header: list[str]
    rows: list[tuple[int, list[str], str]]    # (line number, cells, raw line)
    heading: str | None


def md_tables(text: str) -> list[MdTable]:
    tables: list[MdTable] = []
    heading: str | None = None
    block: list[tuple[int, str]] = []
    lines = text.splitlines()

    def flush() -> None:
        rows = [(n, ln) for n, ln in block if not _SEPARATOR.match(ln.strip())]
        if len(rows) >= 2:
            cells = [[_clean(c) for c in ln.strip().strip("|").split("|")] for _, ln in rows]
            tables.append(MdTable(cells[0], [(n, c, ln.strip()) for (n, ln), c in zip(rows[1:], cells[1:])], heading))
        block.clear()

    for i, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("|"):
            block.append((i, line))
            continue
        if block:
            flush()
        m = _HEADING.match(s)
        if m:
            heading = m.group(1).strip()
    if block:
        flush()
    return tables


# -- rules ----------------------------------------------------------------------------------------


class _Ctx:
    def __init__(self, doc: CatalogDoc, profile: Profile, idx: EntityIndex, rule: dict):
        self.doc, self.profile, self.idx, self.rule = doc, profile, idx, rule
        q = dict(rule.get("qualifiers") or {})
        if "method" in q:
            q["method"] = q["method"].format(version=doc.version or "?")
        q.setdefault("period", str(doc.doc_date.year) if doc.doc_date else str(profile.reporting_year))
        self.qualifiers = q

    def row_key(self, cell: str) -> str | None:
        spec = self.rule.get("row") or {}
        if spec.get("entity_type"):
            ids = [e for e in self.idx.find_mentions(cell) if self.idx.entities[e].type == spec["entity_type"]]
            return ids[0] if len(ids) == 1 else None
        if spec.get("key") == "number":
            p = parse_number(cell)
            return p[0] if p else None
        if spec.get("key") == "lower":
            return slug(cell) or None
        for pattern, template in (spec.get("map") or {}).items():
            m = re.search(pattern, cell, re.IGNORECASE)
            if m:
                return template.format(**m.groupdict())
        return None

    def names_other_entity(self, text: str) -> bool:
        """For rules about the document's own entity: does this row name another entity of its type?"""
        own = self.doc.main_entity
        if not own or own not in self.idx.entities or not any(
                "{doc_entity}" in c.get("attribute", "") for c in self.rule.get("columns", [])):
            return False
        own_type = self.idx.entities[own].type
        return any(e != own and self.idx.entities[e].type == own_type for e in self.idx.find_mentions(text))

    def attribute(self, template: str, row: str | None = None, cell: str = "") -> str | None:
        values = {"row": row, "doc_entity": self.doc.main_entity, "cell_entity": None}
        if "{cell_entity}" in template:
            ids = list(self.idx.find_mentions(cell))
            values["cell_entity"] = ids[0] if len(ids) == 1 else None
        needed = re.findall(r"{(\w+)}", template)
        if any(values.get(n) is None for n in needed):
            return None
        return template.format(**values)

    def make(self, key: str, cell: str, col: dict, locator: str | None, quote: str, by: str,
             period: str | None = None) -> Fact | None:
        q = dict(self.qualifiers)
        if period:
            q["period"] = period
        if col.get("text"):
            if not cell or cell.upper() == "N/A":
                return None
            return Fact(key, cell, None, True, self.doc.id, locator, quote, by, q, entity_of(key))
        parsed = parse_number(cell)
        if not parsed:
            return None
        value, cell_unit = parsed
        unit = cell_unit if col.get("unit") == "cell" else col.get("unit")
        return Fact(key, value, unit, False, self.doc.id, locator, quote, by, q, entity_of(key))


def extract_facts(doc: CatalogDoc, profile: Profile, idx: EntityIndex) -> list[Fact]:
    dt = profile.doc_type(doc.doc_type)
    out: list[Fact] = []
    for rule in dt.extract:
        if rule.get("when_title") and not re.search(rule["when_title"], doc.title or "", re.IGNORECASE):
            continue
        ctx = _Ctx(doc, profile, idx, rule)
        kind = rule["kind"]
        if kind == "md_table":
            out += _md_table(ctx)
        elif kind == "rows":
            out += _rows(ctx)
        elif kind == "kv":
            out += _kv(ctx)
        elif kind == "pattern":
            out += _pattern(ctx)
    seen: set[tuple[str, str]] = set()
    unique = []
    for f in out:
        if (f.key, f.value) not in seen:
            seen.add((f.key, f.value))
            unique.append(f)
    return unique


def _match_col(header: list[str], pattern: str) -> int | None:
    for i, h in enumerate(header):
        if re.search(pattern, h, re.IGNORECASE):
            return i
    return None


def _md_table(ctx: _Ctx) -> list[Fact]:
    out = []
    for t in md_tables(ctx.doc.text):
        if not all(_match_col(t.header, p) is not None for p in ctx.rule.get("header_has", [])):
            continue
        spec = ctx.rule.get("row") or {}
        key_col = _match_col(t.header, spec["header"]) if spec.get("header") else spec.get("column", 0)
        if key_col is None:
            continue
        cols = [(c, c["index"] if "index" in c else _match_col(t.header, c["header"])) for c in ctx.rule["columns"]]
        for line_no, cells, raw in t.rows:
            if key_col >= len(cells) or ctx.names_other_entity(raw):
                continue
            row = ctx.row_key(cells[key_col])
            if row is None:
                continue
            for col, idx in cols:
                if idx is None or idx >= len(cells) or idx == key_col:
                    continue
                key = ctx.attribute(col["attribute"], row, cells[idx])
                if key:
                    loc = f"{t.heading}, line {line_no}" if t.heading else f"line {line_no}"
                    f = ctx.make(key, cells[idx], col, loc, raw, "rule:md_table")
                    if f:
                        out.append(f)
    return out


def _rows(ctx: _Ctx) -> list[Fact]:
    out = []
    tables: list[Table] = ctx.doc.loaded.tables if ctx.doc.loaded else []
    for t in tables[:1]:
        header = t.header
        key_col = _match_col(header, "^" + re.escape(ctx.rule["row"]["column"]) + "$")
        if key_col is None:
            continue
        cols = [(c, _match_col(header, c["header"])) for c in ctx.rule["columns"]]
        for n, cells in enumerate(t.rows[1:], 2):
            row = ctx.row_key(cells[key_col]) if key_col < len(cells) else None
            if row is None:
                continue
            for col, idx in cols:
                if idx is None or idx >= len(cells):
                    continue
                key = ctx.attribute(col["attribute"], row)
                if key:
                    f = ctx.make(key, cells[idx], col, f"{t.name}, row {n}", ",".join(cells), "rule:rows")
                    if f:
                        out.append(f)
    return out


def _kv(ctx: _Ctx) -> list[Fact]:
    out = []
    tables: list[Table] = ctx.doc.loaded.tables if ctx.doc.loaded else []
    if not tables:
        return out
    kv = tables[0].key_values()
    period = None
    if ctx.rule.get("period_from"):
        label = next((k for k in kv if re.search(ctx.rule["period_from"], k, re.IGNORECASE)), None)
        period = kv.get(label) if label else None
    for col in ctx.rule["rows"]:
        label = next((k for k in kv if re.search(col["label"], k, re.IGNORECASE)), None)
        if label is None:
            continue
        key = ctx.attribute(col["attribute"])
        if key:
            quote = f"{label}: {kv[label]}"
            if col.get("unit_from"):
                ulabel = next((k for k in kv if re.search(col["unit_from"], k, re.IGNORECASE)), None)
                if ulabel:
                    col = {**col, "unit": kv[ulabel]}
                    quote += f"; {ulabel}: {kv[ulabel]}"
            f = ctx.make(key, kv[label], col, f"{tables[0].name}, {label}", quote, "rule:kv", period)
            if f:
                out.append(f)
    return out


def _pattern(ctx: _Ctx) -> list[Fact]:
    out = []
    text = ctx.doc.text
    for m in re.finditer(ctx.rule["pattern"], text, re.IGNORECASE):
        key = ctx.attribute(ctx.rule["attribute"])
        if not key:
            continue
        heading = None
        for hm in _HEADING.finditer(text[: m.start()]):
            heading = hm.group(1).strip()
        line_no = text.count("\n", 0, m.start()) + 1
        loc = f"{heading}, line {line_no}" if heading else f"line {line_no}"
        f = ctx.make(key, m.group("value"), ctx.rule, loc, m.group(0), "rule:pattern")
        if f:
            out.append(f)
    return out
