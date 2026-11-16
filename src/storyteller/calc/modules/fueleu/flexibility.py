"""Article 20 (banking and borrowing) and the final penalty after flexibility (Art. 23).

Order of operations for one ship and one reporting period:

1. verified compliance balance (``assess``, Art. 16(4) / Annex IV)
2. + surplus banked in the previous period, - 1.1 × advance surplus borrowed in the previous period
3. pooling, if the ship is in a pool (Art. 21): the balance is replaced by its pool allocation
4. borrowing (deficit only, not in a pool) or banking (surplus only)
5. FuelEU penalty on the final balance (Annex IV, Part B; Art. 23(2))

``settle`` returns a ``CarryForward`` to feed into the next period's ``settle`` call.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from storyteller.calc.modules.fueleu.assess import ComplianceResult
from storyteller.calc.modules.fueleu.pooling import PooledResult
from storyteller.tracecalc.trace import CalcStep, Trace

BORROW_REPAYMENT_FACTOR = Decimal("1.1")  # Art. 20(2)
BORROW_LIMIT_SHARE = Decimal("0.02")  # Art. 20(2)(a)
NO_PORT_CALL_FACTOR = Decimal("1.1")  # Art. 20(4)
ZERO = Decimal(0)


class FlexibilityError(ValueError):
    """A banking, borrowing or pooling choice that Articles 20-21 do not allow."""


class CarryForward(BaseModel):
    """What one period hands to the next for the same ship."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ship_imo: str = Field(pattern=r"^\d{7}$")
    from_year: int
    banked_gco2eq: Decimal = Field(default=ZERO, ge=0, description="Surplus banked to the next period (Art. 20(1))")
    borrowed_gco2eq: Decimal = Field(default=ZERO, ge=0, description="Advance surplus borrowed from the next period (Art. 20(2))")
    penalty_avoided_by_borrowing_eur: Decimal = Field(
        default=ZERO, ge=0, description="Penalty avoided by borrowing; basis for Art. 20(4)"
    )
    penalised: bool = False
    consecutive_penalised_periods: int = Field(default=0, ge=0, description="n in Art. 23(2) up to and including from_year")

    @property
    def next_consecutive_deficit_periods(self) -> int:
        """Value for ``ReportingInput.consecutive_deficit_periods`` next year, if that year is penalised too."""
        return self.consecutive_penalised_periods + 1


class Settlement(BaseModel):
    """Final position of one ship for one period after Articles 20 and 21."""

    model_config = ConfigDict(frozen=True)

    ship_imo: str
    year: int
    pool_id: str | None
    verified_cb: CalcStep
    adjusted_cb: CalcStep
    cb_after_pool: CalcStep
    borrowed: CalcStep
    banked: CalcStep
    final_cb: CalcStep
    final_cb_t: CalcStep
    penalty_eur: CalcStep
    carry_forward: CarryForward
    trace: Trace

    @property
    def compliant(self) -> bool:
        """No deficit after flexibility: a document of compliance can be issued without a penalty (Art. 22(1))."""
        return self.final_cb.value >= 0

    def explain(self, step_id: str | None = None, max_depth: int | None = None) -> str:
        return self.trace.explain(step_id or self.penalty_eur.id, max_depth=max_depth)

    def summary(self, places: int = 2) -> dict:
        q = Decimal(1).scaleb(-places)
        t = Decimal(1_000_000)

        def tonnes(s: CalcStep) -> str:
            return str((s.value / t).quantize(q))

        return {
            "ship_imo": self.ship_imo,
            "year": self.year,
            "pool_id": self.pool_id,
            "compliant": self.compliant,
            "verified_cb_tco2eq": tonnes(self.verified_cb),
            "adjusted_cb_tco2eq": tonnes(self.adjusted_cb),
            "cb_after_pool_tco2eq": tonnes(self.cb_after_pool),
            "borrowed_tco2eq": tonnes(self.borrowed),
            "banked_tco2eq": tonnes(self.banked),
            "final_cb_tco2eq": tonnes(self.final_cb),
            "penalty_eur": str(self.penalty_eur.value.quantize(q)),
        }


# --- helpers ---------------------------------------------------------------------


def _check_previous(result: ComplianceResult, previous: CarryForward | None) -> None:
    if previous is None:
        return
    imo, year = result.input.ship.imo, result.input.year
    if previous.ship_imo != imo:
        raise FlexibilityError(f"Carry-forward is for ship {previous.ship_imo}, result is for {imo}")
    if previous.from_year != year - 1:
        raise FlexibilityError(f"Carry-forward is from {previous.from_year}; expected {year - 1} for reporting year {year}")


def adjusted_balance_value(result: ComplianceResult, previous: CarryForward | None) -> Decimal:
    """Step 2 as a plain number (used to build pool members)."""
    _check_previous(result, previous)
    cb = result.compliance_balance.value
    if previous:
        cb += previous.banked_gco2eq - BORROW_REPAYMENT_FACTOR * previous.borrowed_gco2eq
    return cb


