"""Fact references and automatic citing (ported from Kompass, generalised to any marker).

**Fact references.** Every value shown to the model is registered in a ``FactBook`` under a short id
(``F1``, ``F2`` ...). The model writes ``{{F3}}`` where the number belongs, and ``expand_facts`` replaces
it with the exact value, unit and full marker, e.g. ``1.76 tCO2e/t {{fact:supplier.S06.pcf}}``. The model
never types the number, so it cannot get it wrong. If it wrote the number anyway, only the marker is added.

**Automatic citing.** ``auto_cite`` inserts a marker after an uncited number when exactly one known
fact has that value (within the rounding the writer used); ambiguous numbers stay uncited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from storyteller.chat.citations import CitationReport, check_citations, numbers
from storyteller.chat.markers import MARKER, MarkerError, Resolved, Resolver

FACT_REF = re.compile(r"\{\{?\s*(F\d+)\s*\}?\}")


def format_number(v: Decimal, *, signed: bool = False) -> str:
    """Display rounding for computed values; a value with few decimals keeps them as written ("3.0" stays "3.0")."""
    a = abs(v)
    if a >= 1000:
        places = 0
    elif a >= 100:
        places = 1
    elif a >= 1 or a == 0:
        places = 2
    else:  # 3 significant digits for small values
        places = max(3, -a.adjusted() + 2)
    written = -v.as_tuple().exponent if isinstance(v.as_tuple().exponent, int) else places
    if 0 < written <= places:   # as written in the source, e.g. 3.0 or 1.76
        txt = f"{a:,.{written}f}"
        return ("-" if v < 0 else "+" if signed and v > 0 else "") + txt
    q = a.quantize(Decimal(1).scaleb(-places))
    txt = f"{q:,.{places}f}"
    if places and "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    if v < 0 and q != 0:
        return "-" + txt
    return ("+" + txt) if signed and v > 0 else txt


@dataclass(frozen=True)
class BookFact:
    ref: str
    resolved: Resolved

    @property
    def marker(self) -> str:
        return self.resolved.marker

    @property
    def display(self) -> str:
        r = self.resolved
        num = format_number(r.value, signed=r.mode != "value")
        if r.mode == "pct" or r.unit == "%":
            return f"{num}%"
        return num if r.unit in ("-", "") else f"{num} {r.unit}"

    def line(self) -> str:
        """How the fact is shown to the model: reference, label, value and frame."""
        from storyteller.facts.labels import describe_frame

        r = self.resolved
        kind = {"pct": "relative change: ", "delta": "change: "}.get(r.mode, "")
        extra = f"; {r.status.upper()}, may only be mentioned as outdated" if r.status != "current" else ""
        notes = "".join(f" Note: {n[:200]}." for n in r.notes)
        return f"{{{{{self.ref}}}}} = {self.display}: {kind}{r.label} ({describe_frame(r.qualifiers)}{extra}).{notes}"


@dataclass
class FactBook:
    facts: dict[str, BookFact] = field(default_factory=dict)
    by_marker: dict[str, str] = field(default_factory=dict)
    turn_refs: list[str] = field(default_factory=list)
    issued: int = 0                       # references handed out, including skipped ones

    def add(self, resolved: Resolved) -> str:
        ref = self.by_marker.get(resolved.marker)
        if ref is None:
            self.issued += 1
            ref = f"F{self.issued}"
            self.facts[ref] = BookFact(ref, resolved)
            self.by_marker[resolved.marker] = ref
        if ref not in self.turn_refs:
            self.turn_refs.append(ref)
        return ref

    def add_marker(self, resolver: Resolver, marker: str) -> str:
        return self.add(resolver.resolve(marker))

    def skip(self) -> None:
        """Leave a gap in the numbering (a restored reference whose value no longer exists)."""
        self.issued += 1

    def start_turn(self) -> None:
        self.turn_refs = []

    def __contains__(self, ref: object) -> bool:
        return ref in self.facts

    def __len__(self) -> int:
        return len(self.facts)

    def lines(self, refs: list[str] | None = None) -> str:
        return "\n".join(self.facts[r].line() for r in (refs or list(self.facts)) if r in self.facts)

    def public(self) -> dict[str, dict[str, str]]:
        return {r: {"display": f.display, "marker": f.marker, "label": f.resolved.label, "unit": f.resolved.unit}
                for r, f in self.facts.items()}


def expand_facts(text: str, book: FactBook) -> str:
    """Replace ``{{F3}}`` with value, unit and marker; unknown references are left for the checker."""
    out: list[str] = []
    last = 0
    for m in FACT_REF.finditer(text):
        fact = book.facts.get(m.group(1))
        out.append(text[last:m.start()])
        last = m.end()
        if fact is None:
            out.append(m.group(0))
            continue
        before = "".join(out)
        line_start = before.rfind("\n") + 1
        window_start = max(line_start, len(before) - 48)
        prev_marker = before.rfind("}}")
        window_start = max(window_start, prev_marker + 2 if prev_marker >= 0 else 0)
        nums = [n for n in numbers(before[window_start:], window_start) if not n.legal and not n.is_year]
        gap = before[nums[-1].end:] if nums else ""
        # "1.07 tCO2e/t {{F3}}" counts; "Category 1 is {{F3}}" does not (the number must end right before it)
        already = bool(nums) and len(gap.strip()) <= len(fact.resolved.unit) + 1 \
            and abs(abs(nums[-1].value) - abs(fact.resolved.value)) <= nums[-1].tol
        if already:
            out.append(fact.marker if before.endswith(" ") else " " + fact.marker)
        else:
            out.append(f"{fact.display} {fact.marker}")
        unit = "%" if fact.resolved.mode == "pct" else fact.resolved.unit
        last = max(last, _unit_end(text, last, unit))   # "{{F3}} tCO2e/t": the reference brings the unit
        if text[last:last + 1].isalnum():   # keep a space between the marker and the next word
            out.append(" ")
    out.append(text[last:])
    return "".join(out)


def markers_to_refs(text: str, book: FactBook, resolver: Resolver) -> str:
    """Full markers the writer typed (``{{fact:...}}``, ``{{trace::step}}``) become fact references, so the value
    is inserted when no number precedes them and a repeated unit is dropped, exactly as for ``{{F3}}``."""
    def repl(m):
        try:
            return "{{" + book.add_marker(resolver, m.group(0)) + "}}"
        except MarkerError:
            return m.group(0)       # left for the checker to report

    return MARKER.sub(repl, text)


def _unit_end(text: str, pos: int, unit: str) -> int:
    """Index after a unit written right after ``pos`` (same spelling, ignoring case and spaces), else ``pos``."""
    if unit in ("-", ""):
        return pos
    u = re.sub(r"\s", "", unit.lower())
    m = re.match(r"\s?(\S+(?:\s\S+){0,2})", text[pos:])
    if not m:
        return pos
    chunk = m.group(1)
    for k in range(len(chunk), 0, -1):
        piece = chunk[:k].rstrip(".,;:!?)*_ ")
        end = pos + m.start(1) + len(piece)
        if re.sub(r"\s", "", piece.lower()) == u and not text[end:end + 1].isalnum():
            return end
    return pos


def auto_cite(text: str, report: CitationReport, book: FactBook) -> tuple[str, list[int]]:
    inserts: list[tuple[int, str]] = []
    for u in report.uncited:
        parsed = numbers(text[u.start:u.end + 12], u.start)
        if not parsed:
            continue
        n = parsed[0]
        match = None
        for refs in (book.turn_refs, list(book.facts)):
            found = [book.facts[r] for r in refs if r in book.facts
                     and abs(abs(book.facts[r].resolved.value) - abs(n.value)) <= n.tol
                     and n.pct == (book.facts[r].resolved.unit == "%" or book.facts[r].resolved.mode == "pct")]
            found = list({f.marker: f for f in found}.values())
            if len(found) == 1:
                match = found[0]
                break
            if len(found) > 1:
                break
        if match is None:
            continue
        unit = "%" if match.resolved.mode == "pct" else match.resolved.unit
        end = _unit_end(text, n.end, unit)
        inserts.append((end, " " + match.marker))
    starts: list[int] = []
    for pos, ins in sorted(inserts, reverse=True):
        text = text[:pos] + ins + text[pos:]
    shift = 0
    for pos, ins in sorted(inserts):
        starts.append(pos + shift + 1)
        shift += len(ins)
    return text, starts


@dataclass
class Finalised:
    text: str
    report: CitationReport
    auto_cited: int


def finalise(raw: str, book: FactBook, resolver: Resolver) -> Finalised:
    """Expand fact references, auto-cite what is unambiguous, and check the result."""
    text = expand_facts(markers_to_refs(raw, book, resolver), book)
    report = check_citations(text, resolver)
    text, starts = auto_cite(text, report, book)
    if starts:
        report = check_citations(text, resolver)
        auto = set(starts)
        for c in report.citations:
            if c.start in auto:
                c.auto = True
    return Finalised(text=text, report=report, auto_cited=len(starts))


def problem_lines(report: CitationReport, book: FactBook) -> list[str]:
    def name(marker: str) -> str:     # repair messages use the reference the writer knows, never a raw marker
        ref = book.by_marker.get(marker)
        return "{{" + ref + "}}" if ref else marker

    lines = [f"{name(c.marker)}: {c.message or c.status}" for c in report.citations
             if c.status not in ("ok", "ref", "document")]
    for u in report.uncited:
        parsed = numbers(u.text)
        hint = ""
        if parsed:
            cands = [f for f in book.facts.values() if abs(abs(f.resolved.value) - abs(parsed[0].value)) <= parsed[0].tol]
            if cands:
                hint = " (could be " + ", ".join(f"{{{{{f.ref}}}}} = {f.resolved.label}" for f in cands[:3]) + ")"
        lines.append(f'"{u.text}" has no citation{hint}')
    return lines


def render_citations(text: str, resolver: Resolver) -> str:
    """Replace markers with readable source citations ``[path]`` (for plain-text outputs and scoring)."""
    from storyteller.chat.markers import MARKER, MarkerError

    def repl(m: re.Match) -> str:
        try:
            r = resolver.resolve(m.group(0))
        except MarkerError:
            return ""
        if r.kind == "alternative":
            # a rejected value is not a source of the answer: plain text labels it; the marker (kept in the
            # marked text for the UI) still links to the outdated document
            cite = f"[{r.status} source]" if r.status in ("superseded", "expired") else "[rejected value]"
        else:
            cite = " ".join(f"[{s}]" for s in [s for s in r.sources if "/" in s][:10])
        return cite + (" " if m.string[m.end():m.end() + 1].isalnum() else "")

    out = MARKER.sub(repl, text)

    def merge(m: re.Match) -> str:
        """A run of adjacent bracket citations becomes its unique paths, in order."""
        paths = re.findall(r"\[([^\[\]\n]+)\]", m.group(0))
        tail = " " if m.group(0).endswith(" ") else ""
        return " ".join(f"[{p}]" for p in dict.fromkeys(p.strip() for p in paths)) + tail

    out = re.sub(r"(?:\[[^\[\]\n]+\.(?:md|txt|eml|csv|xlsx)(?:#[^\]]*)?\][ ,]*)+", merge, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return re.sub(r"[ \t]+([.,;:)])", r"\1", out)
