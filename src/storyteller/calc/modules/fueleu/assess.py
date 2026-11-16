"""Single entry point: one ship, one reporting period -> ``ComplianceResult``."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict

from storyteller.calc.modules.fueleu.calc import balance, intensity, target
from storyteller.calc.modules.fueleu.factors import EmissionFactorTable, default_table
from storyteller.calc.modules.fueleu.models import ReportingInput
from storyteller.tracecalc.trace import CalcStep, Trace

REGULATION = "Regulation (EU) 2023/1805 (FuelEU Maritime)"


class ComplianceResult(BaseModel):
    """Headline figures plus the full calculation trace behind them.

    Every headline field is a ``CalcStep`` that also lives in ``trace``, so
    ``result.trace.explain(result.penalty_eur.id)`` shows how it was derived.
    """

    model_config = ConfigDict(frozen=True)

    regulation: str = REGULATION
    factor_table_id: str
    input: ReportingInput
    target: CalcStep
    ghg_intensity: CalcStep
    wtt: CalcStep
    ttw: CalcStep
    f_wind: CalcStep
    energy_total: CalcStep
    compliance_balance: CalcStep
    compliance_balance_t: CalcStep
    penalty_eur: CalcStep
    rfnbo_compliance_balance: CalcStep | None = None
    rfnbo_penalty_eur: CalcStep | None = None
    trace: Trace

    @property
    def compliant(self) -> bool:
        return self.compliance_balance.value >= 0

    def explain(self, step_id: str | None = None, max_depth: int | None = None) -> str:
        return self.trace.explain(step_id or self.penalty_eur.id, max_depth=max_depth)

    def summary(self, places: int = 2) -> dict[str, Any]:
        """Flat, rounded headline figures for templates and narrative generation."""
        q = Decimal(1).scaleb(-places)

        def fmt(s: CalcStep | None) -> dict[str, Any] | None:
            if s is None:
                return None
            return {"value": str(s.value.quantize(q)), "unit": s.unit, "step_id": s.id, "legal_ref": s.legal_ref}

        return {
            "regulation": self.regulation,
            "ship": {"imo": self.input.ship.imo, "name": self.input.ship.name},
            "year": self.input.year,
            "compliant": self.compliant,
            "target_ghg_intensity": fmt(self.target),
            "actual_ghg_intensity": fmt(self.ghg_intensity),
            "wtt_intensity": fmt(self.wtt),
            "ttw_intensity": fmt(self.ttw),
            "energy_in_scope": fmt(self.energy_total),
            "compliance_balance": fmt(self.compliance_balance_t),
            "penalty": fmt(self.penalty_eur),
            "rfnbo_compliance_balance": fmt(self.rfnbo_compliance_balance),
            "rfnbo_penalty": fmt(self.rfnbo_penalty_eur),
            "factor_table_id": self.factor_table_id,
        }


def assess(inp: ReportingInput | dict[str, Any], table: EmissionFactorTable | None = None) -> ComplianceResult:
    """Run the full single-ship, single-period FuelEU calculation.

    ``inp`` may be a ``ReportingInput`` or a plain dict (e.g. parsed JSON); dicts are
    validated against ``table``.
    """
    table = table or default_table()
    if not isinstance(inp, ReportingInput):
        inp = ReportingInput.model_validate(inp, context={"table": table})

    trace = Trace()
    tgt = target.ghg_intensity_target(trace, inp.year)
    gi = intensity.ghg_intensity(trace, inp, table)
    cb = balance.compliance_balance(trace, tgt, gi.actual, gi.energy_total)
    cb_t = balance.compliance_balance_tonnes(trace, cb)
    pen = balance.ghg_penalty(trace, cb, gi.actual, inp.consecutive_deficit_periods)

    rfnbo_cb = rfnbo_pen = None
    if inp.rfnbo_subtarget_applies:
        assert inp.rfnbo_price_difference_eur_per_t is not None  # enforced by ReportingInput
        rfnbo_cb = balance.rfnbo_balance(trace, gi.energy_fuels, gi.energy_rfnbo)
        rfnbo_pen = balance.rfnbo_penalty(trace, rfnbo_cb, inp.rfnbo_price_difference_eur_per_t)

    return ComplianceResult(
        factor_table_id=table.id,
        input=inp,
        target=tgt,
        ghg_intensity=gi.actual,
        wtt=gi.wtt,
        ttw=gi.ttw,
        f_wind=gi.f_wind,
        energy_total=gi.energy_total,
        compliance_balance=cb,
        compliance_balance_t=cb_t,
        penalty_eur=pen,
        rfnbo_compliance_balance=rfnbo_cb,
        rfnbo_penalty_eur=rfnbo_pen,
        trace=trace,
    )
