"""Document catalog (plan 5.2): type, header fields, derived status, chunks.

Status is derived, never read from a single field: ``expired`` if ``valid_until`` is before the
reporting date; ``superseded`` if a document of the same type and the same main entity (or the
same series, for methodology notes) has a higher version or a later date; otherwise ``current``.
A path in an archive folder is only a hint and is reported in the reason.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import create_model

from storyteller.ingest.loaders import LoadedFile
from storyteller.profile import DocType, Profile

log = logging.getLogger(__name__)
HEADER_LINES = 15
_TITLE_MD = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_AUTHOR = re.compile(r"^Author:\s*(.+?)\s*$", re.MULTILINE)
_DATE = re.compile(r"^Date:\s*(\d{4}-\d{2}-\d{2})", re.MULTILINE)
_VALID_UNTIL = re.compile(r"valid until\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
_VERSION_PATTERNS = (re.compile(r"\(v(\d+)\)", re.IGNORECASE), re.compile(r"\bv(\d+)\b", re.IGNORECASE),
                     re.compile(r"\b(\d{4}) edition\b", re.IGNORECASE))
_VERSION_STRIP = re.compile(r"\s*(\(v\d+\)|\bv\d+\b|\b\d{4} edition\b)", re.IGNORECASE)


@dataclass
class CatalogDoc:
    id: str
    path: str
    format: str
    doc_type: str
    doc_type_by: str
    is_table: bool
    title: str | None
    author: str | None
    doc_date: date | None
    version: str | None
    valid_until: date | None
    main_entity_raw: str | None = None   # from the filename rule, before alias resolution
    main_entity_kind: str = "id"         # id | name
    main_entity: str | None = None
    series: str | None = None
    status: str = "current"
    status_reason: str = ""
    superseded_by: str | None = None
    archived_location: bool = False
    content_hash: str = ""
    text: str = ""
    loaded: LoadedFile | None = field(default=None, repr=False)


def classify(rel_path: str, text: str, profile: Profile, llm=None) -> tuple[DocType, str]:
    for t in profile.doc_types:
        if t.matches(rel_path):
            return t, "rule"
    head = "\n".join(text.splitlines()[:HEADER_LINES]).lower()
    for t in profile.doc_types:
        if t.keywords and any(k.lower() in head for k in t.keywords):
            return t, "keyword"
    if llm is not None:
        from storyteller.llm import chat_json

        ids = [t.id for t in profile.doc_types]
        schema = create_model("DocTypeChoice", doc_type=(Literal[tuple(ids)], ...))  # enum output
        prompt = (f"Classify this document into one of: {', '.join(ids)}.\nPath: {rel_path}\n\n{head[:1500]}\n\n"
                  'Answer as JSON {"doc_type": "<id>"}.')
        try:
            choice = chat_json(llm, [{"role": "user", "content": prompt}], schema)
            if choice.doc_type in ids:
                return profile.doc_type(choice.doc_type), "llm"
        except Exception as e:  # noqa: BLE001 - a failed fallback must never break ingest
            log.warning("LLM classification failed for %s: %s", rel_path, e)
    return profile.doc_type("other"), "default"


def parse_header(f: LoadedFile, dt: DocType) -> dict:
    text = f.text
    head = "\n".join(text.splitlines()[:HEADER_LINES])
    out: dict = {"title": None, "author": None, "doc_date": None, "version": None, "valid_until": None}
    m = _TITLE_MD.search(head)
    if f.email_headers.get("Subject"):
        out["title"] = f.email_headers["Subject"]
    elif m:
        out["title"] = m.group(1).strip()
    elif not dt.table:
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        out["title"] = first[:200] or None
    if "author" in dt.header:
        m = _AUTHOR.search(head)
        out["author"] = m.group(1) if m else f.email_headers.get("From")
    if "date" in dt.header:
        m = _DATE.search(head)
        raw = m.group(1) if m else (f.email_headers.get("Date") or "")[:10]
        out["doc_date"] = _to_date(raw)
    if "version" in dt.header and out["title"]:
        for pat in _VERSION_PATTERNS:  # version from the title only (bodies mention other versions)
            m = pat.search(out["title"])
            if m:
                out["version"] = m.group(1)
                break
    if "valid_until" in dt.header:
        m = _VALID_UNTIL.search(text)
        out["valid_until"] = _to_date(m.group(1)) if m else None
    return out


def _to_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s[:10])
    except (ValueError, TypeError):
        return None


def series_key(title: str | None) -> str | None:
    if not title:
        return None
    return re.sub(r"\s+", " ", _VERSION_STRIP.sub("", title)).strip().lower() or None


def main_entity_from_name(rel_path: str, dt: DocType) -> tuple[str | None, str]:
    if not dt.main_entity:
        return None, "id"
    m = re.search(dt.main_entity, rel_path.rsplit("/", 1)[-1])
    if not m:
        return None, "id"
    if "id" in m.groupdict() and m.group("id"):
        return m.group("id"), "id"
    return m.group("name"), "name"


def build_doc(f: LoadedFile, profile: Profile, llm=None) -> CatalogDoc:
    dt, by = classify(f.rel_path, f.text, profile, llm)
    h = parse_header(f, dt)
    raw, kind = main_entity_from_name(f.rel_path, dt)
    parts = f.rel_path.lower().split("/")[:-1]
    return CatalogDoc(
        id=f.rel_path, path=f.rel_path, format=f.format, doc_type=dt.id, doc_type_by=by, is_table=dt.table,
        title=h["title"], author=h["author"], doc_date=h["doc_date"], version=h["version"],
        valid_until=h["valid_until"], main_entity_raw=raw, main_entity_kind=kind,
        main_entity=raw if kind == "id" else None,
        series=series_key(h["title"]) if dt.supersession == "series" else None,
        archived_location=any(a.lower() in parts for a in profile.archive_folders),
        content_hash=f.content_hash, text=f.text, loaded=f,
    )


def _rank(d: CatalogDoc) -> tuple[int, str]:
    return (int(d.version) if d.version and d.version.isdigit() else 0, d.doc_date.isoformat() if d.doc_date else "")


def derive_status(docs: list[CatalogDoc], profile: Profile) -> None:
    """Set status, status_reason and superseded_by on every document (in place)."""
    by_type = {t.id: t for t in profile.doc_types}
    groups: dict[tuple, list[CatalogDoc]] = {}
    for d in docs:
        mode = by_type[d.doc_type].supersession
        key = None
        if mode == "entity" and d.main_entity:
            key = (d.doc_type, "entity", d.main_entity)
        elif mode == "series" and d.series:
            key = (d.doc_type, "series", d.series)
        if key:
            groups.setdefault(key, []).append(d)

    newer: dict[str, CatalogDoc] = {}
    for members in groups.values():
        best = max(members, key=_rank)
        for d in members:
            if d is not best and _rank(best) > _rank(d):
                newer[d.id] = best

    rd = profile.reporting_date
    for d in docs:
        label = by_type[d.doc_type].label or d.doc_type
        sup = newer.get(d.id)
        if d.valid_until and d.valid_until < rd:
            d.status = "expired"
            d.status_reason = f"Expired: {label} valid until {d.valid_until}, before the reporting date {rd}"
            if sup:
                d.superseded_by = sup.id
                d.status_reason += f"; also superseded by {sup.id}{_why(sup, d)}"
        elif sup:
            d.status = "superseded"
            d.superseded_by = sup.id
            d.status_reason = f"Superseded by {sup.id}{_why(sup, d)}"
        else:
            d.status = "current"
            bits = [f"Current {label}"]
            if d.version:
                bits.append(f"version {d.version}")
            if d.doc_date:
                bits.append(f"dated {d.doc_date}")
            if d.valid_until:
                bits.append(f"valid until {d.valid_until}")
            d.status_reason = ", ".join(bits)
        if d.archived_location:
            d.status_reason += ("" if d.status != "current" else
                                "; located in an archive folder, but no newer document of its kind was found")


def _why(new: CatalogDoc, old: CatalogDoc) -> str:
    if new.version and old.version and new.version != old.version:
        return f" (v{new.version} replaces v{old.version})"
    if new.doc_date and old.doc_date:
        return f" (dated {new.doc_date}, this one {old.doc_date})"
    return ""


# -- chunking ---------------------------------------------------------------------------------

_HEADING = re.compile(r"^#{1,6}\s+(.+)$")


def chunk_text(text: str, size: int, overlap: int) -> list[tuple[str | None, str]]:
    """Paragraph-aware chunks of ~size characters with overlap; each carries its nearest heading."""
    out: list[tuple[str | None, str]] = []
    heading: str | None = None
    cur, cur_heading = "", None
    for para in (p for p in text.split("\n\n") if p.strip()):
        first = para.strip().splitlines()[0]
        m = _HEADING.match(first)
        if m:
            heading = m.group(1).strip()
        if cur and len(cur) + len(para) > size:
            out.append((cur_heading, cur))
            cur = cur[-overlap:]
            cur_heading = heading       # the new chunk belongs to the section it starts in
        if not cur.strip():
            cur_heading = heading
        cur = (cur + "\n\n" + para).strip()
        while len(cur) > size * 1.5:
            out.append((cur_heading, cur[:size]))
            cur = cur[size - overlap:]
            cur_heading = heading
    if cur:
        out.append((cur_heading, cur))
    return out


def chunk_table_text(rendered: str, size: int) -> list[tuple[str | None, str]]:
    """Table renderings are split by rows with the sheet and header lines repeated."""
    out: list[tuple[str | None, str]] = []
    for block in rendered.split("\n\n"):
        lines = block.splitlines()
        head, rows = lines[:2], lines[2:]
        cur: list[str] = []
        for r in rows:
            if cur and sum(len(x) + 1 for x in head + cur) + len(r) > size * 2:
                out.append((lines[0], "\n".join(head + cur)))
                cur = []
            cur.append(r)
        out.append((lines[0], "\n".join(head + cur)))
    return out