def _penalty_value(cb: Decimal, actual: Decimal, multiplier: Decimal, vlsfo: Decimal, price: Decimal) -> Decimal:
    return abs(cb) / (actual * vlsfo) * price * multiplier if cb < 0 else ZERO


# --- main entry point --------------------------------------------------------------


def settle(
    result: ComplianceResult,
    previous: CarryForward | None = None,
    *,
    pool: PooledResult | None = None,
    bank: Decimal | Literal["all"] = "all",
    borrow: Decimal | Literal["max"] | None = None,
) -> Settlement:
    """Apply carry-in, pooling, borrowing and banking, then compute the final penalty.

    ``bank``: amount of surplus to bank (default: all of it). Surplus that is not banked is lost.
    ``borrow``: amount of advance surplus to borrow, ``"max"`` for as much as allowed, or ``None``.
    """
    _check_previous(result, previous)
    imo, year = result.input.ship.imo, result.input.year
    trace = result.trace.model_copy(deep=True)
    cb = trace[result.compliance_balance.id]

    # 2. carry-in from the previous period
    banked_in = trace.record(
        "flex.banked_in_gco2eq", "Surplus banked from the previous period", previous.banked_gco2eq if previous else ZERO,
        "gCO2eq", kind="input", legal_ref="Art. 20(1)",
    )
    borrowed_in = trace.record(
        "flex.borrowed_in_gco2eq", "Advance surplus borrowed in the previous period",
        previous.borrowed_gco2eq if previous else ZERO, "gCO2eq", kind="input", legal_ref="Art. 20(2)",
    )
    repay = trace.record(
        "constant.borrow_repayment_factor", "Borrowing repayment factor", BORROW_REPAYMENT_FACTOR, "-",
        kind="constant", legal_ref="Art. 20(2)",
    )
    adjusted = trace.record(
        "flex.adjusted_cb_gco2eq", "Adjusted compliance balance", cb.value + banked_in.value - repay.value * borrowed_in.value,
        "gCO2eq", formula="CB_verified + banked_in - 1.1 × borrowed_in", legal_ref="Art. 20(1)-(2)",
        deps=[cb, banked_in, repay, borrowed_in],
    )

    # 3. pooling
    if pool is not None:
        if pool.pool.year != year:
            raise FlexibilityError(f"Pool {pool.pool.id} is for {pool.pool.year}, result is for {year}")
        member = next((m for m in pool.pool.members if m.ship_imo == imo), None)
        if member is None:
            raise FlexibilityError(f"Ship {imo} is not a member of pool {pool.pool.id}")
        if abs(member.adjusted_cb_gco2eq - adjusted.value) > Decimal(1):
            raise FlexibilityError(
                f"Pool {pool.pool.id} lists {member.adjusted_cb_gco2eq} gCO2eq for {imo}, but the adjusted balance is "
                f"{adjusted.value} gCO2eq"
            )
        alloc = trace.record(
            "flex.pool_allocation_gco2eq", f"Allocation from pool {pool.pool.id}", pool.allocation_for(imo), "gCO2eq",
            kind="input", legal_ref="Art. 21", notes=[f"See pool trace step pool[{pool.pool.id}].member[{imo}].allocated_gco2eq"],
        )
        after_pool = trace.record(
            "flex.cb_after_pool_gco2eq", "Compliance balance after pooling", alloc.value, "gCO2eq",
            formula="CB = pool allocation", legal_ref="Art. 21(4)", deps=[adjusted, alloc],
        )
    else:
        after_pool = trace.record(
            "flex.cb_after_pool_gco2eq", "Compliance balance after pooling", adjusted.value, "gCO2eq",
            formula="CB = adjusted CB (not pooled)", legal_ref="Art. 21", deps=[adjusted], notes=["Ship not in a pool"],
        )

    # 4a. borrowing
    limit = trace.record(
        "flex.borrow_limit_gco2eq", "Maximum advance surplus",
        BORROW_LIMIT_SHARE * trace["target.ghg_intensity"].value * trace["energy.total_mj"].value, "gCO2eq",
        formula="0.02 × GHGIE_target × energy", legal_ref="Art. 20(2)(a)",
        deps=[trace["target.ghg_intensity"], trace["energy.total_mj"]],
    )
    deficit = max(-after_pool.value, ZERO)
    borrow_amount = _borrow_amount(borrow, deficit, limit.value, pool, previous)
    borrowed = trace.record(
        "flex.borrowed_gco2eq", "Advance surplus borrowed from the next period", borrow_amount, "gCO2eq",
        kind="input", legal_ref="Art. 20(2)", deps=[after_pool, limit],
        notes=[f"Choice: {borrow!r}"] + (["Repaid next period × 1.1"] if borrow_amount else []),
    )
    after_borrow = after_pool.value + borrowed.value

    # 4b. banking
    surplus = max(after_borrow, ZERO)
    bank_amount = _bank_amount(bank, surplus)
    lost = surplus - bank_amount
    banked = trace.record(
        "flex.banked_gco2eq", "Surplus banked to the next period", bank_amount, "gCO2eq", kind="input",
        legal_ref="Art. 20(1); Art. 21(6)", deps=[after_pool, borrowed],
        notes=[f"Choice: {bank!r}"] + ([f"{lost} gCO2eq of surplus not banked and lost"] if lost else []),
    )
    final = trace.record(
        "flex.final_cb_gco2eq", "Final compliance balance", after_borrow - banked.value, "gCO2eq",
        formula="CB_after_pool + borrowed - banked", legal_ref="Art. 23(1)", deps=[after_pool, borrowed, banked],
    )
    final_t = trace.record(
        "flex.final_cb_tco2eq", "Final compliance balance", final.value / trace["constant.g_per_t"].value, "tCO2eq",
        formula="CB_final / 10^6", deps=[final, trace["constant.g_per_t"]],
    )

    # 5. penalty
    actual, mult = trace["ghg_intensity.actual"], trace["penalty.multiplier"]
    vlsfo, price = trace["constant.vlsfo_mj_per_t"], trace["constant.penalty_eur_per_t"]
    penalty = trace.record(
        "flex.penalty_eur", "FuelEU penalty after banking, borrowing and pooling",
        _penalty_value(final.value, actual.value, mult.value, vlsfo.value, price.value), "EUR",
        formula="|CB_final| / (GHGIE_actual × 41 000) × 2 400 × (1 + (n - 1) / 10), if CB_final < 0",
        legal_ref="Annex IV, Part B(a); Art. 23(2)", deps=[final, actual, vlsfo, price, mult],
    )

    avoided = _penalty_value(after_pool.value, actual.value, mult.value, vlsfo.value, price.value) - penalty.value if borrow_amount else ZERO
    penalised = penalty.value > 0
    n = result.input.consecutive_deficit_periods
    carry = CarryForward(
        ship_imo=imo,
        from_year=year,
        banked_gco2eq=bank_amount,
        borrowed_gco2eq=borrow_amount,
        penalty_avoided_by_borrowing_eur=avoided,
        penalised=penalised,
        consecutive_penalised_periods=n if penalised else 0,
    )
    return Settlement(
        ship_imo=imo, year=year, pool_id=pool.pool.id if pool else None, verified_cb=cb, adjusted_cb=adjusted,
        cb_after_pool=after_pool, borrowed=borrowed, banked=banked, final_cb=final, final_cb_t=final_t,
        penalty_eur=penalty, carry_forward=carry, trace=trace,
    )


