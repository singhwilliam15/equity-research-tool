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


# ---------------------------------------------------------------- step 6: growth fades to terminal growth
def _sc(**kw):
    base = dict(name="t", growth=0.12, ebit_margin=0.2, tax=0.25, dep_pct=0.03, capex_pct=0.04, nwc_pct=0.1,
                discount=0.10, terminal_growth=0.04, years=10)
    base.update(kw)
    return v.Scenario(**base)


def test_growth_path_fades_in_a_straight_line():
    path = v.growth_path(_sc(fade_years=5))
    # flat 12% for years 1-5, then 12 - 1.6k points: (12 - 4) / 5 = 1.6 per year
    assert path == pytest.approx([0.12] * 5 + [0.104, 0.088, 0.072, 0.056, 0.04])


def test_projected_revenue_follows_the_faded_path():
    p = v.project(1000, _sc(fade_years=5))
    rates = [0.12] * 5 + [0.104, 0.088, 0.072, 0.056, 0.04]
    rev, expected = 1000.0, []
    for r in rates:
        rev *= 1 + r
        expected.append(rev)
    assert list(p["revenue"]) == pytest.approx(expected)
    assert expected[4] == pytest.approx(1000 * 1.12 ** 5)           # 1762.34 after five flat years
    assert expected[5] == pytest.approx(1000 * 1.12 ** 5 * 1.104)   # 1945.58 in year six


def test_no_fade_reproduces_todays_numbers_exactly():
    a, b = _sc(), _sc(fade_years=0)
    assert v.project(1000, a).equals(v.project(1000, b))
    assert list(v.project(1000, a)["revenue"]) == [1000 * 1.12 ** t for t in range(1, 11)]
    assert v.scenario_value(1000, a, 100, 10)["per_share"] == v.scenario_value(1000, b, 100, 10)["per_share"]


def test_fade_lowers_value_and_implied_growth_uses_it():
    flat = v.scenario_value(1000, _sc(), 100, 10)["per_share"]
    faded = v.scenario_value(1000, _sc(fade_years=5), 100, 10)["per_share"]
    assert faded < flat                                              # less growth in later years
    sc = _sc(fade_years=5)
    g = v.implied_growth(faded, 1000, sc, 100, 10)
    assert g == pytest.approx(0.12, abs=1e-6)                        # the reverse view recovers the stage-1 rate


# ---------------------------------------------------------------- step 7: terminal reinvestment tied to growth
def test_terminal_value_with_ronic_by_hand():
    tv, fcff, reinvest = v.terminal_value_ronic(100, 0.04, 0.10, 0.20)
    assert reinvest == pytest.approx(0.20)                     # 0.04 / 0.20
    assert fcff == pytest.approx(83.2)                         # NOPAT 104 x (1 - 0.20)
    assert tv == pytest.approx(1386.6667, rel=1e-6)            # 83.2 / 0.06


@pytest.mark.parametrize("g, nopat_next", [(0.02, 102.0), (0.05, 105.0)])
def test_growth_adds_no_value_when_ronic_equals_discount(g, nopat_next):
    tv, _, _ = v.terminal_value_ronic(100, g, 0.10, 0.10)
    assert tv == pytest.approx(nopat_next / 0.10)              # 1,020 and 1,050: NOPAT_{n+1} / discount, whatever g is


def test_ronic_must_be_positive_and_none_keeps_old_formula():
    with pytest.raises(ValueError):
        v.terminal_value_ronic(100, 0.04, 0.10, 0)
    with pytest.raises(ValueError):
        v.terminal_value_ronic(100, 0.04, 0.10, -0.05)
    old = v.scenario_value(1000, _sc(), 100, 10)
    assert np.isnan(old["terminal_reinvestment"])
    new = v.scenario_value(1000, _sc(ronic=0.20), 100, 10)
    assert new["terminal_reinvestment"] == pytest.approx(0.04 / 0.20)
