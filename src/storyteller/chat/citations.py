"""Check that every number in a text is backed by a marker (ported from Kompass, generalised).

For each marker, the nearest preceding number in the same stretch of text is compared with the
resolved value, within one unit of the last digit the writer used ("562,235", "0.56 million", "-45.2 %").
Signs are not compared ("a deficit of 838 t" correctly cites -838 t). A marker with no number before
it is a plain reference. Numbers no marker covers are listed as ``uncited`` (years, article numbers,
small counts and identifiers such as ``W-32DF`` are ignored).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel

from storyteller.chat.markers import MARKER, MarkerError, Resolved, Resolver

_SCALES = {"k": 3, "K": 3, "thousand": 3, "M": 6, "million": 6, "mn": 6, "m": 6, "bn": 9, "billion": 9}
NUMBER = re.compile(
    r"(?<![\w.,\-])(?P<sign>[-−–+]?)\s?(?P<int>\d{1,3}(?:[,   ]\d{3})+|\d+)(?:\.(?P<frac>\d+))?"
    r"(?:\s?(?P<scale>thousand|million|billion|mn|bn|k|K|M)(?![\w]))?(?![\w])"
)
_LEGAL_BEFORE = re.compile(
    r"(?:\b(?:Art(?:icle)?s?\.?|Annex(?:es)?|Eq\.?|Equation|point|col\.?|column|Regulation|Directive|IMO|No\.|"
    r"Scenario|Scope|Category|Cat|ISO|EN|section|step|Q)|§)\s*(?:\(EU\)\s*)?$",
    re.IGNORECASE,
)
_YEAR = range(1990, 2101)
FACT_LEFTOVER = re.compile(r"\{\{?\s*(F\d+)\s*\}?\}")
BRACES = re.compile(r"\{\{[^{}\n]*\}\}")     # anything written as a reference, valid or not
Status = Literal["ok", "mismatch", "ref", "unknown", "invalid", "document"]
_DOC_CITE = re.compile(r"\[(?P<path>[^\[\]\n#;]+?\.[A-Za-z0-9]{2,5})(?:#[^\[\]\n]*)?\]")


class Citation(BaseModel):
    marker: str
    start: int
    end: int
    status: Status
    written: str | None = None
    written_start: int | None = None
    resolved: Resolved | None = None
    message: str | None = None
    auto: bool = False


class UncitedNumber(BaseModel):
    text: str
    start: int
    end: int


class CitationReport(BaseModel):
    citations: list[Citation]
    uncited: list[UncitedNumber]

    @property
    def ok(self) -> bool:
        return not self.uncited and all(c.status in ("ok", "ref", "document") for c in self.citations)

    @property
    def problems(self) -> list[str]:
        out = [f"{c.marker}: {c.message}" for c in self.citations if c.status not in ("ok", "ref", "document")]
        out += [f"uncited number '{u.text}'" for u in self.uncited]
        return out


class Num(BaseModel):
    text: str
    start: int
    end: int
    value: Decimal
    tol: Decimal
    is_year: bool
    legal: bool
    small_int: bool
    pct: bool


def numbers(text: str, offset: int = 0) -> list[Num]:
    out: list[Num] = []
    for m in NUMBER.finditer(text):
        intpart = re.sub(r"[,   ]", "", m["int"])
        frac = m["frac"] or ""
        try:
            v = Decimal(f"{intpart}.{frac}" if frac else intpart)
        except InvalidOperation:
            continue
        scale = _SCALES.get(m["scale"] or "", 0)
        tol = Decimal(1).scaleb(-len(frac) + scale) + Decimal("1e-9")   # one unit of the last written digit
        v = v.scaleb(scale)
        if m["sign"] in ("-", "−", "–"):
            v = -v
        after = text[m.end():m.end() + 2]
        # the pattern may start at a space before the digits (after "**" or ":"): offsets point at the stripped text
        raw = m.group(0)
        start, end = m.start() + len(raw) - len(raw.lstrip()), m.end() - (len(raw) - len(raw.rstrip()))
        out.append(Num(
            text=raw.strip(), start=offset + start, end=offset + end, value=v, tol=tol,
            is_year=not frac and not scale and int(intpart) in _YEAR and len(intpart) == 4,
            legal=(bool(_LEGAL_BEFORE.search(text[max(0, start - 24):start])) or after.startswith("/")
                   or text[max(0, start - 2):start][-1:] == "/"),
            small_int=not frac and not scale and abs(v) <= 12,
            pct=text[m.end():m.end() + 3].lstrip().startswith("%"),
        ))
    return out


def mask_code(text: str) -> str:
    return re.sub(r"```.*?```|`[^`\n]*`", lambda m: " " * len(m.group(0)), text, flags=re.DOTALL)


def check_citations(text: str, resolver: Resolver) -> CitationReport:
    masked = mask_code(text)
    citations: list[Citation] = []
    used: set[int] = set()
    prev_end = 0
    for m in MARKER.finditer(masked):
        line_start = masked.rfind("\n", 0, m.start()) + 1
        win_start = max(prev_end, line_start, m.start() - 160)
        cands = [n for n in numbers(MARKER.sub(lambda x: " " * len(x.group(0)), masked[win_start:m.start()]),
                                    win_start) if n.start not in used]
        prev_end = m.end()
        base = {"marker": m.group(0), "start": m.start(), "end": m.end()}
        try:
            r = resolver.resolve(m.group(0))
        except MarkerError as e:
            if cands:
                used.add(cands[-1].start)
            citations.append(Citation(**base, status="unknown", message=str(e).strip("'\"")))
            continue
        if not cands:
            citations.append(Citation(**base, status="ref", resolved=r))
            continue
        match = next((n for n in reversed(cands) if abs(abs(n.value) - abs(r.value)) <= n.tol), None)
        if match is None:
            pick = next((n for n in reversed(cands) if not n.is_year and not n.legal), cands[-1])
            used.add(pick.start)
            citations.append(Citation(**base, status="mismatch", written=pick.text, written_start=pick.start,
                                      resolved=r, message=f"text says {pick.text}, source says {r.value} {r.unit}"))
            continue
        used.add(match.start)
        citations.append(Citation(**base, status="ok", written=match.text, written_start=match.start, resolved=r))

    for m in FACT_LEFTOVER.finditer(masked):
        citations.append(Citation(marker=m.group(0), start=m.start(), end=m.end(), status="unknown",
                                  message=f"{m.group(1)} is not a known fact reference"))
    # a made-up reference ({{ref_change}}, {{C04}}) would reach the reader as raw braces: it is a problem to repair
    taken = {c.start for c in citations}
    for m in BRACES.finditer(masked):
        if m.start() not in taken:
            citations.append(Citation(marker=m.group(0), start=m.start(), end=m.end(), status="invalid",
                                      message="is not a reference from a tool result; write the value's own ref "
                                              "(for example {{F3}}) or say it in words"))
    citations.sort(key=lambda c: c.start)
    no_markers = MARKER.sub(lambda m: " " * len(m.group(0)), masked)
    no_markers = re.sub(r"\[[^\[\]\n]*\]", lambda m: " " * len(m.group(0)), no_markers)   # [path] citations
    uncited = [UncitedNumber(text=n.text, start=n.start, end=n.end) for n in numbers(no_markers)
               if n.start not in used and not n.is_year and not n.legal and not (n.small_int and not n.pct)]
    claim_texts = getattr(resolver, "claim_texts", None)
    if claim_texts is not None and uncited:
        uncited = _claim_quotes(masked, uncited, claim_texts())
    doc_text = getattr(resolver, "document_text", None)
    if doc_text is not None and uncited:
        uncited = _document_quotes(masked, uncited, citations, doc_text)
        citations.sort(key=lambda c: c.start)
    return CitationReport(citations=citations, uncited=uncited)


def _digits(text: str) -> str:
    return re.sub(r"[,   ]", "", text)


def _claim_quotes(text: str, uncited: list[UncitedNumber], claims: list[str]) -> list[UncitedNumber]:
    """Numbers inside an approved claim, written in its approved wording (case and spacing aside), need no
    reference: the claim register is their source, and the claim guard checks the claim itself."""
    spans = []
    for claim in claims:
        words = claim.strip().rstrip(".").split()
        if not words:
            continue
        pattern = r"\s+".join(re.escape(w) for w in words)
        spans += [(m.start(), m.end()) for m in re.finditer(pattern, text, re.IGNORECASE)]
    return [u for u in uncited if not any(a <= u.start and u.end <= b for a, b in spans)]


def _document_quotes(text: str, uncited: list[UncitedNumber], citations: list[Citation],
                     doc_text) -> list[UncitedNumber]:
    """A number quoted from a current document counts as cited when a ``[path#locator]`` citation follows it in
    the same sentence and the document's text contains that number as written (digits compared, separators
    ignored). Outdated documents are not citable (``doc_text`` returns None for them)."""
    left = []
    for u in uncited:
        end = len(text)
        for stop in re.finditer(r"[.!?](?:\s|$)|\n", text[u.end:]):
            end = u.end + stop.start()
            break
        hit = None
        for m in _DOC_CITE.finditer(text, u.end, min(end + 1, len(text))):
            body = doc_text(m["path"].strip())
            if body and re.search(rf"(?<![\d.]){re.escape(_digits(u.text).lstrip('+-−–'))}(?![\d])",
                                  _digits(body)):
                hit = m
                break
        if hit is None:
            left.append(u)
            continue
        citations.append(Citation(marker=hit.group(0), start=hit.start(), end=hit.end(), status="document",
                                  written=u.text, written_start=u.start))
    return left
