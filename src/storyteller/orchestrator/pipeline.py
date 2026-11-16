"""Answer pipeline (plan 5.6): retrieve -> plan -> resolved facts + tools -> write -> post-check."""

from __future__ import annotations

from typing import TYPE_CHECKING

from storyteller.facts.extract import entity_of
from storyteller.facts.issues import issues_for
from storyteller.orchestrator.planner import make_plan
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
        frame = r.qualifiers.describe()
        line = f"- {key} = {_fmt(r.value, r.unit)} ({frame}; rule {r.rule}) from {srcs}"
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


def answer_question(ws: Workspace, question: str, *, project: str | None = None, detect_project: bool = True,
                    top_k: int = 8, run: str = "interactive") -> Answer:
    result = ws.retriever.search(question, top_k=top_k, project=project, detect_project=detect_project)
    plan = make_plan(ws, question, result.entities)
    tool_results: list[ToolResult] = []
    rf = resolved_facts(ws, result.entities, result.project)
    if rf:
        tool_results.append(rf)
    for c in plan.calculations:
        module = c.pop("module")
        tool_results.append(run_calc(ws, RunCalcArgs(module=module, params=c, project=result.project), run=run))
    for c in plan.coverage:
        tool_results.append(completeness(ws, CompletenessArgs(**c)))
    if plan.route == "coverage" and not plan.coverage:
        # deterministic fallback: check every detected entity that has a registered series
        for e in result.entities:
            r = completeness(ws, CompletenessArgs(entity=e))
            if r.ok:
                tool_results.append(r)
    ans = write_answer(ws.llm, question, result, ws.entity_index, ws.profile, ws.retriever.docs,
                       tool_results=tool_results)
    ans.route = plan.route
    ans.tool_calls = [{"tool": t.tool, "ok": t.ok, "trace_ids": t.trace_ids, "sources": t.sources}
                      for t in tool_results]
    if plan.error:
        ans.tool_calls.append({"tool": "planner", "ok": False, "error": plan.error})
    return ans
