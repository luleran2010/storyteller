"""Chat tools (plan 5.8): read-only wrappers over stored traces, facts, documents, coverage, claims and projects.

Ported from Kompass and generalised from "FuelEU result files" to everything the workspace knows. Every number
a tool returns is registered in the conversation's ``FactBook`` and comes with a short reference
(``"ref": "{{F3}}"``); the model writes the reference and code inserts the exact value, unit and marker. Tools
never compute; the only new values are changes between two traces (``compare_traces``), and those are
themselves checkable through their ``{{a>b::step}}`` markers. ``run_calc`` runs a registered calculation module
(rule 2: the module computes, never the model); its trace is stored like any other.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from storyteller.chat.facts import FactBook
from storyteller.chat.markers import MarkerError, WorkspaceResolver
from storyteller.tracecalc import CalcStep, Trace

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

MAX_LIST = 25


@dataclass
class ToolContext:
    ws: Workspace
    book: FactBook
    resolver: WorkspaceResolver
    project: str | None = None
    run: str = "chat"
    trace_ids: list[str] = field(default_factory=list)     # traces touched this turn (for the eval's "retrieved")
    sources: list[str] = field(default_factory=list)       # documents shown this turn


def plain(v: Decimal) -> str:
    return f"{v.normalize():f}" if isinstance(v, Decimal) else str(v)


def origin(trace: Trace, s: CalcStep) -> str:
    """Kind of number, from step kind, evidence status and basis (plan 5.8)."""
    q = trace.effective_qualifiers(s)
    if q.basis == "what_if":
        return "what-if"
    if q.project:
        return "project assumption"
    if s.kind == "constant":
        return "constant (regulation or methodology)"
    if s.kind == "factor":
        return "default factor"
    if s.kind == "calculated":
        return "calculated"
    if any(e.status in ("superseded", "expired") for e in s.evidence):
        return "outdated document"
    if s.evidence:
        return "current document"
    return "assumption"


def _ref(ctx: ToolContext, marker: str) -> str:
    return "{{" + ctx.book.add_marker(ctx.resolver, marker) + "}}"


def _step_ref(ctx: ToolContext, trace_id: str, step_id: str) -> str:
    return _ref(ctx, f"{{{{{trace_id}::{step_id}}}}}")


def step_card(ctx: ToolContext, trace_id: str, t: Trace, s: CalcStep, *, detail: bool = False) -> dict[str, Any]:
    card: dict[str, Any] = {"ref": _step_ref(ctx, trace_id, s.id), "step_id": s.id, "label": s.label,
                            "value": plain(s.value), "unit": s.unit, "origin": origin(t, s),
                            "frame": t.effective_qualifiers(s).describe()}
    if s.legal_ref:
        card["reference"] = s.legal_ref
    if s.notes and not detail:
        card["notes"] = [n[:200] for n in s.notes[:3]]
    if s.evidence:
        card["sources"] = [f"{e.label()} ({e.status})" for e in s.evidence[:3]]
        ctx.sources += [e.source for e in s.evidence]
    if detail:
        card["kind"] = s.kind
        if s.formula:
            card["formula"] = s.formula
        if s.notes:
            card["notes"] = list(s.notes)
        if s.alternatives:
            card["rejected_alternatives"] = [{"value": plain(a.value), "unit": a.unit, "source": a.evidence.label(),
                                              "status": a.evidence.status, "reason": a.reason}
                                             for a in s.alternatives]
        card["depends_on"] = [{"ref": _step_ref(ctx, trace_id, d), "step_id": d, "label": t[d].label}
                              for d in s.depends_on]
        card["used_by"] = [o.id for o in t if s.id in o.depends_on][:12]
    return card


def _load(ctx: ToolContext, trace_id: str) -> Trace:
    try:
        t = ctx.resolver._trace(trace_id)
    except MarkerError:
        raise ValueError(f"Unknown trace {trace_id!r}. Use list_traces to find trace ids.") from None
    if trace_id not in ctx.trace_ids:
        ctx.trace_ids.append(trace_id)
    return t  # type: ignore[return-value]


def _step(t: Trace, trace_id: str, step_id: str) -> CalcStep:
    if step_id not in t:
        raise ValueError(f"Unknown step {step_id!r} in {trace_id}. Use search_steps to find step ids.")
    return t[step_id]


# --- argument models ---------------------------------------------------------------------------------------------

class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListTracesArgs(_Args):
    module: str | None = Field(default=None, description="Calculation module id, e.g. cat11_use_phase")
    query: str | None = Field(default=None, description="Words to look for in the parameters, e.g. 'W-38' or 'V01'")


class TraceArgs(_Args):
    trace_id: str = Field(description="Trace id from list_traces or run_calc, e.g. 'cat11_use_phase:3f9a1c0b7d2e'")


class SearchStepsArgs(TraceArgs):
    query: str = Field(description="Words in step ids and labels, e.g. 'SFOC' or 'methane slip'")
    limit: int = Field(default=10, ge=1, le=30)


class StepArgs(TraceArgs):
    step_id: str = Field(description="Exact step id, e.g. 'emissions.tco2e'")


class ExplainArgs(StepArgs):
    max_depth: int = Field(default=3, ge=1, le=8, description="How many dependency levels to show")


class CompareArgs(_Args):
    trace_a: str = Field(description="Baseline trace id (the 'before')")
    trace_b: str = Field(description="Trace id compared against the baseline (the 'after')")
    step_ids: list[str] = Field(default_factory=list, description="Step ids; empty = the headline steps")


class SearchDocumentsArgs(_Args):
    query: str = Field(description="What to look for, in words")
    top_k: int = Field(default=5, ge=1, le=10)


class ReadDocumentArgs(_Args):
    path: str = Field(description="Document path, e.g. meetings/2025-11-26_fleet_data_review.txt")
    query: str | None = Field(default=None, description="Words to find the relevant part, e.g. 'telemetry engines'")


class GetFactArgs(_Args):
    key: str | None = Field(default=None, description="Exact fact key, e.g. product.W-38.rated_mw")
    entity: str | None = Field(default=None, description="Entity id or name, to list all its facts, e.g. W-38, S06, "
                                                         "Baltic Swift")
    query: str | None = Field(default=None, description="Words to search fact labels, e.g. 'container load' or "
                                                        "'emission factor MGO'")


class RunCalcArgs(_Args):
    module: str = Field(description="Calculation module id (see the list of modules)")
    params: dict[str, Any] = Field(default_factory=dict, description="Module parameters, e.g. {\"product\": \"W-38\"}")


class CompletenessArgs(_Args):
    entity: str = Field(description="Entity id, e.g. V20")
    series: str | None = Field(default=None, description="Series name, e.g. telemetry")


class ClaimArgs(_Args):
    query: str | None = Field(default=None, description="Words of the claim, or a claim id such as C02")


class ListProjectArgs(_Args):
    project_id: str | None = Field(default=None, description="Project id; empty = list the projects")
    kind: str | None = Field(default=None, description="Member kind: document, entity, trace, fact, issue, narrative")


# --- tools ---------------------------------------------------------------------------------------------------------

def list_traces(ctx: ToolContext, a: ListTracesArgs) -> dict[str, Any]:
    rows = ctx.ws.traces.list(module=a.module, status="current",
                              project=ctx.project if ctx.project else False)
    ids = set(ctx.ws.entity_index.find_mentions(a.query or ""))
    q = [] if ids else (a.query or "").lower().split()
    out = []
    for r in rows:
        params = json.loads(r["params_json"] or "{}")
        hay = f"{r['module']} {json.dumps(params)}".lower()
        if ids and not ids & set(_values(params)):
            continue
        if q and not all(w in hay for w in q):
            continue
        out.append({"trace_id": r["trace_id"], "module": r["module"], "params": params, "scenario": r["scenario"],
                    "project": r["project_id"], "period": r["period"]})
        if len(out) >= MAX_LIST:
            break
    return {"traces": out, "note": None if out else "No stored calculation matches; run_calc can compute one."}


def _values(params: dict) -> list[str]:
    return [str(x) for v in params.values() for x in (v if isinstance(v, list) else [v])]


def get_summary(ctx: ToolContext, a: TraceArgs) -> dict[str, Any]:
    t = _load(ctx, a.trace_id)
    row = ctx.ws.traces.get_row(a.trace_id)
    headline = json.loads(row["headline_json"]) if row else {}
    origins: dict[str, int] = {}
    for s in t:
        origins[origin(t, s)] = origins.get(origin(t, s), 0) + 1
    return {"trace_id": a.trace_id, "module": row["module"] if row else None, "status": row["status"] if row else None,
            "params": json.loads(row["params_json"]) if row else {}, "frame": t.qualifiers.describe(),
            "headline": [step_card(ctx, a.trace_id, t, t[h["id"]]) for h in headline.values() if h["id"] in t],
            "trace_size": {"steps": len(t), "by_origin": origins},
            "sources": sorted({e.source for s in t for e in s.evidence})[:12]}


def _tokens(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def search_steps(ctx: ToolContext, a: SearchStepsArgs) -> dict[str, Any]:
    t = _load(ctx, a.trace_id)
    q = _tokens(a.query)
    scored = []
    for i, s in enumerate(t):
        hay = f"{s.id} {s.label} {s.source or ''} {s.legal_ref or ''}".lower()
        toks = set(_tokens(hay))
        score = sum(3 if w in toks else 1 for w in q if w in hay) + (100 if a.query.strip().lower() == s.id.lower() else 0)
        if score:
            scored.append((score, s.kind == "calculated", i, s))
    scored.sort(key=lambda x: (-x[0], not x[1], -x[2]))
    hits = [step_card(ctx, a.trace_id, t, s) for *_, s in scored[: a.limit]]
    return {"trace_id": a.trace_id, "query": a.query, "matches": hits,
            "note": None if hits else "No match. Try other words, or get_summary for the headline steps."}


def get_step(ctx: ToolContext, a: StepArgs) -> dict[str, Any]:
    t = _load(ctx, a.trace_id)
    return {"trace_id": a.trace_id, **step_card(ctx, a.trace_id, t, _step(t, a.trace_id, a.step_id), detail=True)}


def explain_step(ctx: ToolContext, a: ExplainArgs) -> dict[str, Any]:
    t = _load(ctx, a.trace_id)
    _step(t, a.trace_id, a.step_id)
    lineage = t.lineage(a.step_id)
    by_origin: dict[str, list[dict[str, Any]]] = {}
    for s in lineage:
        if s.depends_on:
            continue
        item = {"ref": _step_ref(ctx, a.trace_id, s.id), "step_id": s.id, "label": s.label}
        if s.evidence:
            item["source"] = s.evidence[0].label()
            ctx.sources.append(s.evidence[0].source)
        if s.legal_ref:
            item["reference"] = s.legal_ref
        by_origin.setdefault(origin(t, s), []).append(item)
    return {"trace_id": a.trace_id, "step": step_card(ctx, a.trace_id, t, t[a.step_id]),
            "tree": t.explain(a.step_id, max_depth=a.max_depth), "lineage_size": len(lineage),
            "root_inputs_by_origin": {k: v[:15] for k, v in by_origin.items()}}


def compare_traces(ctx: ToolContext, a: CompareArgs) -> dict[str, Any]:
    ta, tb = _load(ctx, a.trace_a), _load(ctx, a.trace_b)
    ids = a.step_ids
    if not ids:
        row = ctx.ws.traces.get_row(a.trace_a)
        ids = [h["id"] for h in json.loads(row["headline_json"]).values()] if row else []
    rows = []
    for sid in ids:
        if sid not in ta or sid not in tb:
            rows.append({"step_id": sid, "error": f"step missing in {a.trace_a if sid not in ta else a.trace_b}"})
            continue
        row: dict[str, Any] = {"step_id": sid, "label": ta[sid].label, "unit": ta[sid].unit,
                               "value_a": plain(ta[sid].value), "ref_a": _step_ref(ctx, a.trace_a, sid),
                               "frame_a": ta.effective_qualifiers(sid).describe(),
                               "value_b": plain(tb[sid].value), "ref_b": _step_ref(ctx, a.trace_b, sid),
                               "frame_b": tb.effective_qualifiers(sid).describe(),
                               "ref_change": _ref(ctx, f"{{{{{a.trace_a}>{a.trace_b}::{sid}}}}}")}
        if ta[sid].value != 0:
            row["ref_change_pct"] = _ref(ctx, f"{{{{{a.trace_a}>{a.trace_b}::{sid}%}}}}")
        qa, qb = ta.effective_qualifiers(sid), tb.effective_qualifiers(sid)
        name_a, name_b = (qa.method or a.trace_a), (qb.method or a.trace_b)
        if tb[sid].value != ta[sid].value:   # direction in words, decided by code (rule 2)
            hi, lo = (name_b, name_a) if tb[sid].value > ta[sid].value else (name_a, name_b)
            row["reading"] = f"{lo} is lower than {hi}; {hi} is higher than {lo}"
        rows.append(row)
    return {"trace_a": a.trace_a, "trace_b": a.trace_b, "comparison": rows,
            "note": "change = b - a; relative change = (b - a) / |a| x 100. If the frames differ, say so."}


def search_documents(ctx: ToolContext, a: SearchDocumentsArgs) -> dict[str, Any]:
    res = ctx.ws.retriever.search(a.query, top_k=a.top_k * 3, project=ctx.project,
                                  detect_project=ctx.project is None)
    # identifiers in the query ("Q2", "2021", "v2") that appear in a document's path or title rank it first
    marks = {t for t in _tokens(a.query) if any(ch.isdigit() for ch in t) and len(t) >= 2}
    ranked = sorted(enumerate(res.hits), key=lambda x: (
        -sum(t in _tokens(f"{x[1].doc_id} {x[1].title or ''}") for t in marks), x[0]))
    hits, per_doc = [], {}
    for _, h in ranked:            # at most two passages per document, so more documents are seen
        if len(hits) >= a.top_k or per_doc.get(h.doc_id, 0) >= 2:
            continue
        per_doc[h.doc_id] = per_doc.get(h.doc_id, 0) + 1
        ctx.sources.append(h.doc_id)
        hits.append({"cite_as": f"[{h.doc_id}#{h.heading}]" if h.heading else f"[{h.doc_id}]", "title": h.title,
                     "type": h.doc_type_label, "status": h.status, "status_reason": h.status_reason or None,
                     "date": h.doc_date, "text": h.text[:1000]})
    return {"query": a.query, "entities": res.entities, "project": res.project, "hits": hits,
            "note": "Quote documents with their cite_as marker. Numbers from documents must still be written as fact "
                    "references when a get_fact or trace value exists; outdated documents may only be mentioned as "
                    "outdated."}


def read_document(ctx: ToolContext, a: ReadDocumentArgs) -> dict[str, Any]:
    path = a.path.strip().strip("[]").split("#")[0].replace("\\", "/")
    doc = ctx.ws.catalog.execute("SELECT id, title, doc_type, status, status_reason, doc_date FROM documents "
                                 "WHERE id=?", (path,)).fetchone()
    if doc is None:
        raise ValueError(f"Unknown document {path!r}. Use search_documents to find paths.")
    chunks = list(ctx.ws.catalog.execute("SELECT seq, heading, text FROM chunks WHERE doc_id=? ORDER BY seq", (path,)))
    words = [w for w in _tokens(a.query or "") if len(w) > 2]
    if words:
        chunks = sorted(chunks, key=lambda c: (-sum(w in c["text"].lower() for w in words), c["seq"]))
    passages, size = [], 0
    for c in chunks:
        if size > 3000:
            break
        passages.append({"cite_as": f"[{path}#{c['heading']}]" if c["heading"] else f"[{path}]", "text": c["text"]})
        size += len(c["text"])
    ctx.sources.append(path)
    return {"path": path, "title": doc["title"], "type": doc["doc_type"], "status": doc["status"],
            "status_reason": doc["status_reason"], "date": doc["doc_date"], "passages": passages,
            "note": None if doc["status"] == "current" else "Outdated document: mention only as outdated, never cite "
                                                             "its values as current."}


def _fact_entry(ctx: ToolContext, key: str) -> dict[str, Any] | None:
    from storyteller.facts.labels import fact_label

    r = ctx.ws.facts.get(key, project=ctx.project)
    if r is None:
        return None
    name = (lambda e: ctx.ws.entity_index.entities[e].name if e in ctx.ws.entity_index.entities else e)
    entry: dict[str, Any] = {"key": key, "label": fact_label(key, ctx.ws.profile.root, name),
                             "frame": r.qualifiers.describe(), "rule": r.rule}
    note = ctx.ws.profile.source_rules.get(r.rule, {}).get("note") if r.rule else None
    if note and (r.alternatives or r.conflicts):
        entry["rule_note"] = note
    ctx.sources += [e.source for e in r.evidence]
    if r.is_text:
        entry["text"] = r.value
    else:
        spec = f"{ctx.project}/{key}" if ctx.project and r.project else key
        entry["ref"] = _ref(ctx, f"{{{{fact:{spec}}}}}")
        entry["value"], entry["unit"] = plain(r.value), r.unit  # type: ignore[arg-type]
        if r.project:
            entry["project_assumption"] = r.project
        entry["rejected_alternatives"] = [
            {"ref": _ref(ctx, f"{{{{fact:{spec}~{i}}}}}"), "value": plain(alt.value), "unit": alt.unit,
             "source": alt.evidence.label(), "status": alt.evidence.status, "reason": alt.reason}
            for i, alt in enumerate(r.alternatives[:4], 1)]
    entry["sources"] = [f"{e.label()} ({e.status})" for e in r.evidence[:3]]
    return entry


def get_fact(ctx: ToolContext, a: GetFactArgs) -> dict[str, Any]:
    from storyteller.facts.extract import entity_of

    if a.key:
        e = _fact_entry(ctx, a.key)
        if e is None:
            raise ValueError(f"No fact {a.key!r}. Ask with entity= or query= to find facts.")
        return e
    if a.query and not a.entity:
        named = _entity(ctx, a.query)
        if named is None or len(a.query.split()) > 3:
            return _search_facts(ctx, a.query)
        a = GetFactArgs(entity=named)
    if not a.entity:
        raise ValueError("Give a fact key, an entity or a query.")
    idx = ctx.ws.entity_index
    eid = _entity(ctx, a.entity)
    if not eid:
        raise ValueError(f"Unknown entity {a.entity!r}.")
    keys = [k for k in ctx.ws.facts.find_keys() if entity_of(k) == eid]
    if ctx.project:
        keys += [k for k in ctx.ws.facts.project_keys(ctx.project) if entity_of(k) == eid and k not in keys]
    if a.query:
        words = _tokens(a.query)
        keys = [k for k in keys if any(w in k.lower() for w in words)] or keys
    facts = [e for e in (_fact_entry(ctx, k) for k in keys[:40]) if e]
    out: dict[str, Any] = {"entity": eid, "name": idx.entities[eid].name, "facts": facts}
    rel = [{"relation": r, "entity": t, "name": idx.entities[t].name if t in idx.entities else t}
           for s_, r, t in sorted(idx.relations) if s_ == eid]
    if rel:
        out["related"] = rel
        out["note_related"] = "Facts of a related entity (e.g. the engine type of a vessel): get_fact(entity=<id>)."
    from storyteller.store.structured import completeness_report

    cov = completeness_report(ctx.ws.store, eid)
    if cov:
        out["coverage"] = [{"series": c["series"], "period": c["period"], "months_present": c["present_count"],
                            "months_expected": c["expected"], "missing": c["missing"]} for c in cov]
    if not facts:
        out["note"] = "No facts recorded for this entity."
    return out


def _search_facts(ctx: ToolContext, query: str) -> dict[str, Any]:
    from storyteller.facts.labels import fact_label

    idx = ctx.ws.entity_index
    name = (lambda e: idx.entities[e].name if e in idx.entities else e)
    words = [w for w in _tokens(query) if len(w) > 2]
    scored = []
    for k in ctx.ws.facts.find_keys():
        hay = f"{k} {fact_label(k, ctx.ws.profile.root, name)}".lower()
        score = sum(w in hay for w in words)
        if score:
            scored.append((-score, k))
    keys = [k for _, k in sorted(scored)[:12]]
    facts = [e for e in (_fact_entry(ctx, k) for k in keys) if e]
    return {"query": query, "facts": facts, "note": None if facts else "No fact matches; try search_documents."}


def _entity(ctx: ToolContext, text: str) -> str | None:
    idx = ctx.ws.entity_index
    if text in idx.entities:
        return text
    found = idx.resolve(text) or next(iter(idx.find_mentions(text)), None)
    if found is None:   # "AK Oy" for "Supplier AK Oy": match on the words of entity names
        low = text.lower().strip()
        found = next((e.id for e in idx.entities.values() if low and low in e.name.lower()), None)
    return found


def run_calc(ctx: ToolContext, a: RunCalcArgs) -> dict[str, Any]:
    from storyteller.calc.api import CalcError

    if a.module not in ctx.ws.profile.calc_modules:
        raise ValueError(f"Unknown module {a.module!r}; known: {sorted(ctx.ws.profile.calc_modules)}")
    try:
        res = ctx.ws.runner.run(a.module, a.params, project=ctx.project, run=ctx.run)
    except CalcError as e:
        raise ValueError(f"Calculation not possible: {e}") from None
    if res.trace_id not in ctx.trace_ids:
        ctx.trace_ids.append(res.trace_id)
    t = res.trace
    return {"trace_id": res.trace_id, "module": a.module, "scenario": res.scenario, "reused": res.reused,
            "params": {k: (v if isinstance(v, list) else str(v)) for k, v in res.params.items()},
            "frame": t.qualifiers.describe(),
            "headline": [step_card(ctx, res.trace_id, t, s) for s in res.headline.values()],
            "note": "A what-if result is never a reported figure; label it as a what-if." if res.scenario == "what_if"
            else None}


def completeness(ctx: ToolContext, a: CompletenessArgs) -> dict[str, Any]:
    from storyteller.store.structured import completeness_report

    eid = _entity(ctx, a.entity) or a.entity
    reps = completeness_report(ctx.ws.store, eid, a.series)
    if not reps:
        raise ValueError(f"No time series is registered for {a.entity}.")
    ctx.sources += [r["source_file"] for r in reps]
    return {"entity": eid, "series": [{"series": r["series"], "period": r["period"], "source": r["source_file"],
                                        "months_present": r["present_count"], "months_expected": r["expected"],
                                        "missing": r["missing"]} for r in reps],
            "note": "Month counts are counts, not figures; they need no fact reference."}


def claim_status(ctx: ToolContext, a: ClaimArgs) -> dict[str, Any]:
    idx = ctx.ws.entity_index
    q = (a.query or "").lower()
    out = []
    for e in idx.entities.values():
        if e.type != "claim":
            continue
        attrs = getattr(e, "attrs", None) or {}
        hay = f"{e.id} {e.name} {json.dumps(attrs, default=str)}".lower()
        if q and q not in hay and not any(w in hay for w in _tokens(q) if len(w) > 3):
            continue
        out.append({"id": e.id, "text": e.name, **{k: v for k, v in attrs.items() if k in ("status", "basis", "reason")}})
    return {"claims": out[:MAX_LIST],
            "note": "Only approved claims may be used, worded as approved. Rejected or pending claims must not be stated."}


def list_project(ctx: ToolContext, a: ListProjectArgs) -> dict[str, Any]:
    from storyteller.projects.index import members

    if not a.project_id:
        rows = ctx.ws.catalog.execute("SELECT id, name, kind, status FROM projects ORDER BY id").fetchall()
        return {"projects": [dict(r) for r in rows]}
    rows = members(ctx.ws.catalog, a.project_id, a.kind)
    return {"project_id": a.project_id,
            "members": [{"kind": r["object_kind"], "id": r["object_id"], "origin": r["origin"], "reason": r["reason"]}
                        for r in rows[:60]],
            "total": len(rows)}


# --- registry -------------------------------------------------------------------------------------------------------

class Tool(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    description: str
    args: type[_Args]
    fn: Callable[[ToolContext, Any], dict[str, Any]]

    def schema(self) -> dict[str, Any]:
        s = self.args.model_json_schema()
        props = {k: {kk: vv for kk, vv in v.items() if kk != "title"} for k, v in s.get("properties", {}).items()}
        return {"name": self.name, "description": self.description,
                "input_schema": {"type": "object", "properties": props, "required": s.get("required", []),
                                 "additionalProperties": False}}


TOOLS: list[Tool] = [
    Tool(name="list_traces", args=ListTracesArgs, fn=list_traces,
         description="List stored calculations (traces) with their module, parameters, scenario and project. Use "
                     "it for calculated figures (lifetime emissions, Scope 1/2 totals, FuelEU balances and shares)."),
    Tool(name="get_summary", args=TraceArgs, fn=get_summary,
         description="Headline figures of one stored calculation with their fact references, frame and sources."),
    Tool(name="search_steps", args=SearchStepsArgs, fn=search_steps,
         description="Find steps in one calculation by words in their id, label, source or reference."),
    Tool(name="get_step", args=StepArgs, fn=get_step,
         description="One calculation step in full: value, formula, reference, sources, rejected alternatives, the "
                     "steps it depends on and the steps that use it."),
    Tool(name="explain_step", args=ExplainArgs, fn=explain_step,
         description="Where a number comes from: its dependency tree down to the documents, factors and assumptions."),
    Tool(name="compare_traces", args=CompareArgs, fn=compare_traces,
         description="Compare the same steps between two calculations (before/after, v2/v3, project/company, "
                     "official/what-if). Returns both values and the change with references; never subtract yourself."),
    Tool(name="search_documents", args=SearchDocumentsArgs, fn=search_documents,
         description="Search the document catalog (entity-aware). Returns passages with status (current, superseded, "
                     "expired) and a cite_as marker."),
    Tool(name="read_document", args=ReadDocumentArgs, fn=read_document,
         description="Read the relevant passages of one document (by path, optionally with words to look for), e.g. "
                     "meeting notes or a management update found with search_documents."),
    Tool(name="get_fact", args=GetFactArgs, fn=get_fact,
         description="Resolved facts read from documents and tables: by key, all facts of one entity (with related "
                     "entities and time-series coverage), or by words. Each has its source, the applied source rule "
                     "and rejected alternatives with reasons. The first tool for product, supplier, vessel and "
                     "assumption values."),
    Tool(name="run_calc", args=RunCalcArgs, fn=run_calc,
         description="Run a registered calculation module and store its trace. Use it for a figure no stored trace has."),
    Tool(name="completeness", args=CompletenessArgs, fn=completeness,
         description="Coverage of a time series (e.g. vessel telemetry): months present and missing."),
    Tool(name="claim_status", args=ClaimArgs, fn=claim_status,
         description="Look up sustainability claims in the claim register: approved, rejected or pending, with wording."),
    Tool(name="list_project", args=ListProjectArgs, fn=list_project,
         description="List projects, or the members of one project (documents, entities, traces, facts, issues)."),
]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tool_schemas() -> list[dict[str, Any]]:
    return [t.schema() for t in TOOLS]


def run_tool(ctx: ToolContext, name: str, raw_input: Any) -> tuple[str, bool]:
    """Execute a tool call. Returns (JSON text for the model, is_error)."""
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        return json.dumps({"error": f"Unknown tool {name!r}.", "available_tools": list(TOOLS_BY_NAME)}), True
    try:
        args = tool.args.model_validate(raw_input if isinstance(raw_input, dict) else {})
    except ValidationError as e:
        return json.dumps({"error": "Invalid arguments", "details": json.loads(e.json(include_url=False)),
                           "input_schema": tool.schema()["input_schema"]}), True
    try:
        return json.dumps(tool.fn(ctx, args), ensure_ascii=False, default=str), False
    except (KeyError, ValueError, MarkerError) as e:
        return json.dumps({"error": str(e).strip('"')}), True
