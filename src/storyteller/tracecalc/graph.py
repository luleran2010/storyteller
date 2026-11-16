"""Draw a calculation trace as a graph.

Accepts a ``Trace``, a ``ComplianceResult`` / ``Settlement``, or the JSON any of them was saved to,
and renders:

- ``to_html``: a self-contained interactive explorer (no network access needed),
- ``to_mermaid``: Mermaid flowchart text (renders in GitHub, GitLab, many docs tools),
- ``to_dot``: Graphviz DOT text.

Command line::

    python -m storyteller.tracecalc.graph examples/output/w31df_scenario_B_2030.json -o trace.html
    python -m storyteller.tracecalc.graph result.json --format mermaid --root penalty.eur --depth 3
"""

from __future__ import annotations

import argparse
import html
import json
import re
from decimal import Decimal
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from storyteller.tracecalc.trace import CalcStep, Trace

TEMPLATE = "graph_template.html"

# Headline fields in display order; the last one is where the graph opens.
RESULT_HEADLINE = ("target", "ghg_intensity", "compliance_balance_t", "penalty_eur")  # ComplianceResult
SETTLEMENT_HEADLINE = ("adjusted_cb", "final_cb_t", "penalty_eur")  # Settlement


class GraphSource(BaseModel):
    """A trace plus the context needed to title and summarise it."""

    trace: Trace
    title: str = "Calculation trace"
    subtitle: str = ""
    meta: dict[str, str] = {}
    headline_ids: list[str] = []


# --- loading ---------------------------------------------------------------------------


def from_object(obj: Any) -> GraphSource:
    """Build a ``GraphSource`` from a Trace, a result model, or parsed JSON."""
    if isinstance(obj, Trace):
        return _from_trace(obj)
    if isinstance(obj, BaseModel):
        obj = json.loads(obj.model_dump_json())
    if not isinstance(obj, dict):
        raise TypeError(f"Cannot draw a trace from {type(obj).__name__}")
    if "steps" in obj and "trace" not in obj:
        return _from_trace(Trace.model_validate(obj))
    if "trace" not in obj:
        raise ValueError("JSON has neither 'trace' nor 'steps'")

    trace = Trace.model_validate(obj["trace"])
    fields = SETTLEMENT_HEADLINE if "final_cb" in obj else RESULT_HEADLINE
    headline = [obj[f]["id"] for f in fields if isinstance(obj.get(f), dict) and obj[f].get("id") in trace]
    meta: dict[str, str] = {}
    inp = obj.get("input") or {}
    ship = inp.get("ship") or {}
    if ship:
        meta["Ship"] = f"{ship.get('name', '')} (IMO {ship.get('imo', '')})".strip()
    year = inp.get("year") or obj.get("year")
    if year:
        meta["Reporting year"] = str(year)
    if obj.get("factor_table_id"):
        meta["Factor table"] = obj["factor_table_id"]
    if obj.get("pool_id"):
        meta["Pool"] = obj["pool_id"]
    sourced = sum(1 for s in trace if s.source)
    if sourced:
        meta["Steps with a source"] = str(sourced)
    title = f"{ship.get('name', 'Ship')} · {year}" if ship else "Calculation trace"
    return GraphSource(
        trace=trace, title=title, subtitle=obj.get("regulation", "Regulation (EU) 2023/1805 (FuelEU Maritime)"),
        meta=meta, headline_ids=headline,
    )


_QUALIFIER_LABELS = {"period": "Period", "method": "Method", "scope": "Scope", "basis": "Basis",
                     "entity": "Entity", "project": "Project"}


def _from_trace(trace: Trace) -> GraphSource:
    """A plain trace: title from its id, header meta from its trace-level qualifiers."""
    meta = {_QUALIFIER_LABELS[k]: str(v) for k, v in trace.qualifiers.compact().items()}
    if trace.id:
        meta["Trace id"] = trace.id
    cited = len({e.source for s in trace for e in s.evidence})
    if cited:
        meta["Sources cited"] = str(cited)
    return GraphSource(trace=trace, title=trace.id or "Calculation trace", meta=meta)


def load(path: str | Path) -> GraphSource:
    return from_object(json.loads(Path(path).read_text(encoding="utf-8")))


# --- subsetting ------------------------------------------------------------------------


def subset(trace: Trace, root: str | None = None, max_depth: int | None = None) -> list[CalcStep]:
    """Steps reachable from ``root`` within ``max_depth`` dependency hops (all steps if no root)."""
    if root is None:
        return list(trace)
    depth = {root: 0}
    frontier = [root]
    while frontier:
        nxt = []
        for sid in frontier:
            if max_depth is not None and depth[sid] >= max_depth:
                continue
            for dep in trace[sid].depends_on:
                if dep not in depth:
                    depth[dep] = depth[sid] + 1
                    nxt.append(dep)
        frontier = nxt
    return [s for s in trace if s.id in depth]


def _fmt(v: Decimal, unit: str = "") -> str:
    if abs(v) >= 10_000 or v == v.to_integral_value():
        num = f"{float(v):,.0f}"
    elif abs(v) >= 1:
        num = f"{float(v):,.4f}".rstrip("0").rstrip(".")
    else:
        num = f"{float(v):.4g}"
    return f"{num} {unit}" if unit and unit != "-" else num


