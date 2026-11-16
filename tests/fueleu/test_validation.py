from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from conftest import make_input, single_fuel
from storyteller.calc.modules.fueleu import ReportingInput, default_table


def validate(data: dict) -> ReportingInput:
    return ReportingInput.model_validate(data, context={"table": default_table()})


def test_valid_input_passes(hfo_input) -> None:
    assert validate(hfo_input).year == 2025


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d.update(year=2024), "greater than or equal to 2025"),
        (lambda d: d["ship"].update(gross_tonnage="4000"), "5 000 GT"),
        (lambda d: d["ship"].update(imo="123"), "pattern"),
        (lambda d: d["consumption"][0].update(fuel_id="nope"), "unknown fuel_id"),
        (lambda d: d["consumption"][0].update(consumer_id="nope"), "unknown consumer_id"),
        (lambda d: d["consumption"][0].update(mass_t="-1"), "greater than or equal to 0"),
        (lambda d: d["fuels"][0].update(pathway="KEROSENE"), "Unknown Annex II pathway"),
        (lambda d: d["fuels"][0].update(certified={"wtt_gco2eq_per_mj": "1"}), "Art. 10(4)"),
        (lambda d: d["consumption"][0].update(certified_ttw={"cf_co2": "1"}), "Art. 10(5)"),
        (lambda d: d.update(rfnbo_subtarget_applies=True, rfnbo_price_difference_eur_per_t="1"), "from 2034"),
        (lambda d: d.update(unexpected_field=1), "Extra inputs"),
    ],
)
def test_invalid_inputs_are_rejected(hfo_input, mutate, message: str) -> None:
    mutate(hfo_input)
    with pytest.raises(ValidationError, match=re.escape(message)):
        validate(hfo_input)


def test_subtarget_requires_price_difference() -> None:
    data = single_fuel("HFO", year=2034, rfnbo_subtarget_applies=True)
    with pytest.raises(ValidationError, match="Pd"):
        validate(data)


def test_e_value_only_for_biofuels() -> None:
    data = make_input(
        [{"id": "eMeOH", "pathway": "E_METHANOL", "certified": {"e_value_gco2eq_per_mj": "1"}}],
        [{"fuel_id": "eMeOH", "consumer_id": "ME1", "mass_t": "1"}],
    )
    with pytest.raises(ValidationError, match="only meaningful for biofuels"):
        validate(data)
