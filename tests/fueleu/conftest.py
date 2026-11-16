from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

D = Decimal


def make_input(
    fuels: list[dict[str, Any]],
    consumption: list[dict[str, Any]],
    *,
    year: int = 2025,
    consumers: list[dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    ship = extra.pop("ship", {})
    return {
        "ship": {
            "imo": "9876543",
            "name": "MV Test",
            "gross_tonnage": "25000",
            "consumer_units": consumers
            or [
                {"id": "ME1", "type": "ICE"},
                {"id": "ME_LNG", "type": "LNG_OTTO_MS"},
                {"id": "ME_LNG_D", "type": "LNG_DIESEL_SS"},
                {"id": "FC1", "type": "FUEL_CELL"},
                {"id": "BLR1", "type": "BOILER"},
            ],
            **ship,
        },
        "year": year,
        "fuels": fuels,
        "consumption": consumption,
        **extra,
    }


def single_fuel(pathway: str, consumer: str = "ME1", mass_t: str = "10000", **kw: Any) -> dict[str, Any]:
    return make_input(
        [{"id": pathway, "pathway": pathway}],
        [{"fuel_id": pathway, "consumer_id": consumer, "mass_t": mass_t}],
        **kw,
    )


@pytest.fixture
def hfo_input() -> dict[str, Any]:
    return single_fuel("HFO")
