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


# ---------------------------------------------------------------- step 5: WACC
from er import valuation as v


def test_cost_of_debt_uses_average_debt():
    assert v.cost_of_debt(16, 220, 180) == pytest.approx(0.08)          # 16 / ((220+180)/2) = 16/200
    assert v.cost_of_debt(-16, 200, None) == pytest.approx(0.08)        # closing debt when there is no earlier year
    assert np.isnan(v.cost_of_debt(16, 0, 0)) and np.isnan(v.cost_of_debt(float("nan"), 200, 200))


def test_wacc_weights_and_after_tax_cost_of_debt():
    w = v.wacc(ke=0.12, kd_pre_tax=0.08, tax=0.25, equity_value=800, debt_value=200)
    assert w["we"] == pytest.approx(0.8) and w["wd"] == pytest.approx(0.2)
    assert w["kd_after_tax"] == pytest.approx(0.06)                      # 0.08 x (1 - 0.25)
    assert w["wacc"] == pytest.approx(0.108)                             # 0.8 x 0.12 + 0.2 x 0.06


def test_wacc_falls_back_to_cost_of_equity_without_debt_or_kd():
    no_debt = v.wacc(0.12, 0.08, 0.25, 800, 0)
    assert no_debt["wacc"] == pytest.approx(0.12) and no_debt["wd"] == 0 and "no debt" in no_debt["note"]
    nan_kd = v.wacc(0.12, float("nan"), 0.25, 800, 200)
    assert nan_kd["wacc"] == pytest.approx(0.12) and nan_kd["wd"] == 0 and nan_kd["note"]
