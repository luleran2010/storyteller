"""Phase 3 unit tests without the corpus: extraction parsing, modules, resolution, read-only SQL."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from storyteller.calc.api import CalcError, Sourced
from storyteller.calc.modules.cat11_use_phase import Cat11UsePhase
from storyteller.calc.modules.scope12_operations import Scope12Operations
from storyteller.facts.extract import md_tables, parse_number
from storyteller.facts.store import attribute_type
from storyteller.store.structured import norm_col, parse_unit
from storyteller.tracecalc import Evidence
from storyteller.writer.answer import _matches_computed, cited_paths

NOTE = Evidence(source="sustainability/methodology_note_cat11_v3.md", status="current")
FAT = Evidence(source="rnd/FAT_report_W-38.md", status="current")


def s(key, value, unit, ev=NOTE, basis="reported") -> Sourced:
    """Numbers (also written as strings) become Decimals; other strings stay text values."""
    try:
        v = D(str(value))
    except ArithmeticError:
        v = value
    return Sourced(key=key, value=v, unit=unit, evidence=(ev,), basis=basis)


def w38_inputs(**over):
    base = {
        "rated_power_mw": s("product.W-38.rated_mw", "8.5", "MW", FAT),
        "fuel_type": s("product.W-38.fuel_type", "MGO", None),
        "sfoc_curve": {D(p): s(f"product.W-38.sfoc@{p}", v, "g/kWh", FAT)
                       for p, v in ((25, 209), (50, 195), (75, 188), (100, 189))},
        "avg_load_pct": s("assumption.container.load", 65, "%", basis="assumption"),
        "hours_per_year": s("assumption.container.hours", 6000, "h/yr", basis="assumption"),
        "lifetime_years": s("assumption.container.lifetime", 25, "yr", basis="assumption"),
        "ef_mgo": s("emission_factor.mgo", "3.206", "tCO2/t", basis="default_factor"),
    }
    return {**base, **over}


def test_cat11_w38_container_matches_hand_calculation() -> None:
    r = Cat11UsePhase().compute(w38_inputs(), {"product": "W-38", "segment": "container"})
    t = r.trace
    assert t["sfoc_at_load"].value == D("190.8")                       # 195 + (188-195) x 15/25
    assert set(t["sfoc_at_load"].depends_on) == {"sfoc@50", "sfoc@75", "avg_load"}
    assert t["energy"].value == D(828750000)
    assert r.headline["co2e_total"].value == D("506950.353")
    assert t.effective_qualifiers("avg_load").basis == "assumption"
    assert {e.source for e in t.citations("co2e_total")} == {NOTE.source, FAT.source}


def test_cat11_dual_fuel_adds_lng_and_methane() -> None:
    inputs = w38_inputs(fuel_type=s("f", "Dual-Fuel (MGO/LNG)", None), ef_lng=s("e", "2.75", "tCO2/t"),
                        lng_share=s("assumption.lng_share.baseline", 40, "%", basis="assumption"),
                        methane_slip=s("m", "3.0", "g CH4/kWh"), gwp_ch4=s("g", "29.8", "-"))
    t = Cat11UsePhase().compute(inputs, {"product": "X", "segment": "container", "scenario": "baseline"}).trace
    fuel = t["fuel"].value
    assert t["co2"].value == fuel * (D("0.6") * D("3.206") + D("0.4") * D("2.75"))
    assert t["ch4_co2e"].value == D(828750000) * D("0.4") * D("3.0") / D(10) ** 6 * D("29.8")
    with pytest.raises(CalcError, match="LNG share"):
        Cat11UsePhase().compute(w38_inputs(fuel_type=s("f", "Dual-Fuel (MGO/LNG)", None)),
                                {"product": "X", "segment": "container"})


def test_cat11_load_outside_curve_is_an_error() -> None:
    with pytest.raises(CalcError, match="outside the tested range"):
        Cat11UsePhase().compute(w38_inputs(avg_load_pct=s("l", 10, "%")), {"product": "W-38", "segment": "x"})


def test_scope12_reproduces_the_notes_gdansk_worked_example() -> None:
    """Independent check (plan 6.1): the worked example printed in the Scope 1/2 note."""
    sites = {"F3": {"natural_gas_mwh": s("g", 4100, "MWh"), "testbed_mgo_t": s("m", 650, "t"),
                    "electricity_mwh": s("e", 9600, "MWh"), "renewable_pct": s("r", 18, "%"),
                    "country": s("c", "PL", None)}}
    inputs = {"ef_natural_gas": s("x", "0.202", "tCO2/MWh"), "ef_mgo": s("y", "3.206", "tCO2/t"),
              "grid_factor": {"grid_PL": s("z", "0.66", "tCO2/MWh")}, "sites": sites}
    r = Scope12Operations().compute(inputs, {"sites": ["F3"]})
    assert round(r.headline["scope1_total"].value) == 2912     # note: 828 + 2,084 = 2,912
    assert round(r.headline["scope2_total"].value) == 5196     # note: 7,872 x 0.66 = 5,196
    sites["F3"]["country"] = s("c", "SE", None)
    with pytest.raises(CalcError, match="no grid factor for SE"):
        Scope12Operations().compute(inputs, {"sites": ["F3"]})


@pytest.mark.parametrize("cell, out", [
    ("8.5 MW", ("8.5", "MW")), ("41,000", ("41000", "")), ("W-14", ("14", "")),
    ("0.202 tCO2/MWh", ("0.202", "tCO2/MWh")), ("3.0 g CH4/kWh (W-32DF)", ("3.0", "g CH4/kWh")), ("N/A", None),
])
def test_parse_number(cell, out) -> None:
    assert parse_number(cell) == out


def test_md_tables_keep_heading_and_rows() -> None:
    text = "## Results\n\n| Load | SFC |\n| :--- | :--- |\n| **25%** | 209 g/kWh |\n| 50% | 195 |\n\nText."
    (t,) = md_tables(text)
    assert t.header == ["Load", "SFC"] and t.heading == "Results"
    assert [c for _, c, _ in t.rows] == [["25%", "209 g/kWh"], ["50%", "195"]]


def test_attribute_type_and_columns() -> None:
    assert attribute_type("supplier.S05.pcf") == "supplier.pcf"
    assert attribute_type("product.W-38.sfoc@50") == "product.sfoc"
    assert attribute_type("assumption.container.load") == "assumption.container.load"
    assert (norm_col("SFOC_g/kWh"), parse_unit("SFOC_g/kWh")) == ("sfoc_g_kwh", "g/kWh")
    assert (norm_col("AvgLoad_%"), parse_unit("AvgLoad_%")) == ("avgload_pct", "%")
    assert parse_unit("Qty (t)") == "t" and parse_unit("Spend EUR") == "EUR"


def test_citations_and_display_rounding() -> None:
    assert cited_paths("x [a/b.md, c/d.csv] y [trace:1] [e.xlsx#Sheet]") == ["a/b.md", "c/d.csv", "e.xlsx"]
    vals = [D("506950.353"), D("18593.62")]
    assert _matches_computed("506,950", vals) and _matches_computed("18,594", vals)
    assert _matches_computed("506,950.35", vals) and not _matches_computed("507,000", vals)


def test_outdated_documents_are_labelled_not_cited() -> None:
    from storyteller.writer.answer import label_outdated_citations

    meta = {"procurement/archive/EPD_summary_S31_2021.md": {"status": "expired"},
            "procurement/EPD_summary_S31.md": {"status": "current"}}
    text = "Use 1.73 [procurement/EPD_summary_S31.md]; the old EPD [procurement/archive/EPD_summary_S31_2021.md]."
    out = label_outdated_citations(text, meta)
    assert "[procurement/EPD_summary_S31.md]" in out
    assert "procurement/archive/EPD_summary_S31_2021.md" not in out
    assert "[outdated source: expired]" in out and "EPD_summary_S31_2021" not in out
