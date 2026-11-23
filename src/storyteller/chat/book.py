"""Fill a FactBook for a request: resolved facts of the named entities and the steps of the calculations run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from storyteller.chat.facts import FactBook
from storyteller.chat.markers import MarkerError, WorkspaceResolver
from storyteller.facts.extract import entity_of

if TYPE_CHECKING:
    from storyteller.calc.runner import CalcRun
    from storyteller.workspace import Workspace

MAX_FACTS = 40


def resolver_for(ws: Workspace) -> WorkspaceResolver:
    from storyteller.facts.labels import fact_label

    idx = ws.entity_index

    def name(eid: str) -> str:
        return idx.entities[eid].name if eid in idx.entities else eid

    def document(path: str) -> str | None:
        row = ws.catalog.execute("SELECT text FROM documents WHERE id=? AND status='current'",
                                 (path.replace("\\", "/"),)).fetchone()
        return row[0] if row else None

    def approved_claims() -> list[str]:
        from storyteller.writer.claims import ClaimGuard

        return ClaimGuard(ws.entity_index).approved_texts()

    return WorkspaceResolver(ws.traces, ws.facts, label=lambda key: fact_label(key, ws.profile.root, name),
                             documents=document, claims=approved_claims)


def build_book(ws: Workspace, entities: list[str], runs: list[CalcRun],
               resolver: WorkspaceResolver | None = None) -> tuple[FactBook, WorkspaceResolver]:
    resolver = resolver or resolver_for(ws)
    book = FactBook()
    for run in runs:   # calculations first: they are what a calculate question is about
        for step in run.headline.values():
            book.add_marker(resolver, f"{{{{{run.trace_id}::{step.id}}}}}")
        # every step the headline depends on (inputs, factors and intermediate results such as the
        # interpolated SFOC), so a text can describe the basis of the figure exactly
        lineage = {s.id for step in run.headline.values() for s in run.trace.lineage(step.id)}
        for s in run.trace:
            if s.id in lineage and len(book) < MAX_FACTS:
                book.add_marker(resolver, f"{{{{{run.trace_id}::{s.id}}}}}")
    facts = ws.facts
    keys = [k for k in facts.find_keys() if entity_of(k) in entities]
    for key in keys:
        if len(book) >= MAX_FACTS:
            break
        r = facts.get(key)
        if r is None or r.is_text:
            continue
        try:
            book.add_marker(resolver, f"{{{{fact:{key}}}}}")
            for i, _ in enumerate(r.alternatives[:2], 1):
                book.add_marker(resolver, f"{{{{fact:{key}~{i}}}}}")
        except MarkerError:
            continue
    return book, resolver
