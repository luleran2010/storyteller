"""tracecalc (plan 5.1): evidence, alternatives, qualifiers, citations, JSON round trip, graph."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from storyteller.calc.modules.fueleu import assess
from storyteller.tracecalc.graph import to_html, to_mermaid
from storyteller.tracecalc.trace import Alternative, Evidence, Qualifiers, Trace

FAT = Evidence(source="rnd/FAT_report_W-38.md", locator="Table 2", status="current", doc_date=date(2025, 3, 4),
               quote="SFOC at 50% load: 182 g/kWh")
NOTE_V3 = Evidence(source="sustainability/methodology_note_cat11_v3.md", locator="Assumptions", status="current")
NOTE_V2 = Evidence(source="sustainability/archive/methodology_note_cat11_v2.md", status="superseded")


def cat11_trace(project: str | None = None, what_if: bool = False) -> Trace:
    q = {"period": "2025", "method": "cat11 v3", "scope": "cat11", "entity": "W-38"}
    if project:
        q["project"] = project
    if what_if:
        q["basis"] = "what_if"
    t = Trace(qualifiers=Qualifiers(**q))
    p = t.record("rated_mw", "Rated power", D("7.2"), "MW", kind="input", evidence=[FAT])
    hours = t.record(
        "hours", "Running hours per year", D(5200), "h/yr", kind="input", evidence=[NOTE_V3],
        alternatives=[Alternative(value=D(6000), unit="h/yr", evidence=NOTE_V2,
                                  reason="v2 methodology superseded by v3 (rule assumption.*: highest_version)")],
    )
    ef = t.record("ef_mgo", "Emission factor MGO", D("3.206"), "tCO2/t", kind="factor", evidence=[NOTE_V3])
    sfoc = t.record("sfoc", "SFOC at load", D(182), "g/kWh", kind="input", evidence=[FAT])
    fuel = t.record("fuel", "Fuel per year", p.value * 1000 * hours.value * sfoc.value / D(10) ** 6, "t",
                    formula="P*1000*H*SFOC/1e6", deps=[p, hours, sfoc])
    t.record("co2", "CO2 per year", fuel.value * ef.value, "tCO2e", formula="fuel*ef", deps=[fuel, ef],
             legal_ref="Methodology note v3, section Reporting boundary and calculation method")
    return t


def test_source_defaults_to_first_evidence() -> None:
    t = cat11_trace()
    assert t["rated_mw"].source == "rnd/FAT_report_W-38.md"
    t.record("x", "x", D(1), "-", kind="input", source="explicit", evidence=[FAT])
    assert t["x"].source == "explicit"


def test_qualifiers_inherit_and_derive_basis() -> None:
    t = cat11_trace()
    q = t.effective_qualifiers("co2")
    assert (q.period, q.method, q.scope, q.entity, q.basis, q.project) == ("2025", "cat11 v3", "cat11", "W-38",
                                                                          "calculated", None)
    assert t.effective_qualifiers("rated_mw").basis == "reported"
    assert t.effective_qualifiers("ef_mgo").basis == "default_factor"
    t.record("guess", "Unsourced input", D(1), "-", kind="input")
    assert t.effective_qualifiers("guess").basis == "assumption"


def test_step_override_changes_only_its_fields() -> None:
    t = cat11_trace(project="T1")
    t.record("hours_t1", "Customer running hours", D(4800), "h/yr", kind="input",
             evidence=[Evidence(source="sales/tenders/T1/request.md", status="current")],
             qualifiers=Qualifiers(basis="project_assumption"))
    q = t.effective_qualifiers("hours_t1")
    assert q.basis == "project_assumption" and q.project == "T1" and q.period == "2025"


def test_what_if_trace_marks_every_step() -> None:
    t = cat11_trace(what_if=True)
    assert {t.effective_qualifiers(s).basis for s in t} == {"what_if"}


def test_citations_follow_lineage_and_skip_alternatives() -> None:
    t = cat11_trace()
    assert [e.source for e in t.citations("co2")] == [FAT.source, NOTE_V3.source]  # deduped, evaluation order
    assert [e.source for e in t.citations("fuel")] == [FAT.source, NOTE_V3.source]
    assert NOTE_V2.source not in {e.source for e in t.citations("co2")}
    assert t.citations("rated_mw") == [FAT]


def test_json_round_trip_is_exact() -> None:
    t = cat11_trace(project="T1")
    t.id = "cat11_use_phase:3f9a1c0b7d2e"
    t.record("hours_t1", "h", D("4800.000"), "h/yr", kind="input", qualifiers=Qualifiers(basis="project_assumption"))
    back = Trace.from_json(t.to_json())
    assert back == t
    assert back["co2"].value == t["co2"].value and str(back["hours_t1"].value) == "4800.000"
    assert back["hours"].alternatives[0].evidence.status == "superseded"
    assert back["rated_mw"].evidence[0].doc_date == date(2025, 3, 4)
    # inheritance survives: the step override did not turn unset fields into explicit Nones
    assert back.effective_qualifiers("hours_t1").period == "2025"
    assert back.effective_qualifiers("hours_t1").basis == "project_assumption"


def test_fueleu_trace_round_trips() -> None:
    r = assess({"ship": {"imo": "9876543", "name": "MV Test", "gross_tonnage": "25000",
                         "consumer_units": [{"id": "ME1", "type": "ICE"}]}, "year": 2025,
                "fuels": [{"id": "HFO", "pathway": "HFO"}],
                "consumption": [{"fuel_id": "HFO", "consumer_id": "ME1", "mass_t": "10000"}]})
    back = Trace.from_json(r.trace.to_json())
    assert back == r.trace
    assert back.effective_qualifiers(r.penalty_eur.id).basis == "calculated"


def test_link_upstream_keeps_each_trace_frame() -> None:
    engine = Trace(qualifiers=Qualifiers(period="2025-03", method="FAT", entity="W-38"))
    engine.record("fat.sfoc50", "SFOC at 50% (FAT)", D(182), "g/kWh", kind="input", evidence=[FAT])
    vessel = Trace(id="fueleu:abc", qualifiers=Qualifiers(period="2025", scope="fueleu", entity="V05"))
    vessel.record("sfoc", "SFOC used", D(182), "g/kWh", kind="input")
    merged = vessel.link_upstream(engine, {"sfoc": "fat.sfoc50"})
    assert merged.id == "fueleu:abc"
    assert merged.effective_qualifiers("fat.sfoc50").entity == "W-38"
    assert merged.effective_qualifiers("fat.sfoc50").period == "2025-03"
    assert merged.effective_qualifiers("sfoc").entity == "V05"
    assert merged.effective_qualifiers("sfoc").basis == "reported"  # unsourced, but linked to reported data
    assert merged.citations("sfoc") == [FAT]
    # the upstream step does not inherit the downstream scope or project
    vessel_p = Trace(qualifiers=Qualifiers(period="2025", scope="fueleu", project="T1"))
    vessel_p.record("sfoc", "SFOC used", D(182), "g/kWh", kind="input")
    up = vessel_p.link_upstream(engine, {"sfoc": "fat.sfoc50"}).effective_qualifiers("fat.sfoc50")
    assert (up.scope, up.project, up.method) == (None, None, "FAT")
    # ... also when the upstream trace has no qualifiers at all
    bare = Trace()
    bare.record("m", "Measured", D(182), "g/kWh", kind="input", evidence=[FAT])
    up2 = vessel_p.link_upstream(bare, {"sfoc": "m"}).effective_qualifiers("m")
    assert (up2.project, up2.basis) == (None, "reported")


def test_link_upstream_under_what_if_trace_is_what_if() -> None:
    engine = Trace(qualifiers=Qualifiers(method="FAT"))
    engine.record("fat.sfoc50", "SFOC", D(182), "g/kWh", kind="input", evidence=[FAT])
    vessel = Trace(qualifiers=Qualifiers(basis="what_if"))
    vessel.record("sfoc", "SFOC used", D(182), "g/kWh", kind="input")
    merged = vessel.link_upstream(engine, {"sfoc": "fat.sfoc50"})
    assert {merged.effective_qualifiers(s).basis for s in merged} == {"what_if"}


def test_explain_shows_status_frame_and_rejected_values() -> None:
    text = cat11_trace().explain("co2", frame=True)
    assert "{source: rnd/FAT_report_W-38.md#Table 2 (current)}" in text
    assert "frame: period 2025, method cat11 v3, scope cat11, basis calculated, entity W-38" in text
    assert "rejected: 6000 h/yr from sustainability/archive/methodology_note_cat11_v2.md (superseded)" in text


def test_graph_carries_evidence_qualifiers_and_project_marks() -> None:
    t = cat11_trace(project="T1")
    t.record("hours_t1", "Customer running hours", D(4800), "h/yr", kind="input",
             qualifiers=Qualifiers(basis="project_assumption"))
    page = to_html(t)
    assert '"status": "superseded"' in page and '"basis": "project_assumption"' in page
    assert '"project": "T1"' in page and "Rejected alternatives" in page
    mm = to_mermaid(t)
    assert "project assumption" in mm and ":::project" in mm


@pytest.mark.parametrize("bad", [{"basis": "guess"}])
def test_qualifier_basis_is_validated(bad) -> None:
    with pytest.raises(ValueError):
        Qualifiers(**bad)
