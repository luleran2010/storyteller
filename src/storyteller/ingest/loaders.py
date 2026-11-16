"""Read corpus files into text and tables. Every open goes through the rule 1 path guard."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from storyteller.guard import assert_allowed

TEXT_FORMATS = {".md", ".txt", ".eml"}
TABLE_FORMATS = {".csv", ".xlsx"}
SUPPORTED = TEXT_FORMATS | TABLE_FORMATS


@dataclass
class Table:
    name: str
    rows: list[list[str]]

    @property
    def header(self) -> list[str]:
        return self.rows[0] if self.rows else []

    def records(self) -> list[dict[str, str]]:
        h = self.header
        return [dict(zip(h, r)) for r in self.rows[1:]]

    def key_values(self) -> dict[str, str]:
        """Two-column question/answer sheets: first column -> second column."""
        return {r[0]: (r[1] if len(r) > 1 else "") for r in self.rows if r and r[0]}


@dataclass
class LoadedFile:
    rel_path: str
    format: str
    text: str
    tables: list[Table] = field(default_factory=list)
    email_headers: dict[str, str] = field(default_factory=dict)
    content_hash: str = ""


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def read_xlsx(path: Path) -> list[Table]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    tables = []
    for ws in wb.worksheets:
        rows = [[_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(r)]
        width = max((max((i for i, c in enumerate(r) if c), default=-1) for r in rows), default=-1) + 1
        tables.append(Table(ws.title, [r[:width] for r in rows]))
    wb.close()
    return tables


def read_csv(path: Path) -> list[Table]:
    text = path.read_text(encoding="utf-8-sig")
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    return [Table(path.stem, rows)]


def render_table(t: Table) -> str:
    """Plain text rendering of a table for retrieval only (the structured store holds the real data)."""
    lines = [f"Sheet: {t.name}"]
    lines += [" | ".join(r) for r in t.rows]
    return "\n".join(lines)


_EMAIL_HEADER = re.compile(r"^(From|To|Cc|Date|Subject):\s*(.*)$")


def parse_email(raw: str) -> tuple[dict[str, str], str]:
    headers: dict[str, str] = {}
    body: list[str] = []
    in_headers = True
    for line in raw.splitlines():
        if line.startswith("X-"):  # transport metadata, not content
            continue
        m = _EMAIL_HEADER.match(line) if in_headers else None
        if m and m.group(1) not in headers:
            headers[m.group(1)] = m.group(2).strip()
            continue
        if headers and in_headers and not line.strip() and "Subject" in headers:
            in_headers = False
            continue
        body.append(line)
    return headers, "\n".join(body).strip()


def load_file(corpus: Path, path: Path) -> LoadedFile:
    assert_allowed(path)
    rel = path.relative_to(corpus).as_posix()
    suffix = path.suffix.lower()
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if suffix in TABLE_FORMATS:
        tables = read_xlsx(path) if suffix == ".xlsx" else read_csv(path)
        return LoadedFile(rel, suffix[1:], "\n\n".join(render_table(t) for t in tables), tables, content_hash=digest)
    raw = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if suffix == ".eml":
        headers, body = parse_email(raw)
        head = "\n".join(f"{k}: {v}" for k, v in headers.items())
        return LoadedFile(rel, "eml", f"{head}\n\n{body}", email_headers=headers, content_hash=digest)
    return LoadedFile(rel, suffix[1:], raw.strip(), content_hash=digest)


def iter_corpus(corpus: Path) -> list[Path]:
    """Every supported file under the corpus folder (and only there), sorted for determinism."""
    assert_allowed(corpus)
    return sorted(p for p in corpus.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
