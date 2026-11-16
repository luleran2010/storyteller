from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from conftest import D, single_fuel
from storyteller.calc.modules.fueleu import (
    CarryForward,
    FlexibilityError,
    Pool,
    PoolMember,
    Settlement,
    assess,
    check_one_pool_per_ship,
    no_port_call_penalty,
    settle,
)

DEFICIT_IMO, SURPLUS_IMO = "1000001", "1000002"


def deficit_ship(year: int = 2025, **kw):
    """10 000 t HFO: CB ≈ -975 tCO2eq in 2025."""
    return assess(single_fuel("HFO", year=year, ship={"imo": DEFICIT_IMO}, **kw))


def surplus_ship(year: int = 2025):
    """10 000 t LNG in a slow-speed dual-fuel diesel engine: CB ≈ +6 500 tCO2eq in 2025."""
    return assess(single_fuel("LNG", "ME_LNG_D", year=year, ship={"imo": SURPLUS_IMO}))


def penalty(cb: Decimal, actual: Decimal, n: int = 1) -> Decimal:
    return abs(cb) / (actual * 41000) * 2400 * (1 + D(n - 1) / 10) if cb < 0 else D(0)


# --- Without flexibility --------------------------------------------------------------


def test_settle_without_choices_matches_assess_penalty() -> None:
    r = deficit_ship()
    s = settle(r)
    assert s.final_cb.value == r.compliance_balance.value
    assert s.penalty_eur.value == r.penalty_eur.value
    assert not s.compliant
    assert s.carry_forward.penalised and s.carry_forward.consecutive_penalised_periods == 1


# --- Banking (Art. 20(1)) ----------------------------------------------------------------


def test_surplus_is_banked_by_default() -> None:
    r = surplus_ship()
    s = settle(r)
    assert s.banked.value == r.compliance_balance.value
    assert s.final_cb.value == 0
    assert s.carry_forward.banked_gco2eq == r.compliance_balance.value
    assert s.penalty_eur.value == 0


def test_partial_banking_notes_lost_surplus() -> None:
    r = surplus_ship()
    s = settle(r, bank=D("1e9"))
    assert s.banked.value == D("1e9")
    assert s.final_cb.value == r.compliance_balance.value - D("1e9")
    assert any("lost" in n for n in s.banked.notes)


def test_cannot_bank_more_than_surplus() -> None:
    r = surplus_ship()
    with pytest.raises(FlexibilityError, match=r"Art\. 20\(1\)"):
        settle(r, bank=r.compliance_balance.value + 1)


def test_banked_surplus_offsets_next_year_deficit() -> None:
    r = deficit_ship(2026)
    prev = CarryForward(ship_imo=DEFICIT_IMO, from_year=2025, banked_gco2eq=D("2e9"))
    s = settle(r, prev)
    assert s.adjusted_cb.value == r.compliance_balance.value + D("2e9")
    assert s.penalty_eur.value == 0 and s.compliant


# --- Borrowing (Art. 20(2)) ----------------------------------------------------------------


def test_borrow_max_is_capped_at_two_percent_of_target_energy() -> None:
    r = deficit_ship()
    s = settle(r, borrow="max")
    limit = D("0.02") * D("89.3368") * r.energy_total.value
    assert s.borrowed.value == limit  # smaller than the ≈975 t deficit
    assert s.final_cb.value == r.compliance_balance.value + limit
    actual = r.ghg_intensity.value
    assert s.penalty_eur.value == penalty(s.final_cb.value, actual)
    assert s.carry_forward.borrowed_gco2eq == limit
    assert s.carry_forward.penalty_avoided_by_borrowing_eur == penalty(r.compliance_balance.value, actual) - s.penalty_eur.value


def test_small_deficit_can_be_fully_borrowed() -> None:
    r = deficit_ship()
    prev = CarryForward(ship_imo=DEFICIT_IMO, from_year=2024, banked_gco2eq=D("5e8"))
    s = settle(r, prev, borrow="max")
    assert s.borrowed.value == -s.adjusted_cb.value
    assert s.final_cb.value == 0 and s.penalty_eur.value == 0


def test_borrowing_is_repaid_times_1_1() -> None:
    r = deficit_ship(2026)
    prev = CarryForward(ship_imo=DEFICIT_IMO, from_year=2025, borrowed_gco2eq=D("1e8"))
    s = settle(r, prev)
    assert s.adjusted_cb.value == r.compliance_balance.value - D("1.1e8")


@pytest.mark.parametrize(
    "make, kwargs, message",
    [
        (surplus_ship, {"borrow": "max"}, "only possible with a compliance deficit"),
        (deficit_ship, {"borrow": D("8e8")}, r"Art. 20\(2\)\(a\)"),
        (deficit_ship, {"borrow": D("-1")}, "negative"),
    ],
)
def test_invalid_borrowing(make, kwargs, message: str) -> None:
    with pytest.raises(FlexibilityError, match=message):
        settle(make(), **kwargs)


def test_no_borrowing_two_periods_in_a_row() -> None:
    r = deficit_ship(2026)
    prev = CarryForward(ship_imo=DEFICIT_IMO, from_year=2025, borrowed_gco2eq=D("1e8"))
    with pytest.raises(FlexibilityError, match=r"Art\. 20\(2\)\(b\)"):
        settle(r, prev, borrow="max")


def test_carry_forward_must_match_ship_and_year() -> None:
    with pytest.raises(FlexibilityError, match="expected 2024"):
        settle(deficit_ship(), CarryForward(ship_imo=DEFICIT_IMO, from_year=2023))
    with pytest.raises(FlexibilityError, match="ship"):
        settle(deficit_ship(), CarryForward(ship_imo="9999999", from_year=2024))


