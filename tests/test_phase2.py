"""Phase 2 tests: valuation. Expected values are hand-calculated; see comments.

Uses FRAME from test_phase1 (2026: revenue 1200, EBITDA 300, EBIT 240, NI 165, equity 950,
debt 180, cash 150, shares 10).
"""
import numpy as np
import pandas as pd
import pytest

from er import fetch, metrics, valuation as v
from test_phase1 import frame

FLAT = v.Scenario("flat", growth=0.0, ebit_margin=0.20, tax=0.25, dep_pct=0.03, capex_pct=0.03,
                  nwc_pct=0.10, discount=0.10, terminal_growth=0.0, years=3)


def test_discount_rate_builder():
    assert v.discount_rate(0.0729, 1.2, 0.055) == pytest.approx(0.0729 + 1.2 * 0.055)  # 13.89%


def test_flat_scenario_is_a_perpetuity():
    # FCFF = 1000 x 0.20 x 0.75 = 150 every year; a 150 perpetuity at 10% is worth 1500
    out = v.scenario_value(1000, FLAT, net_debt=100, shares=10)
    assert out["ev"] == pytest.approx(1500)
    assert out["per_share"] == pytest.approx(140)          # (1500 - 100) / 10
    assert out["pv_explicit"] + out["pv_terminal"] == pytest.approx(1500)
    assert out["terminal_share"] == pytest.approx(1126.9722 / 1500, rel=1e-5)  # 1500 / 1.1^3 / 1500


def test_fcff_build_up_one_year():
    # revenue 1100; NOPAT 1100 x 0.2 x 0.75 = 165; + dep 55 - capex 88 - NWC 0.1 x 100 = 122
    sc = v.Scenario("t", 0.10, 0.20, 0.25, 0.05, 0.08, 0.10, 0.10, 0.0, years=1)
    p = v.project(1000, sc)
    assert p.loc[1, "revenue"] == pytest.approx(1100)
    assert p.loc[1, "fcff"] == pytest.approx(122)


def test_scenario_one_year_value():
    # FCFF1 = 155 (165 + 0 - 10). PV = 155/1.1; terminal = 155/0.10 discounted once -> EV = 1550
    sc = v.Scenario("t", 0.10, 0.20, 0.25, 0.03, 0.03, 0.10, 0.10, 0.0, years=1)
    assert v.scenario_value(1000, sc, 0, 1)["per_share"] == pytest.approx(1550)


def test_scenario_rejects_discount_below_growth():
    with pytest.raises(ValueError):
        v.scenario_value(1000, v.Scenario("bad", 0.05, 0.2, 0.25, 0.03, 0.03, 0.1, 0.05, 0.06), 0, 1)


def test_grid_cells_match_direct_value_and_bad_pairs_are_nan():
    grid = v.scenario_grid(1000, FLAT, 100, 10, [0.08, 0.10], [0.0, 0.02, 0.09])
    direct = v.scenario_value(1000, FLAT.__class__(**{**FLAT.__dict__, "discount": 0.08,
                                                      "terminal_growth": 0.02}), 100, 10)["per_share"]
    assert grid.loc["8.0%", "g 2.0%"] == pytest.approx(direct)
    assert np.isnan(grid.loc["8.0%", "g 9.0%"])             # discount below terminal growth
    assert grid.loc["8.0%", "g 0.0%"] > grid.loc["10.0%", "g 0.0%"]  # lower discount, higher value


def test_implied_growth_round_trip_and_unreachable():
    sc = v.Scenario("t", 0.08, 0.20, 0.25, 0.03, 0.04, 0.10, 0.11, 0.04, years=10)
    price = v.scenario_value(1000, sc, 50, 10)["per_share"]
    assert v.implied_growth(price, 1000, sc, 50, 10) == pytest.approx(0.08, abs=1e-6)
    assert np.isnan(v.implied_growth(1e12, 1000, sc, 50, 10))


def test_beta_from_prices():
    idx = pd.date_range("2024-01-05", periods=120, freq="W-FRI")
    rng = np.random.default_rng(1)
    r_idx = pd.Series(rng.normal(0.002, 0.02, len(idx)), index=idx)
    index = 100 * (1 + r_idx).cumprod()
    stock = 50 * (1 + 1.5 * r_idx).cumprod()          # exactly 1.5x the index's weekly return
    assert v.beta_from_prices(stock, index) == pytest.approx(1.5, abs=1e-6)
    assert np.isnan(v.beta_from_prices(stock.iloc[:20], index.iloc[:20]))   # too little history


def test_current_multiples():
    mu = v.multiples(100, 10, frame())                      # market cap 1000, EV 1000+180-150 = 1030
    assert mu["eps"] == pytest.approx(16.5)
    assert mu["pe"] == pytest.approx(1000 / 165)
    assert mu["price_to_book"] == pytest.approx(1000 / 950)
    assert mu["price_to_sales"] == pytest.approx(1000 / 1200)
    assert mu["ev_ebitda"] == pytest.approx(1030 / 300)
    assert mu["ev_sales"] == pytest.approx(1030 / 1200)
    assert mu["ev_ebit"] == pytest.approx(1030 / 240)


def test_negative_earnings_give_nan_multiple():
    df = frame(net_income=-5)
    assert np.isnan(v.multiples(100, 10, df)["pe"])


