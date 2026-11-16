"""Article 4(2): GHG intensity limit for the reporting period."""

from __future__ import annotations

from decimal import Decimal

from storyteller.tracecalc.trace import CalcStep, Trace

REFERENCE_VALUE = Decimal("91.16")  # gCO2eq/MJ

# (first year it applies, reduction in %)
REDUCTION_SCHEDULE: tuple[tuple[int, Decimal], ...] = (
    (2025, Decimal("2")),
    (2030, Decimal("6")),
    (2035, Decimal("14.5")),
    (2040, Decimal("31")),
    (2045, Decimal("62")),
    (2050, Decimal("80")),
)


def reduction_pct(year: int) -> Decimal:
    applicable = [pct for start, pct in REDUCTION_SCHEDULE if year >= start]
    if not applicable:
        raise ValueError(f"No GHG intensity limit applies before 2025 (got {year})")
    return applicable[-1]


def ghg_intensity_target(trace: Trace, year: int) -> CalcStep:
    ref = trace.record(
        "constant.reference_value",
        "Reference GHG intensity",
        REFERENCE_VALUE,
        "gCO2eq/MJ",
        kind="constant",
        legal_ref="Art. 4(2)",
    )
    pct = trace.record(
        "target.reduction_pct",
        f"Required reduction for {year}",
        reduction_pct(year),
        "%",
        kind="constant",
        legal_ref="Art. 4(2)",
    )
    return trace.record(
        "target.ghg_intensity",
        f"GHG intensity limit {year}",
        ref.value * (1 - pct.value / 100),
        "gCO2eq/MJ",
        formula="GHGIE_target = 91.16 × (1 - reduction / 100)",
        legal_ref="Art. 4(2)",
        deps=[ref, pct],
    )