def _borrow_amount(
    borrow: Decimal | Literal["max"] | None, deficit: Decimal, limit: Decimal, pool: PooledResult | None,
    previous: CarryForward | None,
) -> Decimal:
    if borrow is None or (borrow != "max" and Decimal(borrow) == 0):
        return ZERO
    if pool is not None:
        raise FlexibilityError("Ships in a pool cannot borrow (Art. 21(7))")
    if previous is not None and previous.borrowed_gco2eq > 0:
        raise FlexibilityError("Advance surplus cannot be borrowed for two consecutive periods (Art. 20(2)(b))")
    if deficit == 0:
        raise FlexibilityError("Borrowing is only possible with a compliance deficit (Art. 20(2))")
    if borrow == "max":
        return min(deficit, limit)
    amount = Decimal(borrow)
    if amount < 0:
        raise FlexibilityError("Borrowed amount cannot be negative")
    if amount > deficit:
        raise FlexibilityError(f"Cannot borrow more than the deficit ({deficit} gCO2eq) (Art. 20(2))")
    if amount > limit:
        raise FlexibilityError(f"Cannot borrow more than 2 % of target × energy ({limit} gCO2eq) (Art. 20(2)(a))")
    return amount


def _bank_amount(bank: Decimal | Literal["all"], surplus: Decimal) -> Decimal:
    if bank == "all":
        return surplus
    amount = Decimal(bank)
    if amount < 0:
        raise FlexibilityError("Banked amount cannot be negative")
    if amount > surplus:
        raise FlexibilityError(f"Cannot bank more than the surplus ({surplus} gCO2eq) (Art. 20(1))")
    return amount


def no_port_call_penalty(previous: CarryForward, year: int) -> Trace:
    """Art. 20(4): no EU port call this period after borrowing in the previous one.

    Returns a small trace; the amount is ``trace["flex.no_port_call_penalty_eur"]``.
    """
    if previous.from_year != year - 1:
        raise FlexibilityError(f"Carry-forward is from {previous.from_year}; expected {year - 1}")
    trace = Trace()
    avoided = trace.record(
        "flex.penalty_avoided_previous_eur", "Penalty avoided by borrowing in the previous period",
        previous.penalty_avoided_by_borrowing_eur, "EUR", kind="input", legal_ref="Art. 20(4)",
    )
    factor = trace.record("constant.no_port_call_factor", "Art. 20(4) factor", NO_PORT_CALL_FACTOR, "-", kind="constant",
                          legal_ref="Art. 20(4)")
    trace.record(
        "flex.no_port_call_penalty_eur", "FuelEU penalty: no EU port call after borrowing", avoided.value * factor.value,
        "EUR", formula="penalty avoided × 1.1", legal_ref="Art. 20(4); Art. 23(3)", deps=[avoided, factor],
    )
    return trace