def test_historical_multiples_use_split_adjusted_shares():
    prices = pd.Series({2025: 20.0, 2026: 30.0})
    factor = pd.Series({2025: 2.0, 2026: 1.0})              # a 2-for-1 split after FY2025
    h = v.historical_multiples(frame(), prices, factor)
    assert h.loc[2025, "pe"] == pytest.approx(20 * 10 * 2 / 135)   # 400 / 135
    assert h.loc[2026, "pe"] == pytest.approx(30 * 10 / 165)       # 300 / 165


def test_historical_multiples_drop_years_without_prices():
    h = v.historical_multiples(frame(), pd.Series({2026: 30.0}))
    assert list(h.index) == [2026]
    assert v.historical_multiples(frame(), pd.Series(dtype=float)).empty


def test_implied_price_from_multiples():
    last = frame().iloc[-1]
    assert v.implied_price("pe", 10, last, 10) == pytest.approx(165)               # 10 x 165 / 10
    assert v.implied_price("price_to_book", 2, last, 10) == pytest.approx(190)     # 2 x 950 / 10
    assert v.implied_price("ev_ebitda", 10, last, 10) == pytest.approx(297)        # (3000 - 180 + 150) / 10
    assert np.isnan(v.implied_price("pe", np.nan, last, 10))


def test_spread_rules():
    assert v.spread(pd.Series([1, 2, 3, 4.0])) == pytest.approx((1.75, 3.25))      # quartiles
    assert v.spread(pd.Series([5, 1, 3.0])) == (1.0, 5.0)                           # min-max under 4 points
    assert all(np.isnan(x) for x in v.spread(pd.Series([2.0])))


def test_football_rows_content_and_omissions():
    last = frame().iloc[-1]
    hist = pd.DataFrame({"pe": [10.0, 12.0, 14.0, 16.0], "ev_ebitda": [np.nan] * 4, "price_to_book": [1, 2, 3, 4.0]})
    rows = v.football_rows({"Bear": 100, "Base": 150, "Bull": 220}, None, last, 10, hist, None, 90, 180)
    by = {r["method"]: r for r in rows}
    assert by["DCF: bear to bull"]["low"] == 100 and by["DCF: bear to bull"]["high"] == 220
    assert by["P/E: own history"]["low"] == pytest.approx(11.5 * 165 / 10)          # 25th pct = 11.5
    assert by["P/E: own history"]["high"] == pytest.approx(14.5 * 165 / 10)         # 75th pct = 14.5
    assert "EV/EBITDA: own history" not in by                                      # no data, left out
    assert "DCF: management-guided" not in by and "P/E: peers" not in by
    assert by["52-week trading range"]["low"] == 90


def test_football_field_moves_when_an_assumption_changes():
    last = frame().iloc[-1]
    base = v.Scenario("Base", 0.08, 0.20, 0.25, 0.03, 0.04, 0.10, 0.11, 0.04)
    lo = v.scenario_value(1000, base, 50, 10)["per_share"]
    hi = v.scenario_value(1000, v.Scenario(**{**base.__dict__, "growth": 0.15}), 50, 10)["per_share"]
    r1 = v.football_rows({"Base": lo}, None, last, 10, None, None)
    r2 = v.football_rows({"Base": hi}, None, last, 10, None, None)
    assert r2[0]["high"] > r1[0]["high"]


def test_starting_scenarios_rules():
    df = frame()
    m = metrics.build(df)
    s = v.starting_scenarios(df, m, discount=0.12, terminal_growth=0.04)
    base, bear, bull, guided = s["Base"], s["Bear"], s["Bull"], s["Management-guided"]
    # CAGR 1000 -> 1200 over 1 year = 20%; only 2 years of history (< 7), so base = average(20%, terminal 4%) = 12%
    assert base.growth == pytest.approx(0.12)
    assert bear.growth == pytest.approx(0.06) and bull.growth == pytest.approx(0.18)    # spread = max(0.5 x 12%, 3%) = 6%
    assert base.ebit_margin == pytest.approx(240 / 1200)
    assert bear.ebit_margin == pytest.approx(0.18) and bull.ebit_margin == pytest.approx(0.22)
    assert base.capex_pct == pytest.approx((120 / 1000 + 150 / 1200) / 2)
    assert base.dep_pct == pytest.approx(0.05)
    assert base.nwc_pct == pytest.approx(230 / 1200)
    assert bear.discount == base.discount == bull.discount == 0.12                      # cases change the business, not the discount rate
    assert bear.terminal_growth == base.terminal_growth == bull.terminal_growth == 0.04
    assert guided.growth == base.growth and guided.name == "Management-guided"


def test_fiscal_year_prices_picks_year_end_quote():
    idx = pd.to_datetime(["2025-03-27", "2025-03-28", "2025-06-10", "2026-03-31"])
    s = pd.Series([90.0, 100.0, 120.0, 150.0], index=idx)
    out = fetch.fiscal_year_prices(s, 3)
    assert out[2025] == 100.0 and out[2026] == 150.0         # last close on or before 31 March


def test_fiscal_year_prices_skips_year_without_year_end_quote():
    s = pd.Series([50.0], index=pd.to_datetime(["2024-08-01"]))
    assert fetch.fiscal_year_prices(s, 3).empty or 2024 not in fetch.fiscal_year_prices(s, 3).index


def test_split_factors():
    splits = pd.Series([2.0], index=pd.to_datetime(["2025-09-01"]))
    f = fetch.split_factors(splits, [2025, 2026], 3)
    assert f[2025] == 2.0 and f[2026] == 1.0                 # split came after March 2025, before March 2026
    assert fetch.split_factors(pd.Series(dtype=float), [2026], 3)[2026] == 1.0
