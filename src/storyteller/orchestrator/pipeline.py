"""Answer pipeline (plan 5.6): retrieve -> plan -> resolved facts + tools -> write -> post-checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from storyteller.facts.extract import entity_of
from storyteller.facts.issues import issues_for
from storyteller.orchestrator.planner import PlanResult, make_plan
from storyteller.orchestrator.retrieval import RetrievalResult
from storyteller.orchestrator.tools import CompletenessArgs, RunCalcArgs, ToolResult, completeness, run_calc
from storyteller.writer.answer import Answer, write_answer

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

MAX_FACT_LINES = 30


def _fmt(v, unit) -> str:
    s = f"{v.normalize():f}" if hasattr(v, "normalize") else str(v)
    return f"{s} {unit or ''}".strip()


def resolved_facts(ws: Workspace, entities: list[str], project: str | None = None) -> ToolResult | None:
    """Resolved facts and open data issues for the entities a question names (plan 5.6 step 4)."""
    if not entities:
        return None
    facts = ws.facts
    keys = [k for k in facts.find_keys() if entity_of(k) in entities]
    if project:
        keys += [k for k in facts.project_keys(project) if entity_of(k) in entities and k not in keys]
    lines: list[str] = []
    sources: list[str] = []
    for key in keys[:MAX_FACT_LINES]:
        r = facts.get(key, project=project)
        if r is None:
            continue
        srcs = ", ".join(f"[{e.source}]" for e in r.evidence)
        line = f"- {key} = {_fmt(r.value, r.unit)} ({r.qualifiers.describe()}; rule {r.rule}) from {srcs}"
        for a in r.alternatives:
            line += f"\n    rejected: {_fmt(a.value, a.unit)} from [{a.evidence.source}] ({a.evidence.status}): {a.reason}"
        lines.append(line)
        sources += [e.source for e in r.evidence if "/" in e.source]
    issue_rows = {}
    for e in entities:
        for i in issues_for(ws.catalog, entity=e):
            issue_rows[i["id"]] = i
    if issue_rows:
        lines.append("Open data issues:")
        lines += [f"- {i['type']}: {i['summary']}" for i in issue_rows.values()]
    if not lines:
        return None
    head = "Resolved facts (one value per attribute, chosen by the company source rules; rejected values listed)"
    if project:
        head += f"; project scope {project}: project assumptions apply"
    return ToolResult("resolved_facts", head + ":\n" + "\n".join(lines), list(dict.fromkeys(sources)))


@dataclass
class Gathered:
    result: RetrievalResult
    plan: PlanResult
    tools: list[ToolResult]

    @property
    def runs(self) -> list:
        return [t.data for t in self.tools if t.tool == "run_calc" and t.ok]


def related_entities(ws: Workspace, entities: list[str]) -> list[str]:
    """Entities an expanding relation links to the given ones (for example a customer's vessels), not already in."""
    rels = ws.profile.entities.expand_relations
    if not rels:
        return []
    out = [s for e in entities for s in ws.entity_index.subjects_of(e, rels)]
    return [s for s in dict.fromkeys(out) if s not in entities]


def gather(ws: Workspace, text: str, *, project: str | None = None, detect_project: bool = True, top_k: int = 8,
           run: str = "interactive", entities: list[str] | None = None, narrative: str | None = None) -> Gathered:
    """Evidence for a question or narrative request: retrieval, a plan, resolved facts and tool results.
    ``entities`` are added to the entities found in the text (a narrative request names them explicitly), and
    named entities bring the entities related to them by an expanding relation (a customer -> the vessels it
    operates, entities.yaml text_relations)."""
    named = list(dict.fromkeys([*ws.entity_index.find_mentions(text), *(entities or [])]))
    extra = [*(entities or []), *related_entities(ws, named)]
    result = ws.retriever.search(text, top_k=top_k, project=project, detect_project=detect_project,
                                 extra_entities=extra or None)
    plan = make_plan(ws, text, result.entities, narrative=narrative)
    tools: list[ToolResult] = []
    rf = resolved_facts(ws, result.entities, result.project)
    if rf:
        tools.append(rf)
    for c in plan.calculations:
        c = dict(c)
        module = c.pop("module")
        tools.append(run_calc(ws, RunCalcArgs(module=module, params=c, project=result.project), run=run))
        wi = ws.profile.calc_modules.get(module, {}).get("what_if")
        if plan.route == "narrative" and wi and not set(wi) & set(c) and tools[-1].ok:
            # a narrative shows the declared what-if next to the official result, labelled by its basis
            alt = run_calc(ws, RunCalcArgs(module=module, params={**c, **wi}, project=result.project), run=run)
            if alt.ok:
                tools.append(alt)
    for c in plan.coverage:
        tools.append(completeness(ws, CompletenessArgs(**c)))
    if plan.route == "coverage" and not plan.coverage:
        for e in result.entities:   # deterministic fallback: every detected entity with a registered series
            r = completeness(ws, CompletenessArgs(entity=e))
            if r.ok:
                tools.append(r)
    return Gathered(result, plan, tools)


def answer_question(ws: Workspace, question: str, *, project: str | None = None, detect_project: bool = True,
                    top_k: int = 8, run: str = "interactive") -> Answer:
    from storyteller.chat.book import build_book
    from storyteller.chat.consistency import default_checker
    from storyteller.writer.claims import ClaimGuard

    g = gather(ws, question, project=project, detect_project=detect_project, top_k=top_k, run=run)
    book, resolver = build_book(ws, g.result.entities, g.result.project, g.runs)
    guard = ClaimGuard(ws.entity_index)
    ans = write_answer(ws.llm, question, g.result, ws.entity_index, ws.profile, ws.retriever.docs,
                       tool_results=g.tools, book=book, resolver=resolver,
                       checker=default_checker(ws.profile.root, guard.approved_texts()), guard=guard)
    ans.route = g.plan.route
    ans.tool_calls = [{"tool": t.tool, "ok": t.ok, "trace_ids": t.trace_ids, "sources": t.sources} for t in g.tools]
    if g.plan.error:
        ans.tool_calls.append({"tool": "planner", "ok": False, "error": g.plan.error})
    return ans
