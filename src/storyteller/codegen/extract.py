"""Spec extraction (plan 6.1 A): one document section at a time, then merged into a draft spec for review.

Rules: every quantity quotes the sentence or equation it came from (checked verbatim against the document);
units are mandatory; whatever the document does not define becomes an open question, never a guess.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from storyteller.codegen.formula import FormulaError, names
from storyteller.codegen.providers import CodegenLLM
from storyteller.codegen.spec import CalcSpec, Quantity, Reference, WorkedExample
from storyteller.writer.answer import load_prompt


class DraftQuantity(BaseModel):
    id: str
    label: str
    unit: str
    kind: Literal["input", "constant", "factor", "calculated"]
    formula: str | None = None
    value: float | None = None
    source_quote: str


class DraftExample(BaseModel):
    name: str
    inputs: dict[str, float]
    expected: dict[str, float]
    source_quote: str


class DraftSection(BaseModel):
    quantities: list[DraftQuantity] = []
    worked_examples: list[DraftExample] = []
    open_questions: list[str] = []


def sections(text: str, max_chars: int = 6000) -> list[tuple[str, str]]:
    """Split at level-1/2 Markdown headings; long sections are cut into pieces."""
    parts: list[tuple[str, str]] = []
    heading, buf = "Introduction", []
    for line in text.splitlines():
        m = re.match(r"^#{1,2}\s+(.+)$", line)
        if m and buf:
            parts.append((heading, "\n".join(buf)))
            buf = []
        if m:
            heading = m.group(1).strip()
        buf.append(line)
    if buf:
        parts.append((heading, "\n".join(buf)))
    out = []
    for h, body in parts:
        for i in range(0, len(body), max_chars):
            out.append((h, body[i:i + max_chars]))
    return [(h, b) for h, b in out if b.strip()]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("**", "")).strip().lower()


def extract_spec(provider: CodegenLLM, document: str, *, module: str, name: str, reference: Reference,
                 scope: str, progress=None) -> CalcSpec:
    say = progress or (lambda m: None)
    doc_norm = _norm(document)
    quantities: dict[str, Quantity] = {}
    examples: list[WorkedExample] = []
    questions: list[str] = []
    template = load_prompt("codegen_spec.md")
    known: list[str] = []
    for heading, body in sections(document):
        say(f"section: {heading}")
        prompt = template.substitute(schema=DraftSection.model_json_schema(), known=", ".join(known) or "(none yet)",
                                     section=f"## {heading}\n{body}")
        try:
            draft = provider.structured(prompt, DraftSection)
        except Exception as e:  # noqa: BLE001 - one bad section must not stop the extraction
            questions.append(f"section '{heading}' could not be read: {e}")
            continue
        for d in draft.quantities:
            qid = re.sub(r"[^a-z0-9_]", "_", d.id.lower()).strip("_") or "q"
            if qid in quantities:
                continue
            if not d.source_quote or _norm(d.source_quote) not in doc_norm:
                questions.append(f"{qid} ({d.label}): its source quote was not found verbatim in the document")
                continue
            quantities[qid] = Quantity(id=qid, label=d.label, unit=d.unit or "-", kind=d.kind, formula=d.formula,
                                       value=Decimal(str(d.value)) if d.value is not None else None,
                                       reference=f"{reference.document}, section {heading}",
                                       source_quote=d.source_quote.strip()[:400])
            known.append(qid)
        for e in draft.worked_examples:
            if _norm(e.source_quote) in doc_norm:
                examples.append(WorkedExample(name=e.name, inputs=e.inputs,
                                              expected={k: Decimal(str(v)) for k, v in e.expected.items()},
                                              source=e.source_quote[:300]))
        questions += draft.open_questions
    for q in quantities.values():   # formulas must parse and use only known quantities
        if q.kind == "calculated":
            try:
                missing = [n for n in names(q.formula or "") if n not in quantities]
            except FormulaError as e:
                missing, q.formula = [], None
                questions.append(f"{q.id}: formula could not be parsed ({e})")
            if missing:
                questions.append(f"{q.id}: formula uses undefined quantities {missing}")
    return CalcSpec(module=module, name=name, reference=reference, scope=scope, quantities=list(quantities.values()),
                    worked_examples=examples, open_questions=list(dict.fromkeys(questions)))


def coverage(draft: CalcSpec, reviewed: CalcSpec) -> dict:
    """How much of a reviewed spec a draft found: a reviewed quantity counts as found when a draft quantity has
    the same dimension-free unit and shares a significant word of its label."""
    def words(s: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 3}

    found, missed = [], []
    for r in reviewed.quantities:
        hit = any(_norm(d.unit) == _norm(r.unit) and words(d.label) & words(r.label) for d in draft.quantities)
        (found if hit else missed).append(r.id)
    return {"found": found, "missed": missed, "share": round(len(found) / max(1, len(reviewed.quantities)), 2),
            "draft_quantities": len(draft.quantities), "open_questions": len(draft.open_questions)}
