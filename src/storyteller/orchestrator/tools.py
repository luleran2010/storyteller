"""Read-only tools over the store, facts, calculations and projects (plan 5.5 table).

Each tool has a pydantic argument model (auto-converted to JSON schema for the planner and, in
phase 8, the chat agent) and returns a ``ToolResult``: text for the model, plus the evidence
sources and trace ids it used, so citations and the scoring output can be filled in by code.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from storyteller.calc.api import CalcError
from storyteller.projects.index import members
from storyteller.store.structured import completeness_report

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

SQL_ROW_LIMIT = 200


@dataclass
class ToolResult:
    tool: str
    text: str
    sources: list[str] = field(default_factory=list)
    trace_ids: list[str] = field(default_factory=list)
    ok: bool = True
    data: Any = None


class SqlQueryArgs(BaseModel):
    query: str = Field(description="One read-only SELECT on the structured store")


class TableInfoArgs(BaseModel):
    topic: str = Field(description="Entity id, document type or word to look for in table names and columns")


class CompletenessArgs(BaseModel):
    entity: str = Field(description="Canonical entity id, e.g. V20")
    series: str | None = Field(default=None, description="Series name, e.g. telemetry")


class GetFactArgs(BaseModel):
    key: str = Field(description="Fact key, e.g. assumption.container.load or product.W-38.rated_mw")


class RunCalcArgs(BaseModel):
    module: str
    params: dict[str, Any] = Field(default_factory=dict)
    project: str | None = None


class ListProjectArgs(BaseModel):
    project_id: str
    kind: str | None = None


def _readonly(path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def sql_query(ws: Workspace, args: SqlQueryArgs) -> ToolResult:
    q = args.query.strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", q) or ";" in q:
        return ToolResult("sql_query", "Only a single SELECT statement is allowed.", ok=False)
    allowed = {r[0] for r in ws.store.execute("SELECT name FROM store_tables")} | {"completeness", "store_tables",
                                                                                  "calc_results"}
    con = _readonly(ws.ws.store_db)

    def authorizer(action, arg1, arg2, *_):
        if action == sqlite3.SQLITE_READ and arg1 not in allowed:
            return sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    con.set_authorizer(authorizer)
    try:
        rows = con.execute(q).fetchmany(SQL_ROW_LIMIT + 1)
    except sqlite3.Error as e:
        return ToolResult("sql_query", f"SQL error: {e}", ok=False)
    finally:
        con.close()
    truncated = len(rows) > SQL_ROW_LIMIT
    rows = rows[:SQL_ROW_LIMIT]
    cols = rows[0].keys() if rows else []
    sources = sorted({r["source_file"] for r in rows if "source_file" in cols and r["source_file"]})
    lines = [" | ".join(cols)] + [" | ".join("" if v is None else str(v) for v in r) for r in rows]
    if truncated:
        lines.append(f"(first {SQL_ROW_LIMIT} rows)")
    if rows and "source_file" not in cols:
        lines.append("(no source_file column selected: add it to the SELECT to cite these rows)")
    return ToolResult("sql_query", "\n".join(lines), sources, data=[dict(r) for r in rows])


def table_info(ws: Workspace, args: TableInfoArgs) -> ToolResult:
    t = args.topic.lower()
    out = []
    for r in ws.store.execute("SELECT * FROM store_tables"):
        hay = " ".join([r["name"], r["doc_type"], r["columns_json"], r["source_files_json"]]).lower()
        if t in hay:
            out.append(f"{r['name']} ({r['layout']}, {r['row_count']} rows): columns {r['columns_json']}; "
                       f"units {r['units_json']}")
    return ToolResult("table_info", "\n".join(out) or f"No table matches {args.topic!r}.")


def completeness(ws: Workspace, args: CompletenessArgs) -> ToolResult:
    reps = completeness_report(ws.store, args.entity, args.series)
    if not reps:
        return ToolResult("completeness", f"No time series is registered for {args.entity}.", ok=False)
    lines, sources = [], []
    for r in reps:
        miss = ", ".join(r["missing"]) or "none"
        lines.append(f"{r['series']} for {args.entity} in {r['period']} [{r['source_file']}]: "
                     f"{r['present_count']} of {r['expected']} months present; missing: {miss}")
        sources.append(r["source_file"])
    return ToolResult("completeness", "\n".join(lines), sources, data=reps)


def get_fact(ws: Workspace, args: GetFactArgs) -> ToolResult:
    r = ws.facts.get(args.key)
    if r is None:
        return ToolResult("get_fact", f"No fact {args.key}.", ok=False)
    lines = [f"{r.short()} (rule {r.rule}; frame: {r.qualifiers.describe()})"]
    lines += [f"  source: {e.label()} ({e.status}): {e.quote}" for e in r.evidence]
    lines += [f"  rejected: {a.value} {a.unit} from {a.evidence.label()}: {a.reason}" for a in r.alternatives]
    return ToolResult("get_fact", "\n".join(lines), [e.source for e in r.evidence], data=r)


def run_calc(ws: Workspace, args: RunCalcArgs, run: str = "interactive") -> ToolResult:
    try:
        res = ws.runner.run(args.module, args.params, project=args.project, run=run)
    except CalcError as e:
        return ToolResult("run_calc", f"Calculation {args.module} not possible: {e}", ok=False)
    t = res.trace
    params = ", ".join(f"{k}={v if not isinstance(v, list) else 'all' if len(v) > 3 else v}"
                       for k, v in res.params.items())
    blocks = [f"Calculation [{res.trace_id}] module {args.module} ({params}); frame: {t.qualifiers.describe()}"]
    for step in res.headline.values():
        blocks.append(t.explain(step.id, max_depth=4))
    cites = []
    for step in res.headline.values():
        cites += [e for e in t.citations(step.id) if e not in cites]
    blocks.append("Sources: " + ", ".join(sorted({e.source for e in cites})))
    return ToolResult("run_calc", "\n".join(blocks), sorted({e.source for e in cites}), [res.trace_id], data=res)


def list_project(ws: Workspace, args: ListProjectArgs) -> ToolResult:
    from storyteller.projects.scope import derived_members

    if args.kind in ("fact", "issue", "claim"):
        found = derived_members(ws, args.project_id, args.kind)
        text = "\n".join(f"{args.kind} {m['id']} ({m['reason']})" for m in found)
        return ToolResult("list_project", text or f"Project {args.project_id} has no {args.kind}s.")
    rows = members(ws.catalog, args.project_id, args.kind)
    text = "\n".join(f"{r['object_kind']} {r['object_id']} ({r['origin']}: {r['reason']})" for r in rows)
    return ToolResult("list_project", text or f"Project {args.project_id} has no members.")


TOOLS = {
    "sql_query": (SqlQueryArgs, sql_query, "Read-only SELECT on the structured store (whitelisted tables)"),
    "table_info": (TableInfoArgs, table_info, "Which tables exist and what they contain"),
    "completeness": (CompletenessArgs, completeness, "Coverage report for a time series"),
    "get_fact": (GetFactArgs, get_fact, "Resolved fact with evidence, alternatives and qualifiers"),
    "run_calc": (RunCalcArgs, run_calc, "Run a calculation module; returns a stored trace"),
    "list_project": (ListProjectArgs, list_project, "Members of a project"),
}
