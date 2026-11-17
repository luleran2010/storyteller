"""Run calculation modules: bind inputs from facts, reuse stored traces, store new ones (plan 5.5)."""

from __future__ import annotations

import hashlib
import json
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
        cfg = self.profile.calc_modules[module_id]
        values = {**{k: (str(v) if not isinstance(v, list) else v) for k, v in params.items()},
                  "reporting_year": self.profile.reporting_year}
        prefer = self._fact_filter(cfg, params)

        def get(key: str, where: dict[str, str]):
            """With a fact filter (e.g. another methodology version), prefer facts that match it."""
            found = self.facts.get(key, {**where, **prefer}, project) if prefer else None
            return found or self.facts.get(key, where, project)
        used: list[tuple[str, Sourced]] = []
        missing: list[str] = []
        absent: list[str] = []           # optional inputs with no fact; recorded so a later fact makes results stale

        def resolve(name: str, template: str, vals: dict) -> Any:
            key, where = parse_binding(template, vals)
            binding = template.format(**vals)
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
                if not found:
                    optional = any(_glob(name, o) for o in cfg.get("optional", []))
                    (absent if optional else missing).append(binding)
                return found
            r = get(key, where)
            if r is None:
                optional = any(_glob(name, o) for o in cfg.get("optional", []))
                (absent if optional else missing).append(binding)
                return None
            s = sourced(r, binding)
            used.append((binding, s))
            return s

        inputs: dict[str, Any] = {n: resolve(n, t, values) for n, t in cfg.get("inputs", {}).items()}
        fe = cfg.get("foreach")
        if fe:
            items = params[fe["param"]]
            singular = fe["param"].rstrip("s")
            inputs[fe["param"]] = {
                item: {n: resolve(n, t, {**values, singular: item}) for n, t in fe["inputs"].items()}
                for item in items
            }
        if missing:
            raise CalcError(f"{module_id}: no value found for {', '.join(missing)}")
        return inputs, used, absent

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

        result: ModuleResult = module.compute(inputs, params)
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
                     value_hash(s.value, s.unit, [e.source for e in s.evidence])) for k, s in used]
                   + [(b, None, "", ABSENT) for b in absent],
        )
        self._derive_membership(trace, project)
        return CalcRun(trace_id, module_id, params, trace, headline, False, project, scenario)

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
