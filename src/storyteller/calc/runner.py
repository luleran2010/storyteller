"""Run calculation modules: bind inputs from facts, reuse stored traces, store new ones (plan 5.5)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from storyteller.calc.api import CalcError, ModuleResult, Sourced
from storyteller.calc.registry import get_module
from storyteller.entities.index import EntityIndex
from storyteller.facts.store import FactStore, ResolvedFact
from storyteller.profile import Profile
from storyteller.store.traces import TraceStore, value_hash
from storyteller.tracecalc import CalcStep, Qualifiers, Trace

ABSENT = "absent"


def _input_error(e: ValueError) -> str:
    """'year: must be 2025 or later (got 2023)' from a pydantic validation error; else the error's own text."""
    from pydantic import ValidationError

    if isinstance(e, ValidationError):
        parts = []
        for err in e.errors():
            where = ".".join(str(x) for x in err.get("loc", ()))
            got = f" (got {err['input']!r})" if not isinstance(err.get("input"), (dict, list)) else ""
            parts.append(f"{where}: {err['msg'][0].lower()}{err['msg'][1:]}{got}" if where else err["msg"])
        return "; ".join(parts)
    return str(e)


def _same_number(a: str, b: str) -> bool:
    try:
        return Decimal(a) == Decimal(b)
    except (ArithmeticError, ValueError):
        return False


def _plain(v: Any) -> str:
    """An input value as text, as the value hash sees it (Decimal exactly as stored, so '64.0' and '64' differ)."""
    if isinstance(v, (Decimal, str)):
        return str(v)[:2000]
    return json.dumps(v, default=str)[:2000]

@dataclass
class InputRow:
    """One input of a module as the binding resolves it now (a glob binding, such as a curve, is one row)."""

    name: str                       # module input name; foreach inputs as '<param>.<item>.<input>'
    binding: str                    # the fact key with any '|filter', as stored in calc_inputs
    status: str                     # found | missing | optional_missing
    optional: bool
    values: list[Sourced]           # the values found (several for a glob)


def _missing(optional: bool) -> str:
    return "optional_missing" if optional else "missing"


@dataclass
class CalcRun:
    trace_id: str
    module: str
    params: dict[str, Any]
    trace: Trace
    headline: dict[str, CalcStep]
    reused: bool
    project: str | None
    scenario: str

    def summary(self) -> str:
        parts = [f"{s.label} = {s.value:,.2f} {s.unit}" for s in self.headline.values()]
        return f"[{self.trace_id}] " + "; ".join(parts)


def parse_binding(template: str, values: dict[str, Any]) -> tuple[str, dict[str, str]]:
    key, _, filt = template.format(**values).partition("|")
    where = dict(kv.split("=", 1) for kv in filt.split(",") if kv) if filt else {}
    return key, where


def sourced(r: ResolvedFact, binding: str) -> Sourced:
    q = r.qualifiers
    return Sourced(key=binding, value=r.value, unit=r.unit, evidence=r.evidence, alternatives=r.alternatives,
                   basis=q.basis if "basis" in q.model_fields_set else "reported", method=q.method,
                   project=r.project)


