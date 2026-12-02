"""Review fixes (Phase 6). Every expected number is worked out by hand in the comment beside it."""
import numpy as np
import pandas as pd
import pytest

from er import metrics
from tests.test_phase1 import frame, COLUMNS


# ---------------------------------------------------------------- step 1: DuPont multiplies out
def test_dupont_parts_multiply_to_roe_for_every_year():
    m = metrics.build(frame())
    product = m["net_margin"] * m["asset_turnover"] * m["equity_multiplier"]
    assert np.allclose(product.dropna(), m["roe"].dropna(), rtol=0, atol=1e-12)


def test_dupont_by_hand_on_average_balances():
    df = pd.DataFrame(0.0, index=[2025, 2026], columns=COLUMNS)
    df.loc[2025, ["total_assets", "equity"]] = [900, 400]
    df.loc[2026, ["total_assets", "equity", "net_income", "revenue"]] = [1100, 600, 100, 1000]
    m = metrics.build(df).loc[2026]
    assert m["roe"] == pytest.approx(0.20)                  # 100 / ((400+600)/2) = 100/500
    assert m["net_margin"] == pytest.approx(0.10)           # 100 / 1000
    assert m["asset_turnover"] == pytest.approx(1.0)        # 1000 / ((900+1100)/2) = 1000/1000
    assert m["equity_multiplier"] == pytest.approx(2.0)     # 1000 / 500
