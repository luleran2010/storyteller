"""Route a question and plan tool calls (plan 5.6 steps 1-3) as one schema-constrained JSON answer.

The local 12B model is not reliable at native tool calling, so the plan's fallback is used: the
model returns a JSON plan whose enums come from the profile (module ids, products, segments, sites,
vessels with a time series), and code executes it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, create_model

from storyteller.llm import LLMError, chat_json
from storyteller.writer.answer import load_prompt

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

ROUTES = ("lookup", "reconcile", "calculate", "coverage", "claim_check", "narrative")
MAX_CALLS = 4


class PlanResult(BaseModel):
    route: str
    calculations: list[dict] = []
    coverage: list[dict] = []
    error: str | None = None


def _lit(values: list[str]):
    return Literal[tuple(values)] if values else str  # type: ignore[valid-type]


def plan_schema(ws: Workspace) -> type[BaseModel]:
    idx = ws.entity_index
    def by_type(t: str) -> list[str]:
        return sorted(e.id for e in idx.entities.values() if e.type == t)

    series_entities = sorted({r[0] for r in ws.store.execute("SELECT entity_id FROM completeness")})
    series_names = sorted({r[0] for r in ws.store.execute("SELECT series FROM completeness")})
    # one optional field per parameter name used by the planner's modules, typed from the profile
    fields: dict = {"module": (_lit(planner_modules(ws)), ...)}
    for mid in planner_modules(ws):
        for name, p in ws.profile.calc_modules[mid].get("params", {}).items():
            if name in fields:
                continue
            if p.get("entity_type"):
                lit = _lit(by_type(p["entity_type"]))
                fields[name] = ((list[lit] if p.get("list") else lit) | None, None)
            elif p.get("choices"):
                fields[name] = (_lit(list(p["choices"])) | None, None)
            elif p.get("number"):
                fields[name] = (int | None, None)
    calc = create_model("CalcRequest", **fields)
    cov = create_model("CoverageRequest", entity=(_lit(series_entities), ...),
                       series=(_lit(series_names) | None, None))
    return create_model("Plan", route=(Literal[ROUTES], ...), calculations=(list[calc], []),
                        coverage=(list[cov], []))



def _param_text(name: str, p: dict) -> str:
    """'year (number, default 2025)', 'slip_source (annex_ii/test_report, default annex_ii)', 'vessel (vessel)'."""
    kind = p.get("entity_type") or ("/".join(str(c) for c in p["choices"]) if p.get("choices") else "number")
    extra = f", default {p['default']}" if "default" in p else ", optional" if p.get("list") else ""
    return f"{name} ({kind}{extra})"

def describe_modules(ws: Workspace) -> str:
    from storyteller.calc.registry import get_module

    lines = []
    for mid, cfg in ((m, ws.profile.calc_modules[m]) for m in planner_modules(ws)):
        spec = get_module(mid).spec
        # the default is named: a model left to guess a year picks one the data (or the regulation) does not cover
        params = ", ".join(_param_text(k, v) for k, v in cfg.get("params", {}).items())
        lines.append(f"- {mid}: {spec.name}, per {spec.reference_document} ({spec.reference_version}). "
                     f"Parameters: {params}. Outputs: {', '.join(spec.outputs)}.")
    return "\n".join(lines)


def make_plan(ws: Workspace, question: str, entities: list[str], *, narrative: str | None = None) -> PlanResult:
    """``narrative``: the request is for a narrative text; the string says what the text should cover (template
    outline and guidance). The route is then narrative whatever the model answers, so its calculations apply."""
    idx = ws.entity_index
    ent_lines = "\n".join(f"- {e} ({idx.entities[e].type}): {idx.describe(e)}" for e in entities
                          if e in idx.entities) or "(none detected)"
    context = ""
    if narrative is not None:
        context = ("\nThis question is a request for a narrative text: use the route narrative. Add every calculation "
                   "whose result the text needs: figures a module above computes (for example emissions, fuel use, "
                   "balances or totals) are calculated, not looked up.\n" + (narrative.strip() + "\n" if narrative.strip()
                                                                                else ""))
    prompt = load_prompt("plan.md").substitute(
        company=ws.profile.company, modules=describe_modules(ws), entities=ent_lines, question=question,
        context=context,
    )
    try:
        plan = chat_json(ws.llm, [{"role": "user", "content": prompt}], plan_schema(ws))
    except LLMError as e:
        return PlanResult(route="lookup", error=str(e))
    data = plan.model_dump()
    route = "narrative" if narrative is not None else data["route"]
    # Code decides which parts of the plan apply: the model fills unused fields with plausible-looking
    # requests, so calculations run only for calculate/narrative and coverage checks only for coverage.
    calcs = [_named_only(ws, {k: v for k, v in c.items() if v is not None}, entities)
             for c in data["calculations"]] if route in ("calculate", "narrative") else []
    cov = data["coverage"] if route == "coverage" else []
    calcs = calcs[:MAX_CALLS]
    return PlanResult(route=route, calculations=calcs, coverage=cov[: MAX_CALLS - len(calcs)])


def _named_only(ws: Workspace, calc: dict, entities: list[str]) -> dict:
    """Keep entity parameters only if the question names them: a model-chosen subset of sites or a guessed
    product would silently change the calculation. Dropped list parameters fall back to their default (all);
    a dropped required parameter makes the run fail with a clear message instead of guessing."""
    spec = ws.profile.calc_modules.get(calc.get("module", ""), {}).get("params", {})
    out = dict(calc)
    for name, p in spec.items():
        if not p.get("entity_type") or name not in out:
            continue
        v = out[name]
        if isinstance(v, list):
            kept = [x for x in v if x in entities]
            if kept:
                out[name] = kept
            else:
                del out[name]
        elif v not in entities:
            del out[name]
    return out


def planner_modules(ws: Workspace) -> list[str]:
    """Modules the planner may choose (generated modules stay hidden until a reviewer sets planner: true)."""
    return sorted(m for m, cfg in ws.profile.calc_modules.items() if cfg.get("planner", True))
