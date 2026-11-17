"""Answer writer v0 (plan 5.6 step 4): status-labelled evidence in, cited answer out.

Post-checks in code: cited paths must exist in the catalog (others are reported), and numbers not
found in the evidence are reported as unverified. The full number/sentence checks replace this
with the shared Kompass-based code in phases 5 and 8.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING

from storyteller.entities.index import EntityIndex
from storyteller.orchestrator.retrieval import Hit, RetrievalResult
from storyteller.profile import Profile
from storyteller.settings import REPO_ROOT

if TYPE_CHECKING:
    from storyteller.orchestrator.tools import ToolResult

PROMPTS = REPO_ROOT / "prompts"
_BRACKET = re.compile(r"\[([^\[\]\n]+)\]")
_EXT = re.compile(r"\.(md|txt|eml|csv|xlsx)$", re.IGNORECASE)
_NUM = re.compile(r"(?<![\w.])\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")
_DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b")   # dates and months are not values
# Numbers that are not values: years, single digits
_IGNORE_NUM = re.compile(r"^(19|20)\d\d$|^\d$")


@dataclass
class Answer:
    question: str
    answer: str
    retrieved: list[dict]                       # [{file, score}] in the scoring format
    cited: list[str]
    bad_citations: list[str] = field(default_factory=list)
    unverified_numbers: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    project: str | None = None
    traces: list[str] = field(default_factory=list)   # trace ids of every calculation the answer relies on
    route: str | None = None
    tool_calls: list[dict] = field(default_factory=list)
    answer_marked: str = ""                             # with citation markers, for the UI
    citation_ok: bool | None = None
    consistency: dict | None = None                     # sentence check report (5.10)
    consistency_ok: bool | None = None
    claim_violations: list[str] = field(default_factory=list)


def load_prompt(name: str) -> Template:
    return Template((PROMPTS / name).read_text(encoding="utf-8"))


def format_source_rules(profile: Profile) -> str:
    lines = []
    for attr, rule in profile.source_rules.items():
        bits = []
        if rule.get("precedence"):
            bits.append("precedence " + " > ".join(rule["precedence"]))
        if rule.get("require_status"):
            bits.append(f"only {rule['require_status']} sources")
        if rule.get("prefer"):
            bits.append(f"prefer {rule['prefer'].replace('_', ' ')}")
        if rule.get("authority"):
            bits.append(f"authority: {rule['authority']} (only approved claims may be used)")
        line = f"- {attr}: {'; '.join(bits)}"
        if rule.get("note"):
            line += f". {rule['note']}"
        lines.append(line)
    return "\n".join(lines) or "(none)"


def format_entities(result: RetrievalResult, index: EntityIndex, retr_docs: dict) -> str:
    if not result.entities:
        return "(none detected)"
    lines = []
    for eid in result.entities:
        e = index.entities.get(eid)
        if not e:
            continue
        others = sorted(a for a in e.aliases if a not in (e.id, e.name))
        line = f"- {e.id} ({e.type}): {e.name}"
        if others:
            line += f"; also called {', '.join(others[:6])}"
        docs = sorted(d for d, role in result.entity_docs.get(eid, {}).items() if role == "main")
        if docs:
            line += "; documents about it: " + ", ".join(f"[{d}] ({retr_docs[d]['status']})" for d in docs)
        lines.append(line)
    return "\n".join(lines)


def format_evidence(hits: list[Hit]) -> str:
    blocks = []
    for h in hits:
        meta = f"{h.doc_type_label}; status: {h.status} ({h.status_reason})"
        if h.in_project is False:
            meta += "; not in project"
        head = f"--- Source [{h.doc_id}]\n{meta}"
        if h.heading and not h.is_table:
            head += f"\nSection: {h.heading}"
        blocks.append(f"{head}\n{h.text.strip()}")
    return "\n\n".join(blocks)


def cited_paths(text: str) -> list[str]:
    """Paths in square brackets; one bracket may hold several, separated by commas or semicolons."""
    out = []
    for m in _BRACKET.finditer(text):
        for part in re.split(r"[;,]\s*", m.group(1)):
            part = part.strip().split("#")[0].replace("\\", "/")
            if _EXT.search(part):
                out.append(part)
    return list(dict.fromkeys(out))


def check_answer(text: str, hits: list[Hit], known_docs: set[str], computed: list[Decimal] | None = None,
                 tool_text: str = "") -> tuple[list[str], list[str], list[str]]:
    cited = cited_paths(text)
    bad = [c for c in cited if c not in known_docs]
    evidence_text = " ".join(h.text for h in hits) + " " + tool_text
    evidence_nums = {_norm(n) for n in _NUM.findall(_DATE.sub(" ", evidence_text))}
    unverified = []
    for n in _NUM.findall(_DATE.sub(" ", _BRACKET.sub("", text))):
        if _IGNORE_NUM.match(n) or _norm(n) in evidence_nums or _matches_computed(n, computed or []):
            continue
        unverified.append(n)
    return [c for c in cited if c in known_docs], bad, list(dict.fromkeys(unverified))


def _norm(n: str) -> str:
    n = n.replace(",", "").replace(" ", "")
    return n.rstrip("0").rstrip(".") if "." in n else n


def _matches_computed(n: str, computed: list[Decimal]) -> bool:
    """A number written with d decimals matches a computed value that rounds to it (display rounding)."""
    try:
        x = Decimal(n.replace(",", "").replace(" ", ""))
    except InvalidOperation:
        return False
    decimals = len(n.split(".")[1]) if "." in n else 0
    half = Decimal(5) * Decimal(10) ** (-decimals - 1)
    return any(abs(v - x) <= half for v in computed)


def label_outdated_citations(text: str, docs_meta: dict) -> str:
    """An answer may mention an outdated document, but not cite it as a source: in plain text a citation of a
    superseded or expired document becomes a status label naming the file."""
    def repl(m: re.Match) -> str:
        parts = []
        for part in re.split(r"[;,]\s*", m.group(1)):
            path = part.strip().split("#")[0].replace("\\", "/")
            status = docs_meta.get(path, {}).get("status")
            parts.append(f"outdated source: {status}" if status in ("superseded", "expired")
                         else part.strip())
        return "[" + "; ".join(parts) + "]"

    return _BRACKET.sub(repl, text)


def format_tools(tool_results: list[ToolResult]) -> str:
    if not tool_results:
        return "(none)"
    return "\n\n".join(f"--- {t.tool}{'' if t.ok else ' (failed)'}\n{t.text}" for t in tool_results)


def write_answer(llm, question: str, result: RetrievalResult, index: EntityIndex, profile: Profile,
                 docs_meta: dict, prompt_file: Path | str = "answer.md",
                 tool_results: list[ToolResult] | None = None, book=None, resolver=None, checker=None,
                 guard=None) -> Answer:
    """Write an answer. With a FactBook the model may write {{F3}} references: code expands them, runs the
    citation check, the sentence checks (5.10) and the claim guard, and renders markers as [path] citations
    in ``answer`` (``answer_marked`` keeps the markers for the UI)."""
    tool_results = tool_results or []
    facts_text = book.lines() if book is not None and len(book) else "(none)"
    prompt = load_prompt(str(prompt_file)).substitute(
        company=profile.company,
        source_rules=format_source_rules(profile),
        entities=format_entities(result, index, docs_meta),
        facts=facts_text,
        tools=format_tools(tool_results),
        evidence=format_evidence(result.hits),
        question=question,
    )
    raw = llm.chat([{"role": "user", "content": prompt}])
    marked, consistency, citation_ok, claims = raw, None, None, []
    text = raw
    if book is not None and resolver is not None:
        from storyteller.chat.facts import finalise, render_citations

        fin = finalise(raw, book, resolver)
        marked = fin.text
        citation_ok = all(c.status in ("ok", "ref") for c in fin.report.citations)
        if checker is not None:
            consistency = checker.check(marked, fin.report)
        text = render_citations(marked, resolver)
    text = label_outdated_citations(text, docs_meta)
    if guard is not None:
        claims = [u.message() for u in guard.violations(text)]
    computed = [s.value for t in tool_results if t.tool == "run_calc" and t.ok for s in t.data.trace]
    computed += [f.resolved.value for f in (book.facts.values() if book is not None else [])]
    cited, bad, unverified = check_answer(text, result.hits, set(docs_meta), computed,
                                          " ".join(t.text for t in tool_results if t.tool != "run_calc"))
    # retrieved = every evidence source used: tool sources first, then retrieved chunks
    retrieved = [{"file": s, "score": 1.0} for t in tool_results for s in t.sources]
    retrieved += [{"file": h.doc_id, "score": round(h.score, 3)} for h in result.hits]
    traces = [tid for t in tool_results for tid in t.trace_ids]
    ans = Answer(question, text, retrieved, cited, bad, unverified, result.entities, result.project, traces=traces)
    ans.answer_marked = marked
    ans.citation_ok = citation_ok
    ans.consistency = consistency.model_dump() if consistency is not None else None
    ans.consistency_ok = consistency.ok if consistency is not None else None
    ans.claim_violations = claims
    return ans
