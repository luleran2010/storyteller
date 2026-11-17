"""Calculation-module generator (plan section 6): formula language, generation, validation, extraction, G1/G3."""

from __future__ import annotations

import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from storyteller.codegen.build import build
from storyteller.codegen.extract import coverage, extract_spec
from storyteller.codegen.formula import FormulaError, check_dimensions, names, parse
from storyteller.codegen.generate import SpecIssue, generate
from storyteller.codegen.providers import LocalProvider
from storyteller.codegen.spec import CalcSpec, Quantity, Reference, WorkedExample, load_spec
from storyteller.llm import FakeLLM
from storyteller.settings import load_settings

FIX = Path(__file__).parent / "fixtures" / "codegen"
G1 = load_spec(FIX / "cat11_use_phase_gen.spec.yaml")
G3 = load_spec(FIX / "scope12_operations_gen.spec.yaml")


def test_formula_language() -> None:
    assert names("rated_power_mw * 1000 * avg_load_pct / 100") == ["rated_power_mw", "avg_load_pct"]
    assert names("when(fuel_type, 'dual', a, when(fuel_type, 'lng', 100, 0))") == ["fuel_type", "a"]
    for bad in ("__import__('os')", "a.b", "a if b else c", "open(x)", "when(x, 3, a, b)", "'text' * 2"):
        with pytest.raises(FormulaError):
            parse(bad)


def test_unit_check_catches_wrong_formulas() -> None:
    units = {"p": "MW", "h": "h/yr", "t": "yr", "ef": "tCO2/t", "fuel": "t", "share": "%"}
    assert check_dimensions("p * 1000 * h * t", units, "kWh") is None
    assert check_dimensions("fuel * ef", units, "tCO2e") is None
    assert "do not match" in check_dimensions("p * h", units, "kWh")           # forgot the lifetime
    assert "adds" in check_dimensions("fuel + p", units, "t")


@pytest.mark.parametrize("spec", [G1, G3], ids=["G1", "G3"])
def test_reviewed_specs_build_and_validate(spec: CalcSpec, tmp_path) -> None:
    r = build(spec, tmp_path)
    assert r.report.ok, r.report.failures()
    assert not r.generated.llm_bodies                      # every formula was translated deterministically
    names_of_checks = {c.name.split(" (")[0] for c in r.report.checks}
    assert {"import", "units", "structure", "worked examples", "properties"} <= names_of_checks


def test_validation_fails_on_a_wrong_spec(tmp_path) -> None:
    spec = G1.model_copy(deep=True)
    energy = next(q for q in spec.quantities if q.id == "energy")
    energy.formula = "rated_power_mw * 1000 * avg_load_pct / 100 * hours_per_year"   # lifetime forgotten
    r = build(spec, tmp_path)
    assert not r.report.ok
    failed = {c.name.split(" (")[0] for c in r.report.checks if not c.ok}
    assert {"units", "worked examples"} <= failed


def test_spec_issues_are_reported() -> None:
    spec = G1.model_copy(deep=True)
    spec.quantities.append(Quantity(id="x", label="x", unit="t", kind="calculated", formula="nonexistent * 2"))
    with pytest.raises(SpecIssue, match="unknown quantities"):
        generate(spec)


def test_untranslatable_formula_goes_to_the_model_and_is_validated(tmp_path) -> None:
    spec = CalcSpec(module="tiny_gen", name="tiny", reference=Reference(document="d", version="v1"), scope="x",
                    quantities=[Quantity(id="a", label="a", unit="t", kind="input"),
                                Quantity(id="b", label="b", unit="t", kind="calculated", formula="a if a else a",
                                         output=True)],
                    worked_examples=[WorkedExample(name="w", inputs={"a": 2}, expected={"b": D(4)})])
    with pytest.raises(FormulaError):
        generate(spec)                                      # no model: the formula cannot be translated
    provider = LocalProvider(FakeLLM(['s["a"].value * D("2")']))
    spec.quantities[1].formula = "a * 2"                    # keep the dimension check meaningful
    r = build(spec, tmp_path, provider)
    assert r.report.ok and not r.generated.llm_bodies       # translatable now: the model is not asked
    gen = generate(spec.model_copy(update={"quantities": [spec.quantities[0], spec.quantities[1].model_copy(
        update={"formula": "max(a, a) * 2"})]}), lambda s, q, d: 's["a"].value * D("2")')
    assert "max(" in gen.code