class CalcRunner:
    def __init__(self, profile: Profile, facts: FactStore, traces: TraceStore, index: EntityIndex,
                 catalog: sqlite3.Connection | None = None):
        self.profile, self.facts, self.traces, self.index, self.catalog = profile, facts, traces, index, catalog

    # -- parameters ---------------------------------------------------------------------------------
    def normalise_params(self, module_id: str, params: dict[str, Any]) -> dict[str, Any]:
        spec = self.profile.calc_modules[module_id].get("params", {})
        out: dict[str, Any] = {}
        for name, p in spec.items():
            v = params.get(name, p.get("default"))
            if p.get("list"):
                if not v:
                    v = sorted(e.id for e in self.index.entities.values() if e.type == p["entity_type"])
                v = [self._entity(x, p["entity_type"], name) for x in (v if isinstance(v, list) else [v])]
            elif p.get("entity_type"):
                if v is None and p.get("default_from"):   # e.g. a vessel's engine type from the entity index
                    rel, of = p["default_from"]["relation"], p["default_from"]["of"]
                    v = next((tgt for src, r, tgt in sorted(self.index.relations) if src == out.get(of) and r == rel),
                             None)
                if v is None:
                    raise CalcError(f"parameter {name} ({p['entity_type']}) is required")
                v = self._entity(v, p["entity_type"], name)
            elif p.get("choices") and v not in p["choices"]:
                raise CalcError(f"parameter {name} must be one of {p['choices']}, not {v!r}")
            elif p.get("number"):
                v = Decimal(str(v))
            out[name] = v
        return out

    def _entity(self, v: str, etype: str, name: str) -> str:
        eid = v if v in self.index.entities else self.index.resolve(str(v))
        if not eid or self.index.entities[eid].type != etype:
            raise CalcError(f"{name}: {v!r} is not a known {etype}")
        return eid

    # -- binding --------------------------------------------------------------------------------------
    def bind(self, module_id: str, params: dict[str, Any], project: str | None = None
             ) -> tuple[dict[str, Any], list[tuple[str, Sourced]], list[str]]:
        """The module's inputs from the facts; raises CalcError naming every required input without a value. Also
        returns the inputs used and the optional inputs that had no value (recorded so a later fact makes the result
        stale)."""
        inputs, used, rows = self._resolve_inputs(module_id, params, project)
        missing = [r.binding for r in rows if r.status == "missing"]
        if missing:
            raise CalcError(f"{module_id}: no value found for {', '.join(missing)}")
        return inputs, used, [r.binding for r in rows if r.status == "optional_missing"]

    def check(self, module_id: str, params: dict[str, Any], project: str | None = None
              ) -> tuple[dict[str, Any], str | None, list[InputRow]]:
        """Which inputs a run would use and which have no value, without running: (normalised parameters, the
        parameter error if the parameters are not complete or valid yet, one row per input)."""
        try:
            params = self.normalise_params(module_id, params)
        except (CalcError, ArithmeticError, ValueError) as e:
            return params, str(e), []
        return params, None, self._resolve_inputs(module_id, params, project)[2]

    def _resolve_inputs(self, module_id: str, params: dict[str, Any], project: str | None
                        ) -> tuple[dict[str, Any], list[tuple[str, Sourced]], list[InputRow]]:
        cfg = self.profile.calc_modules[module_id]
        values = {**{k: (str(v) if not isinstance(v, list) else v) for k, v in params.items()},
                  "reporting_year": self.profile.reporting_year}
        prefer = self._fact_filter(cfg, params)

        def get(key: str, where: dict[str, str]):
            """With a fact filter (e.g. another methodology version), prefer facts that match it."""
            found = self.facts.get(key, {**where, **prefer}, project) if prefer else None
            return found or self.facts.get(key, where, project)
        used: list[tuple[str, Sourced]] = []
        rows: list[InputRow] = []

        def resolve(name: str, template: str, vals: dict, shown: str | None = None) -> Any:
            key, where = parse_binding(template, vals)
            binding = template.format(**vals)
            optional = any(_glob(name, o) for o in cfg.get("optional", []))
            if "*" in key:
                found = {}
                for k in self.facts.find_keys(key):
                    r = get(k, where)
                    if r is None:
                        continue
                    suffix = k.split("@", 1)[1] if "@*" in key else k.rsplit(".", 1)[1]
                    s = sourced(r, binding.replace(key, k))
                    found[_suffix_key(suffix) if "@*" in key else suffix] = s
                    used.append((s.key, s))
                rows.append(InputRow(shown or name, binding, "found" if found else _missing(optional),
                                     optional, list(found.values())))
                return found
            r = get(key, where)
            if r is None:
                rows.append(InputRow(shown or name, binding, _missing(optional), optional, []))
                return None
            s = sourced(r, binding)
            used.append((binding, s))
            rows.append(InputRow(shown or name, binding, "found", optional, [s]))
            return s

        inputs: dict[str, Any] = {n: resolve(n, t, values) for n, t in cfg.get("inputs", {}).items()}
        fe = cfg.get("foreach")
        if fe:
            items = params[fe["param"]]
            singular = fe["param"].rstrip("s")
            inputs[fe["param"]] = {
                item: {n: resolve(n, t, {**values, singular: item}, f"{fe['param']}.{item}.{n}")
                       for n, t in fe["inputs"].items()}
                for item in items
            }
        return inputs, used, rows

    @staticmethod
    def _fact_filter(cfg: dict, params: dict[str, Any]) -> dict[str, str]:
        out: dict[str, str] = {}
        for name, p in cfg.get("params", {}).items():
            if p.get("fact_filter") and str(params.get(name)) != str(p.get("default")):
                out.update({k: v.format(value=params[name]) for k, v in p["fact_filter"].items()})
        return out

    # -- run --------------------------------------------------------------------------------------------
    def run(self, module_id: str, params: dict[str, Any], *, project: str | None = None,
            scenario: str = "reported", run: str = "interactive") -> CalcRun:
        module = get_module(module_id)
        spec = module.spec
        params = self.normalise_params(module_id, params)
        wi = self.profile.calc_modules[module_id].get("what_if")
        if wi and all(str(params.get(k)) == str(v) for k, v in wi.items()):
            scenario = "what_if"     # the binding declares these parameter values hypothetical
        inputs, used, absent = self.bind(module_id, params, project)
        module_version = f"{spec.version}/{spec.reference_version}"
        inputs_hash = hashlib.sha256(json.dumps(
            [module_version, {k: str(v) for k, v in params.items()},
             sorted((k, str(s.value), s.unit or "", sorted(e.source for e in s.evidence)) for k, s in used)],
            sort_keys=True).encode()).hexdigest()
        trace_id = f"{module_id}:" + hashlib.sha256(
            f"{module_version}|{inputs_hash}|{project or ''}|{scenario}".encode()).hexdigest()[:12]

        row = self.traces.get_row(trace_id)
        if row is not None and row["status"] == "current":
            trace = self.traces.load(trace_id)
            headline = {k: trace[v["id"]] for k, v in json.loads(row["headline_json"]).items()}
            return CalcRun(trace_id, module_id, params, trace, headline, True, project, scenario)

        try:
            result: ModuleResult = module.compute(inputs, params)
        except CalcError:
            raise
        except ValueError as e:      # a module (or a library it uses) rejects the inputs: not possible, not a crash
            raise CalcError(_input_error(e)) from None
        cfg = self.profile.calc_modules[module_id]
        fmt = {**{k: str(v) for k, v in params.items()}, "reporting_year": self.profile.reporting_year}
        method = next((f"{module_id} {params[n]}" for n, p in cfg.get("params", {}).items()
                       if p.get("sets_method") and n in params), f"{module_id} {spec.reference_version}")
        q: dict[str, Any] = {"period": str(cfg.get("period", "{reporting_year}")).format(**fmt),
                             "method": method, "scope": spec.scope}
        if cfg.get("entity"):
            q["entity"] = cfg["entity"].format(**fmt)
        if project:
            q["project"] = project
        if scenario == "what_if":
            q["basis"] = "what_if"
        trace = result.trace.model_copy(update={"id": trace_id, "qualifiers": Qualifiers(**q)})
        headline = {k: trace[s.id] for k, s in result.headline.items()}
        self.traces.save(
            trace, module=module_id, module_version=module_version, inputs_hash=inputs_hash, headline=headline,
            params=params, scenario=scenario, project=project, run=run,
            inputs=[(k, s.project, s.evidence[0].source if s.evidence else "",
                     value_hash(s.value, s.unit, [e.source for e in s.evidence]), _plain(s.value), s.unit,
                     sorted({e.source for e in s.evidence})) for k, s in used]
                   + [(b, None, "", ABSENT) for b in absent],
        )
        self._derive_membership(trace, project)
        return CalcRun(trace_id, module_id, params, trace, headline, False, project, scenario)

    def changed_inputs(self, trace_id: str, label=None) -> list[dict]:
        """The inputs of a stored trace that resolve differently now: what the trace used, what the facts give now,
        and what differs (value, unit, sources, project; added: an optional input that had no value now has one;
        removed: no value any more; changed: the previous value was not recorded, for traces stored before inputs
        kept their value). ``label(fact_key) -> str`` names the input."""
        row = self.traces.get_row(trace_id)
        if row is None:
            raise KeyError(trace_id)
        project, out = row["project_id"], []
        steps = json.loads(self.traces.load(trace_id).to_json()).get("steps", {})

        def step_for(key: str, name: str, evidence: set[tuple[str, str]], sources: set[str], value: str | None
                     ) -> tuple[str, dict] | tuple[None, None]:
            """The trace step that used the input: an input step with the source and location the input has now,
            else with a source and the value it had when the trace ran, else (stored before inputs kept their value)
            the input steps from its source. Several candidates (one table row feeds several steps) are told apart
            by the step's id and label against the input's attribute and label; a tie is not guessed."""
            inputs = [(sid, st) for sid, st in steps.items() if st.get("kind") in ("input", "factor", "constant")]

            def srcs(st: dict) -> list[tuple[str, str]]:
                return [(e.get("source"), e.get("locator")) for e in st.get("evidence") or []]

            attr = key.split("|")[0].split("@")[0].rsplit(".", 1)[-1].lower()
            words = set(re.findall(r"[a-z]{4,}", f"{name} {attr}".lower()))

            def score(c: tuple[str, dict]) -> tuple[int, int]:
                sid, st = c
                label = set(re.findall(r"[a-z]{4,}", f"{st.get('label') or ''} {sid}".lower()))
                return (sid.rsplit(".", 1)[-1].split("@")[0].lower() == attr, len(words & label))

            for found in (
                    [(sid, st) for sid, st in inputs if any(x in evidence for x in srcs(st))],
                    [(sid, st) for sid, st in inputs if value is not None and str(st.get("value")) == value
                     and any(src in sources for src, _ in srcs(st))],
                    [(sid, st) for sid, st in inputs if value is None and any(src in sources for src, _ in srcs(st))]):
                if len(found) == 1:
                    return found[0]
                if found:
                    ranked = sorted(found, key=score, reverse=True)
                    if score(ranked[0]) > (0, 0) and (len(ranked) == 1 or score(ranked[0]) != score(ranked[1])):
                        return ranked[0]
                    return None, None
            return None, None

        for i in self.traces.inputs_of(trace_id):
            if self.current_hash(i["fact_key"], project) == i["value_hash"]:
                continue
            key, _, filt = i["fact_key"].partition("|")
            where = dict(kv.split("=", 1) for kv in filt.split(",") if kv) if filt else {}
            r = None if "*" in key else self.facts.get(key, where, project)
            now = None if r is None else {"value": _plain(r.value), "unit": r.unit, "project": r.project,
                                          "sources": sorted({e.source for e in r.evidence})}
            was_absent = i["value_hash"] == ABSENT
            sid, st = step_for(i["fact_key"], label(key) if label else key,
                               {(e.source, e.locator) for e in r.evidence} if r is not None else set(),
                               set(json.loads(i["sources_json"] or "[]")) | ({i["evidence_source"]} - {""}), i["value"])
            before = None if was_absent or i["value"] is None else {
                "value": i["value"], "unit": i["unit"], "project": i["fact_project_id"],
                "sources": json.loads(i["sources_json"] or "[]")}
            recorded = was_absent or i["value"] is not None
            if before is None and not was_absent and st is not None:
                # stored before inputs kept their value: the step that used it still shows what it was
                before = {"value": str(st.get("value")), "unit": st.get("unit"), "project": i["fact_project_id"],
                          "sources": sorted({e.get("source") for e in st.get("evidence") or []})}
                recorded = True
            if was_absent:
                what = "added"
            elif now is None and "*" not in key:
                what = "removed"
            elif before is None or now is None:
                what = "changed"
            else:
                what = next((k for k in ("value", "unit", "project", "sources") if before[k] != now[k]), "changed")
                if what == "value" and _same_number(before["value"], now["value"]):
                    what = "precision"      # the same number, stored with a different number of decimals
            out.append({"fact_key": i["fact_key"], "label": label(key) if label else key, "what": what,
                        "before": before, "before_recorded": recorded, "now": now, "step": sid,
                        "used": sid is not None})
        return out

    def current_hash(self, fact_key: str, project: str | None) -> str:
        """Hash of the value a binding resolves to now; ABSENT when there is none."""
        key, _, filt = fact_key.partition("|")
        where = dict(kv.split("=", 1) for kv in filt.split(",") if kv) if filt else {}
        if "*" in key:
            return ABSENT if not any(self.facts.get(k, where, project) for k in self.facts.find_keys(key)) else "present"
        r = self.facts.get(key, where, project)
        return value_hash(r.value, r.unit, [e.source for e in r.evidence]) if r else ABSENT

    def _derive_membership(self, trace: Trace, project: str | None) -> None:
        """A trace belongs to its scope project and to every project of the documents in its evidence."""
        if self.catalog is None or trace.id is None:
            return
        now = datetime.now(UTC).isoformat(timespec="seconds")
        rows: dict[str, str] = {}
        if project:
            rows[project] = "calculated in this project's scope"
        sources = {e.source for s in trace for e in s.evidence}
        for src in sorted(sources):
            for (pid,) in self.catalog.execute(
                    "SELECT project_id FROM project_members WHERE object_kind='document' AND object_id=? "
                    "AND origin NOT IN ('excluded','suggested')", (src,)):
                rows.setdefault(pid, f"evidence {src}")
        with self.catalog:
            for pid, reason in rows.items():
                excluded = self.catalog.execute(
                    "SELECT 1 FROM project_members WHERE project_id=? AND object_kind='trace' AND object_id=? "
                    "AND origin='excluded'", (pid, trace.id)).fetchone()
                if not excluded:
                    self.catalog.execute("INSERT OR REPLACE INTO project_members VALUES (?,?,?,?,?,?,?)",
                                         (pid, "trace", trace.id, "derived", reason, "system", now))


def _suffix_key(suffix: str) -> Decimal | str:
    """``@`` suffixes are curve points (numbers, e.g. load %) or group labels (e.g. an MRV scope)."""
    try:
        return Decimal(suffix)
    except ArithmeticError:
        return suffix


def _glob(name: str, pattern: str) -> bool:
    import fnmatch

    return fnmatch.fnmatchcase(name, pattern)