# --- Mermaid / DOT -------------------------------------------------------------------------

_KIND_STYLE = {
    "input": ("#dbe8ff", "#1f5fcc"),
    "factor": ("#fbeacb", "#8a5a00"),
    "constant": ("#e6eaee", "#55616d"),
    "calculated": ("#d6eef4", "#0f6e8c"),
}


def _node_id(step_id: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", step_id)


def to_mermaid(trace: Trace, root: str | None = None, max_depth: int | None = None, direction: str = "LR") -> str:
    steps = subset(trace, root, max_depth)
    ids = {s.id for s in steps}
    lines = [f"flowchart {direction}"]
    for s in steps:
        label = f"{s.label}<br/><b>{_fmt(s.value, s.unit)}</b>"
        if s.legal_ref:
            label += f"<br/><i>{s.legal_ref}</i>"
        tag = _basis_tag(trace, s)
        if tag:
            label += f"<br/><i>{tag}</i>"
        label = label.replace('"', "#quot;")
        cls = "project" if tag == "project assumption" else s.kind
        lines.append(f'  {_node_id(s.id)}["{label}"]:::{cls}')
    for s in steps:
        for d in s.depends_on:
            if d in ids:
                lines.append(f"  {_node_id(d)} --> {_node_id(s.id)}")
    for kind, (fill, stroke) in _KIND_STYLE.items():
        lines.append(f"  classDef {kind} fill:{fill},stroke:{stroke},color:#14212b")
    lines.append("  classDef project fill:#dbe8ff,stroke:#1f5fcc,stroke-dasharray:4 3,color:#14212b")
    return "\n".join(lines) + "\n"


def _basis_tag(trace: Trace, step: CalcStep) -> str | None:
    """Short label for bases a reader must not miss in a static graph."""
    basis = trace.effective_qualifiers(step).basis
    return {"project_assumption": "project assumption", "what_if": "what-if"}.get(basis)


def to_dot(trace: Trace, root: str | None = None, max_depth: int | None = None) -> str:
    steps = subset(trace, root, max_depth)
    ids = {s.id for s in steps}

    def q(text: str) -> str:
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    lines = ["digraph trace {", "  rankdir=LR;", '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10];']
    for s in steps:
        fill, stroke = _KIND_STYLE[s.kind]
        tag = _basis_tag(trace, s)
        parts = [s.label, _fmt(s.value, s.unit)] + ([f"[{s.legal_ref}]"] if s.legal_ref else []) + ([tag] if tag else [])
        label = '"' + "\\n".join(x.replace("\\", "\\\\").replace('"', '\\"') for x in parts) + '"'
        style = ', style="rounded,filled,dashed"' if tag == "project assumption" else ""
        lines.append(f"  {q(s.id)} [label={label}, fillcolor={q(fill)}, color={q(stroke)}{style}];")
    for s in steps:
        for d in s.depends_on:
            if d in ids:
                lines.append(f"  {q(d)} -> {q(s.id)};")
    lines.append("}")
    return "\n".join(lines) + "\n"


# --- HTML ------------------------------------------------------------------------------------


def to_html(source: GraphSource | Trace | Any, *, root: str | None = None, standalone: bool = True) -> str:
    """Interactive explorer. ``standalone=False`` returns a fragment (no <html>/<body>) for embedding."""
    src = source if isinstance(source, GraphSource) else from_object(source)
    payload = {
        "title": src.title,
        "subtitle": src.subtitle,
        "meta": src.meta,
        "headline": src.headline_ids,
        "root": root or (src.headline_ids[-1] if src.headline_ids else list(src.trace.steps)[-1]),
        "steps": [
            {**json.loads(s.model_dump_json(exclude_none=True)), "q": src.trace.effective_qualifiers(s).compact()}
            for s in src.trace
        ],
    }
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    template = resources.files(__package__).joinpath(TEMPLATE).read_text(encoding="utf-8")
    page = template.replace("{{TITLE}}", html.escape(src.title)).replace("/*{{TRACE_DATA}}*/null", data)
    if standalone:
        page = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f"</head>\n<body>\n{page}\n</body>\n</html>\n"
        )
    return page


# --- CLI ---------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m storyteller.tracecalc.graph", description="Draw a saved trace as a graph")
    p.add_argument("json", help="ComplianceResult, Settlement or Trace JSON file")
    p.add_argument("-o", "--output", help="Output file (default: stdout)")
    p.add_argument("--format", choices=["html", "mermaid", "dot"], default="html")
    p.add_argument("--root", help="Step id to start from (default: the headline penalty)")
    p.add_argument("--depth", type=int, help="Max dependency hops from --root (mermaid/dot)")
    p.add_argument("--title", help="Override the page title (html)")
    p.add_argument("--fragment", action="store_true", help="HTML without <html>/<body> wrapper")
    a = p.parse_args(argv)

    src = load(a.json)
    if a.title:
        src = src.model_copy(update={"title": a.title})
    if a.format == "html":
        out = to_html(src, root=a.root, standalone=not a.fragment)
    else:
        root = a.root or (src.headline_ids[-1] if src.headline_ids else None)
        fn = to_mermaid if a.format == "mermaid" else to_dot
        out = fn(src.trace, root, a.depth)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        import sys

        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
