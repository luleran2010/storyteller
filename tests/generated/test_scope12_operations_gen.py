"""Worked examples of scope12_operations_gen (generated with the module)."""
from decimal import Decimal
from importlib import resources
from pathlib import Path

import pytest

from storyteller.calc.modules.generated.scope12_operations_gen import Scope12OperationsGen
from storyteller.codegen.spec import load_spec

SPEC = load_spec(Path(str(resources.files("storyteller.calc.modules.generated") / "scope12_operations_gen.spec.yaml")))


@pytest.mark.parametrize("ex", SPEC.worked_examples, ids=lambda e: e.name)
def test_worked_example(ex) -> None:
    r = Scope12OperationsGen().compute(ex.inputs, ex.inputs.get("_params", {}))
    for out, want in ex.expected.items():
        got = r.trace[out].value
        assert abs(got - want) <= abs(want) * ex.tolerance_pct / 100 + Decimal("1e-9"), (out, got, want)
