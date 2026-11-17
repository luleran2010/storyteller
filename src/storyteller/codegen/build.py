"""Generate -> validate -> (fix model-written bodies) -> register, plan 6.1 B-D."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from storyteller.codegen.formula import names
from storyteller.codegen.generate import Generated, SpecIssue, generate, test_file
from storyteller.codegen.providers import CodegenLLM
from storyteller.codegen.spec import CalcSpec, Quantity, dump_spec
from storyteller.codegen.validate import ValidationReport, validate
from storyteller.settings import REPO_ROOT
from storyteller.writer.answer import load_prompt

GENERATED_DIR = REPO_ROOT / "src" / "storyteller" / "calc" / "modules" / "generated"
MAX_ROUNDS = 5


@dataclass
class BuildResult:
    spec: CalcSpec
    generated: Generated
    report: ValidationReport
    rounds: int
    path: Path


def _deps_text(spec: CalcSpec, q: Quantity, deps: list[str]) -> str:
    out = []
    for d in deps:
        dq = spec.q(d)
        holder = "it" if dq.per else "s"
        expr = f'{holder}["{d}"]' if dq.structure == "text" else f'{holder}["{d}"].value'
        out.append(f"{expr}  # {dq.label} [{dq.unit}]")
    return "\n".join(out)


def llm_body_fn(provider: CodegenLLM):
    def body(spec: CalcSpec, q: Quantity, deps: list[str]) -> str:
        prompt = load_prompt("codegen_formula.md").substitute(
            entry=q.model_dump_json(exclude_none=True), deps=_deps_text(spec, q, deps))
        expr = provider.text(prompt).strip().strip("`")
        return re.sub(r"^python\s*", "", expr).strip()
    return body


def build(spec: CalcSpec, out_dir: Path, provider: CodegenLLM | None = None, reference=None,
          cross_inputs=None) -> BuildResult:
    """Generate the module into ``out_dir`` and validate it; model-written bodies get up to MAX_ROUNDS fixes."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{spec.module}.py"
    gen = generate(spec, llm_body_fn(provider) if provider else None)
    rounds = 1
    path.write_text(gen.code, encoding="utf-8")
    report = validate(spec, path, reference, cross_inputs)
    while not report.ok and gen.llm_bodies and provider and rounds < MAX_ROUNDS:
        rounds += 1
        fixed = dict(gen.llm_bodies)
        for qid, expr in gen.llm_bodies.items():
            q = spec.q(qid)
            answer = provider.text(load_prompt("codegen_fix.md").substitute(
                error="; ".join(report.failures()), entry=q.model_dump_json(exclude_none=True), code=expr,
                deps=_deps_text(spec, q, names(q.formula or ""))))
            if answer.startswith("SPEC_ISSUE"):
                raise SpecIssue(answer)
            fixed[qid] = answer.strip().strip("`")
        gen = generate(spec, lambda s, q, d, f=fixed: f[q.id])
        path.write_text(gen.code, encoding="utf-8")
        report = validate(spec, path, reference, cross_inputs)
    return BuildResult(spec, gen, report, rounds, path)


def register(result: BuildResult, profile_dir: Path, generated_dir: Path = GENERATED_DIR,
             tests_dir: Path | None = None) -> list[Path]:
    """Plan 6.1 D: module, reviewed spec and validation report next to each other; binding into calc_modules.yaml."""
    if not result.report.ok:
        raise SpecIssue("only a validated module can be registered: " + "; ".join(result.report.failures()))
    spec = result.spec
    generated_dir.mkdir(parents=True, exist_ok=True)
    (generated_dir / "__init__.py").touch()
    written = []
    target = generated_dir / f"{spec.module}.py"
    target.write_text(result.generated.code, encoding="utf-8")
    dump_spec(spec, generated_dir / f"{spec.module}.spec.yaml")
    (generated_dir / f"{spec.module}.VALIDATION.md").write_text(result.report.markdown(), encoding="utf-8")
    written += [target, generated_dir / f"{spec.module}.spec.yaml", generated_dir / f"{spec.module}.VALIDATION.md"]
    if tests_dir is not None:
        tests_dir.mkdir(parents=True, exist_ok=True)
        tf = tests_dir / f"test_{spec.module}.py"
        tf.write_text(test_file(spec, f"storyteller.calc.modules.generated.{spec.module}"), encoding="utf-8")
        written.append(tf)
    binding = binding_entry(spec)
    cfg_path = profile_dir / "calc_modules.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    if spec.module not in cfg:
        block = yaml.safe_dump({spec.module: binding}, sort_keys=False, allow_unicode=True, width=110)
        with cfg_path.open("a", encoding="utf-8") as f:
            f.write(f"\n# generated module, registered by storyteller.codegen (reviewed spec: {spec.module}.spec.yaml)\n")
            f.write(block)
        written.append(cfg_path)
    return written


def binding_entry(spec: CalcSpec) -> dict:
    """calc_modules.yaml entry from the spec's bindings (per-item quantities go under foreach)."""
    # planner: false until a reviewer lets the planner use it (e.g. to replace a hand-written module)
    entry: dict = {"params": spec.params, "period": "{reporting_year}", "planner": False}
    entity_param = next((p for p, v in spec.params.items() if v.get("entity_type") and not v.get("list")), None)
    if entity_param:
        entry["entity"] = "{" + entity_param + "}"
    inputs = {q.id: q.binding for q in spec.quantities if q.binding and not q.per}
    entry["inputs"] = inputs
    optional = [q.id for q in spec.quantities if q.optional and q.binding]
    if optional:
        entry["optional"] = optional
    per = [q for q in spec.quantities if q.binding and q.per]
    if per:
        param = spec.items[per[0].per]  # type: ignore[index]
        entry["foreach"] = {"param": param, "inputs": {q.id: q.binding for q in per}}
    return entry
