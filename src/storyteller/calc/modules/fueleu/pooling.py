"""Article 21: pooling of compliance balances (GHG intensity) between ships.

Typical flow::

    members = [PoolMember.from_result(r, previous=cf) for r, cf in ships]
    pool = Pool(id="P-2025-01", year=2025, members=members)        # validated against Art. 21
    resolved = pool.resolve()                                         # allocation + trace
    settlement = settle(result, previous=cf, pool=resolved)           # per ship
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from storyteller.tracecalc.trace import Trace

ALLOCATION_TOLERANCE_G = Decimal(1)  # allocations may be rounded to the gram


class PoolMember(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ship_imo: str = Field(pattern=r"^\d{7}$")
    adjusted_cb_gco2eq: Decimal = Field(
        description="Compliance balance after carry-in from the previous period (banked surplus, borrowing repayment)"
    )
    holds_valid_doc: bool = Field(default=True, description="Complies with Art. 24 (Art. 21(5))")

    @classmethod
    def from_result(cls, result, previous=None, holds_valid_doc: bool = True) -> PoolMember:  # type: ignore[no-untyped-def]
        from storyteller.calc.modules.fueleu.flexibility import adjusted_balance_value

        return cls(
            ship_imo=result.input.ship.imo,
            adjusted_cb_gco2eq=adjusted_balance_value(result, previous),
            holds_valid_doc=holds_valid_doc,
        )


class Pool(BaseModel):
    """A pool for the GHG intensity requirement. ``allocation`` is the registered split of the
    total pool balance per IMO; leave it empty to have one proposed by ``resolve()``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    year: int = Field(ge=2025, le=2050)
    members: tuple[PoolMember, ...]
    allocation: dict[str, Decimal] | None = None

    @property
    def total_gco2eq(self) -> Decimal:
        return sum((m.adjusted_cb_gco2eq for m in self.members), Decimal(0))

    @model_validator(mode="after")
    def _art_21(self) -> Pool:
        imos = [m.ship_imo for m in self.members]
        if len(imos) < 2:
            raise ValueError("A pool needs two or more ships (Art. 21(1))")
        if len(imos) != len(set(imos)):
            raise ValueError(f"A ship can appear only once in a pool, got {imos}")
        excluded = [m.ship_imo for m in self.members if not m.holds_valid_doc]
        if excluded:
            raise ValueError(f"Ships not complying with Art. 24 cannot be pooled (Art. 21(5)): {excluded}")
        if self.total_gco2eq <= 0:
            raise ValueError(f"Total pooled compliance must be positive (Art. 21(4)), got {self.total_gco2eq} gCO2eq")
        if self.allocation is not None:
            _check_allocation(self.members, self.allocation, self.total_gco2eq)
        return self

    def resolve(self) -> PooledResult:
        allocation = self.allocation if self.allocation is not None else greedy_allocation(self.members)
        method = "registered allocation" if self.allocation is not None else "proposed by greedy_allocation()"
        trace = Trace()
        member_steps = [
            trace.record(
                f"pool[{self.id}].member[{m.ship_imo}].adjusted_cb_gco2eq",
                f"Adjusted compliance balance of {m.ship_imo}",
                m.adjusted_cb_gco2eq,
                "gCO2eq",
                kind="input",
                legal_ref="Art. 21(1)",
            )
            for m in self.members
        ]
        total = trace.record(
            f"pool[{self.id}].total_gco2eq",
            f"Total pooled compliance balance ({self.id})",
            self.total_gco2eq,
            "gCO2eq",
            formula="Σ adjusted CB of members",
            legal_ref="Art. 21(4)",
            deps=member_steps,
            notes=["Must be positive"],
        )
        for m in self.members:
            trace.record(
                f"pool[{self.id}].member[{m.ship_imo}].allocated_gco2eq",
                f"Pool allocation to {m.ship_imo}",
                allocation[m.ship_imo],
                "gCO2eq",
                kind="calculated" if self.allocation is None else "input",
                legal_ref="Art. 21(2), 21(4)",
                deps=[total],
                notes=[method],
            )
        return PooledResult(pool=self, allocation=allocation, trace=trace)


class PooledResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    pool: Pool
    allocation: dict[str, Decimal]
    trace: Trace

    def allocation_for(self, imo: str) -> Decimal:
        try:
            return self.allocation[imo]
        except KeyError:
            raise KeyError(f"Ship {imo} is not a member of pool {self.pool.id}") from None


def _check_allocation(members: tuple[PoolMember, ...], allocation: dict[str, Decimal], total: Decimal) -> None:
    imos = {m.ship_imo for m in members}
    if set(allocation) != imos:
        raise ValueError(f"Allocation must cover exactly the pool members {sorted(imos)}, got {sorted(allocation)}")
    if abs(sum(allocation.values(), Decimal(0)) - total) > ALLOCATION_TOLERANCE_G:
        raise ValueError(f"Allocations must add up to the total pool balance ({total} gCO2eq)")
    for m in members:
        a = allocation[m.ship_imo]
        if m.adjusted_cb_gco2eq < 0 and a < m.adjusted_cb_gco2eq:
            raise ValueError(f"Ship {m.ship_imo} would end with a higher deficit after pooling (Art. 21(4))")
        if m.adjusted_cb_gco2eq >= 0 and a < 0:
            raise ValueError(f"Ship {m.ship_imo} had a surplus and would end with a deficit after pooling (Art. 21(4))")


def greedy_allocation(members: tuple[PoolMember, ...] | list[PoolMember]) -> dict[str, Decimal]:
    """Clear every deficit, drawing from the largest surpluses first. Valid under Art. 21(4)
    whenever the pool total is positive."""
    alloc = {m.ship_imo: m.adjusted_cb_gco2eq for m in members}
    surplus = sorted((m for m in members if m.adjusted_cb_gco2eq > 0), key=lambda m: -m.adjusted_cb_gco2eq)
    for d in sorted((m for m in members if m.adjusted_cb_gco2eq < 0), key=lambda m: m.adjusted_cb_gco2eq):
        need = -alloc[d.ship_imo]
        for s in surplus:
            if need == 0:
                break
            take = min(need, alloc[s.ship_imo])
            alloc[s.ship_imo] -= take
            alloc[d.ship_imo] += take
            need -= take
    return alloc


def check_one_pool_per_ship(pools: list[Pool] | list[PooledResult]) -> None:
    """Art. 21(1): a ship's balance may be in only one (GHG intensity) pool per period."""
    seen: dict[tuple[int, str], str] = {}
    for p in pools:
        pool = p.pool if isinstance(p, PooledResult) else p
        for m in pool.members:
            key = (pool.year, m.ship_imo)
            if key in seen:
                raise ValueError(f"Ship {m.ship_imo} is in pools {seen[key]!r} and {pool.id!r} for {pool.year} (Art. 21(1))")
            seen[key] = pool.id