def test_no_port_call_after_borrowing() -> None:
    s = settle(deficit_ship(), borrow="max")
    trace = no_port_call_penalty(s.carry_forward, 2026)
    assert trace["flex.no_port_call_penalty_eur"].value == s.carry_forward.penalty_avoided_by_borrowing_eur * D("1.1")


def test_two_year_chain_counts_consecutive_penalties() -> None:
    y1 = settle(deficit_ship(2025), borrow="max")
    assert y1.carry_forward.penalised
    n = y1.carry_forward.next_consecutive_deficit_periods
    y2 = settle(deficit_ship(2026, consecutive_deficit_periods=n), y1.carry_forward)
    assert y2.trace["penalty.multiplier"].value == D("1.1")
    assert y2.adjusted_cb.value == y2.verified_cb.value - D("1.1") * y1.borrowed.value
    assert y2.penalty_eur.value == penalty(y2.final_cb.value, y2.trace["ghg_intensity.actual"].value, n=2)


# --- Pooling (Art. 21) ----------------------------------------------------------------------


def _members():
    return [PoolMember.from_result(deficit_ship()), PoolMember.from_result(surplus_ship())]


def test_greedy_pool_clears_deficit_and_conserves_total() -> None:
    d, s = deficit_ship(), surplus_ship()
    pooled = Pool(id="P1", year=2025, members=_members()).resolve()
    total = d.compliance_balance.value + s.compliance_balance.value
    assert pooled.allocation[DEFICIT_IMO] == 0
    assert pooled.allocation[SURPLUS_IMO] == total

    sd, ss = settle(d, pool=pooled), settle(s, pool=pooled)
    assert sd.penalty_eur.value == 0 and sd.compliant
    assert ss.banked.value == total  # Art. 21(6): pooled surplus can be banked
    assert sd.pool_id == ss.pool_id == "P1"


def test_registered_allocation_is_respected() -> None:
    m = _members()
    total = sum(x.adjusted_cb_gco2eq for x in m)
    half_deficit = m[0].adjusted_cb_gco2eq / 2
    pooled = Pool(id="P1", year=2025, members=m,
                  allocation={DEFICIT_IMO: half_deficit, SURPLUS_IMO: total - half_deficit}).resolve()
    s = settle(deficit_ship(), pool=pooled)
    assert s.final_cb.value == half_deficit
    assert s.penalty_eur.value > 0


@pytest.mark.parametrize(
    "allocation, message",
    [
        (lambda m, t: {DEFICIT_IMO: m[0].adjusted_cb_gco2eq * 2, SURPLUS_IMO: t - m[0].adjusted_cb_gco2eq * 2},
         "higher deficit"),
        (lambda m, t: {DEFICIT_IMO: t + 10, SURPLUS_IMO: D(-10)}, "had a surplus"),
        (lambda m, t: {DEFICIT_IMO: D(0), SURPLUS_IMO: t - 100}, "add up"),
        (lambda m, t: {DEFICIT_IMO: t}, "cover exactly"),
    ],
)
def test_invalid_allocations(allocation, message: str) -> None:
    m = _members()
    total = sum(x.adjusted_cb_gco2eq for x in m)
    with pytest.raises(ValidationError, match=message):
        Pool(id="P1", year=2025, members=m, allocation=allocation(m, total))


def test_pool_rules() -> None:
    d = PoolMember.from_result(deficit_ship())
    d2 = d.model_copy(update={"ship_imo": "1000003"})
    with pytest.raises(ValidationError, match="positive"):
        Pool(id="P", year=2025, members=[d, d2])
    with pytest.raises(ValidationError, match="two or more"):
        Pool(id="P", year=2025, members=[d])
    with pytest.raises(ValidationError, match=r"Art\. 21\(5\)"):
        Pool(id="P", year=2025, members=[d, PoolMember.from_result(surplus_ship(), holds_valid_doc=False)])


def test_pooled_ship_cannot_borrow() -> None:
    pooled = Pool(id="P1", year=2025, members=_members(),
                  allocation=None).resolve()
    with pytest.raises(FlexibilityError, match=r"Art\. 21\(7\)"):
        settle(deficit_ship(), pool=pooled, borrow="max")


def test_ship_in_one_pool_only() -> None:
    m = _members()
    other = PoolMember(ship_imo="1000009", adjusted_cb_gco2eq=D("1e9"))
    with pytest.raises(ValueError, match=r"Art\. 21\(1\)"):
        check_one_pool_per_ship([Pool(id="A", year=2025, members=m), Pool(id="B", year=2025, members=[m[1], other])])


def test_pool_member_must_match_adjusted_balance() -> None:
    pooled = Pool(id="P1", year=2025, members=_members()).resolve()
    prev = CarryForward(ship_imo=DEFICIT_IMO, from_year=2024, banked_gco2eq=D("1e8"))
    with pytest.raises(FlexibilityError, match="adjusted balance"):
        settle(deficit_ship(), prev, pool=pooled)


# --- Trace ----------------------------------------------------------------------------------


def test_settlement_trace_and_json() -> None:
    s = settle(deficit_ship(), borrow="max")
    seen: set[str] = set()
    for step in s.trace:
        assert all(d in seen for d in step.depends_on), step.id
        seen.add(step.id)
    text = s.explain()
    assert "Art. 20(2)(a)" in text and "Annex I, Eq. (1)" in text
    again = Settlement.model_validate_json(s.model_dump_json())
    assert again.penalty_eur == s.penalty_eur
    assert s.summary()["borrowed_tco2eq"] == str((s.borrowed.value / 10**6).quantize(D("0.01")))