def test_extraction_rejects_unverifiable_quotes() -> None:
    doc = "# Note\n\n## Method\n\nScope 1 = (Natural Gas MWh x 0.202 tCO2/MWh) + (Test-bed Fuel MGO t x 3.206 tCO2/t)\n"
    reply = json.dumps({"quantities": [
        {"id": "ef_gas", "label": "Emission factor natural gas", "unit": "tCO2/MWh", "kind": "factor", "value": 0.202,
         "source_quote": "(Natural Gas MWh x 0.202 tCO2/MWh)"},
        {"id": "ef_coal", "label": "Coal factor", "unit": "tCO2/t", "kind": "factor", "value": 2.4,
         "source_quote": "Coal: 2.4 tCO2/t"}], "worked_examples": [], "open_questions": ["Which sites?"]})
    provider = LocalProvider(FakeLLM(['{"quantities": []}', reply]))
    spec = extract_spec(provider, doc, module="m", name="n", reference=Reference(document="note.md", version="v1"),
                        scope="scope12")
    assert [q.id for q in spec.quantities] == ["ef_gas"]
    assert any("ef_coal" in q and "not found verbatim" in q for q in spec.open_questions)
    assert "Which sites?" in spec.open_questions
    cov = coverage(spec, G3)
    assert "ef_natural_gas" in cov["found"] and cov["share"] < 1


# -- G1 / G3 on the corpus workspace (runner bindings), and against truth/ offline (plan 6.2) -----------------

SETTINGS = load_settings()
CORPUS = SETTINGS.workspace().corpus_path
TRUTH = CORPUS.parent / "truth" / "computed_totals.json"   # offline tests only, never at runtime
SEGMENTS = {"Merchant - Container": "container", "Cruise & Ferry": "cruise", "Energy - Baseload": "power_plant"}
corpus = pytest.mark.skipif(not CORPUS.exists(), reason="wartsilli-corpus not found")


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    from storyteller.workspace import Workspace

    s = SETTINGS.model_copy(deep=True)
    wid = s.default_workspace
    s.workspaces[wid] = s.workspaces[wid].model_copy(update={"data_dir": tmp_path_factory.mktemp("ws6")})
    w = Workspace(settings=s, llm=FakeLLM())
    w.ingest()
    return w


def _totals(ws, module: str, scenario: str) -> dict[str, D]:
    out: dict[str, D] = {}
    for row in ws.store.execute("SELECT * FROM deliveries"):
        r = ws.runner.run(module, {"product": row["product"], "segment": SEGMENTS[row["segment"]],
                                   "units": row["units_delivered_2025"], "scenario": scenario})
        out[row["product"]] = out.get(row["product"], D(0)) + r.headline["co2e_total"].value
    return out


@corpus
@pytest.mark.parametrize("scenario", ["baseline", "transition"])
def test_g1_generated_module_equals_hand_written(ws, scenario) -> None:
    """The generated cat11 module can replace the phase-3 one: identical results for every run."""
    for product in sorted({r["product"] for r in ws.store.execute("SELECT product FROM deliveries")}):
        for segment in ("container", "cruise", "power_plant"):
            hand = ws.runner.run("cat11_use_phase", {"product": product, "segment": segment, "scenario": scenario})
            gen = ws.runner.run("cat11_use_phase_gen", {"product": product, "segment": segment,
                                                        "scenario": scenario})
            assert gen.headline["co2e_total"].value == hand.headline["co2e_total"].value, (product, segment)
            cited = {e.source for e in gen.trace.citations("co2e_total")}
            assert "sustainability/methodology_note_cat11_v3.md" in cited


@corpus
@pytest.mark.skipif(not TRUTH.exists(), reason="truth/ not available")
@pytest.mark.parametrize("scenario", ["baseline", "transition"])
def test_g1_within_half_a_percent_of_truth(ws, scenario) -> None:
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))["category_11_tco2e"][f"v3_{scenario}"]
    got = _totals(ws, "cat11_use_phase_gen", scenario)
    for product, value in got.items():
        assert abs(value - truth[product]) <= D(truth[product]) * D("0.005"), (product, value, truth[product])
    assert abs(sum(got.values()) - truth["total"]) <= D(truth["total"]) * D("0.005")


@corpus
@pytest.mark.skipif(not TRUTH.exists(), reason="truth/ not available")
def test_g3_matches_truth_and_hand_written(ws) -> None:
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))["scope_1_2"]
    gen = ws.runner.run("scope12_operations_gen", {})
    hand = ws.runner.run("scope12_operations", {})
    for out in ("scope1_total", "scope2_total"):
        assert gen.headline[out].value == hand.headline[out].value
    for f in truth["by_factory"]:
        assert abs(gen.trace[f"{f['id']}.scope1"].value - f["scope1_tco2e"]) <= D("0.5")
        assert abs(gen.trace[f"{f['id']}.scope2"].value - f["scope2_location_tco2e"]) <= D("0.5")
    assert gen.trace.effective_qualifiers("scope1_total").scope == "scope1"


def test_generated_modules_are_registered_and_hidden_from_the_planner() -> None:
    from storyteller.calc.registry import all_modules
    from storyteller.profile import load_profile

    mods = all_modules()
    assert {"cat11_use_phase_gen", "scope12_operations_gen"} <= set(mods)
    profile = load_profile(SETTINGS.workspace().profile)
    assert profile.calc_modules["cat11_use_phase_gen"]["planner"] is False
