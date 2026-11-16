"""Answer pipeline (plan 5.6): retrieve -> plan -> run tools -> write -> post-check."""

from __future__ import annotations

from typing import TYPE_CHECKING

from storyteller.orchestrator.planner import make_plan
from storyteller.orchestrator.tools import CompletenessArgs, RunCalcArgs, ToolResult, completeness, run_calc
from storyteller.writer.answer import Answer, write_answer

if TYPE_CHECKING:
    from storyteller.workspace import Workspace


def answer_question(ws: Workspace, question: str, *, project: str | None = None, detect_project: bool = True,
                    top_k: int = 8, run: str = "interactive") -> Answer:
    result = ws.retriever.search(question, top_k=top_k, project=project, detect_project=detect_project)
    plan = make_plan(ws, question, result.entities)
    tool_results: list[ToolResult] = []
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
