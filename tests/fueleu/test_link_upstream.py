from __future__ import annotations

from decimal import Decimal

import pytest

from storyteller.calc.modules.fueleu import Trace


def traces() -> tuple[Trace, Trace]:
    up = Trace()
    a = up.record("doc.power_kw", "Rated power", Decimal(600), "kW", kind="input", source="Doc §1")
    up.record("doc.mass_t", "Fuel mass", a.value * 2, "t", deps=[a], formula="2 × P")
    down = Trace()
    m = down.record("in.mass_t", "Fuel mass", Decimal(1200), "t", kind="input")
    down.record("out.energy", "Energy", m.value * 41, "GJ", deps=[m])
    return up, down


def test_link_puts_upstream_first_and_wires_the_input() -> None:
    up, down = traces()
    merged = down.link_upstream(up, {"in.mass_t": "doc.mass_t"})
    assert list(merged.steps) == ["doc.power_kw", "doc.mass_t", "in.mass_t", "out.energy"]
    linked = merged["in.mass_t"]
    assert linked.depends_on == ("doc.mass_t",) and linked.inputs == {"doc.mass_t": Decimal(1200)}
    assert linked.formula == "= doc.mass_t" and "upstream" in linked.notes[-1]
    assert "doc.power_kw" in {s.id for s in merged.lineage("out.energy")}
    assert len(down) == 2 and down["in.mass_t"].depends_on == ()  # original untouched


def test_lineage_only_mode() -> None:
    up, down = traces()
    up.record("doc.unrelated", "Bore", Decimal(310), "mm", kind="input")
    merged = down.link_upstream(up, {"in.mass_t": "doc.mass_t"}, include="lineage")
    assert "doc.unrelated" not in merged


@pytest.mark.parametrize(
    "mutate, links, message",
    [
        (lambda up, down: down.record("in.other", "x", Decimal(1), "kg", kind="input"), {"in.other": "doc.mass_t"}, "Unit mismatch"),
        (lambda up, down: down.record("in.other", "x", Decimal(1), "t", kind="input"), {"in.other": "doc.mass_t"}, "Value mismatch"),
        (lambda up, down: None, {"out.energy": "doc.mass_t"}, "already calculated"),
        (lambda up, down: None, {"in.nope": "doc.mass_t"}, "not in this trace"),
        (lambda up, down: up.record("out.energy", "clash", Decimal(1), "GJ", kind="input"), {"in.mass_t": "doc.mass_t"}, "both traces"),
    ],
)
def test_link_errors(mutate, links, message: str) -> None:
    up, down = traces()
    mutate(up, down)
    with pytest.raises((ValueError, KeyError), match=message):
        down.link_upstream(up, links)
