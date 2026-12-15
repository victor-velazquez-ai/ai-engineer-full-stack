from decimal import Decimal

import pytest

from criba_intake.providers.ledger import CostLedger, CostLimitExceeded, Usage


def test_usage_cost_keeps_exact_decimal() -> None:
    usage = Usage(input_tokens=30_000, cached_input_tokens=10_000, output_tokens=1_000)
    assert usage.cost_usd == Decimal("0.0026")


def test_ledger_aborts_before_limit(tmp_path) -> None:
    ledger = CostLedger(tmp_path / "ledger.jsonl", Decimal("0.0034"))
    with pytest.raises(CostLimitExceeded):
        ledger.reserve("extract")
    assert not (tmp_path / "ledger.jsonl").exists()
