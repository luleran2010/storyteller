from __future__ import annotations

import json
import re

import pytest

from conftest import single_fuel
from storyteller.calc.modules.fueleu import assess, settle
from storyteller.tracecalc.graph import from_object, load, main, subset, to_dot, to_html, to_mermaid


@pytest.fixture(scope="module")
def result():
    return assess(single_fuel("HFO"))


def test_subset_respects_depth(result) -> None:
    one = {s.id for s in subset(result.trace, "penalty.eur", 1)}
    assert one == {"penalty.eur", "penalty.vlsfo_equivalent_t", "constant.penalty_eur_per_t", "penalty.multiplier"}
    assert len(subset(result.trace, "penalty.eur")) == len(result.trace.lineage("penalty.eur"))
    assert len(subset(result.trace)) == len(result.trace)


def test_mermaid_has_every_node_and_edge(result) -> None:
    text = to_mermaid(result.trace, "penalty.eur", 2)
    nodes = subset(result.trace, "penalty.eur", 2)
    ids = {s.id for s in nodes}
    assert text.startswith("flowchart LR")
    assert len(re.findall(r'^\s+n_\w+\["', text, re.M)) == len(nodes)
    assert text.count("-->") == sum(1 for s in nodes for d in s.depends_on if d in ids)
    assert "562" not in text or "EUR" in text
    assert "Annex IV, Part B(a)" in text


def test_dot_is_well_formed(result) -> None:
    text = to_dot(result.trace, "ghg_intensity.actual", 1)
    assert text.startswith("digraph trace {") and text.rstrip().endswith("}")
    assert '"ghg_intensity.wtt" -> "ghg_intensity.actual";' in text
    assert text.count("[label=") == len(subset(result.trace, "ghg_intensity.actual", 1))


def test_html_embeds_all_steps_and_meta(result) -> None:
    page = to_html(result)
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", page, re.S).group(1).replace("<\\/", "</"))
    assert len(data["steps"]) == len(result.trace)
    assert data["root"] == "penalty.eur"
    assert data["headline"] == ["target.ghg_intensity", "ghg_intensity.actual", "compliance_balance.tco2eq", "penalty.eur"]
    assert data["meta"]["Ship"] == "MV Test (IMO 9876543)"
    assert page.startswith("<!doctype html>")
    assert "{{" not in page


def test_html_fragment_and_script_safety(result) -> None:
    trace = result.trace.model_copy(deep=True)
    trace.record("x.evil", "</script><b>label</b>", 1, "-", kind="input")
    page = to_html(trace, standalone=False)
    assert not page.startswith("<!doctype")
    assert page.count("</script>") == 1  # only the template's own closing tag
    assert "<\\/script><b>label<\\/b>" in page


def test_settlement_and_file_round_trip(tmp_path, result) -> None:
    s = settle(result, borrow="max")
    src = from_object(s)
    assert src.headline_ids == ["flex.adjusted_cb_gco2eq", "flex.final_cb_tco2eq", "flex.penalty_eur"]

    path = tmp_path / "result.json"
    path.write_text(result.model_dump_json(), encoding="utf-8")
    assert len(load(path).trace) == len(result.trace)
    trace_only = tmp_path / "trace.json"
    trace_only.write_text(result.trace.model_dump_json(), encoding="utf-8")
    assert load(trace_only).headline_ids == []

    out = tmp_path / "graph.html"
    main([str(path), "-o", str(out), "--title", "Test trace"])
    assert "<title>Test trace</title>" in out.read_text(encoding="utf-8")
    mm = tmp_path / "graph.mmd"
    main([str(path), "--format", "mermaid", "--depth", "1", "-o", str(mm)])
    assert mm.read_text(encoding="utf-8").startswith("flowchart LR")
