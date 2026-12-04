"""Phase 5 tests: sector map, top-down range, reconciliation note, correlation hints. Hand-calculated."""
import json

import numpy as np
import pandas as pd
import pytest

from er import macro, reconcile


# ------------------------------------------------------------------- sector map
def test_sector_for_showcase_and_yahoo_labels():
    assert reconcile.sector_for("LT.NS") == "Producer Manufacturing"
    assert reconcile.sector_for("asianpaint.ns") == "Process Industries"
    assert reconcile.sector_for("XYZ.NS", "Technology", "Software") == "Technology Services"
    assert reconcile.sector_for("XYZ.NS", "Basic Materials", "Steel") == "Non-Energy Minerals"
    assert reconcile.sector_for("XYZ.NS", "Basic Materials", "Specialty Chemicals") == "Process Industries"
    assert reconcile.sector_for("XYZ.NS", "Mystery", "") is None


def test_all_showcase_sectors_have_a_map_and_valid_factors():
    sm = reconcile.load_sector_map()
    assert set(sm) == set(macro.SECTORS) and {s for _, s in reconcile.SHOWCASE.values()} <= set(sm)
    for sector, d in sm.items():
        assert len(d["revenue"]) >= 3 and len(d["cost"]) >= 1, sector
        assert d["above_justified_by"] and d["below_justified_by"], sector
        for row in d["revenue"] + d["cost"]:
            assert row["factor"] in macro.BY_KEY, (sector, row["factor"])
            assert row["effect"] in ("+", "-", "mixed") and len(row["why"]) > 20


# -------------------------------------------------------------------- top-down
def test_nominal_gdp_growth_adds_inflation_by_year():
    real = pd.Series([7.0, 8.0], index=pd.to_datetime(["2024-12-31", "2025-12-31"]))
    cpi = pd.Series([5.0, 2.0, 4.0], index=pd.to_datetime(["2023-12-31", "2024-12-31", "2025-12-31"]))
    out = reconcile.nominal_gdp_growth(real, cpi)
    assert out.to_dict() == {2024: 9.0, 2025: 12.0}


def test_top_down_range_adds_the_sector_gap():
    r = reconcile.top_down_range(0.09, 0.10, 0.11, -0.01)
    assert (r["low"], r["base"], r["high"]) == pytest.approx((0.08, 0.09, 0.10))


@pytest.mark.parametrize("x,label,dist", [(0.09, "inside", 0), (0.08, "inside", 0), (0.10, "inside", 0),
                                          (0.12, "above", 0.02), (0.05, "below", 0.03)])
def test_position(x, label, dist):
    p = reconcile.position(x, 0.08, 0.10)
    assert p["label"] == label and p["distance"] == pytest.approx(dist)


JUST = {"above_justified_by": ["New capacity", "Acquisitions"], "below_justified_by": ["Project delays"]}
RNG = reconcile.top_down_range(0.09, 0.10, 0.11, -0.01)      # 8% to 10%


def test_note_inside_above_below():
    inside = reconcile.reconciliation_note("Co", "Utilities", 0.09, RNG, JUST)
    assert "inside the range" in inside and "Possible meaning" in inside
    above = reconcile.reconciliation_note("Co", "Utilities", 0.13, RNG, JUST)
    assert "above the range by 3.0 percentage points" in above and "New capacity; Acquisitions" in above
    below = reconcile.reconciliation_note("Co", "Utilities", 0.05, RNG, JUST)
    assert "below the range by 3.0 percentage points" in below and "Project delays" in below


def test_note_never_makes_a_call():
    for x in (0.05, 0.09, 0.15):
        text = reconcile.reconciliation_note("Co", "Utilities", x, RNG, JUST).lower()
        assert not any(w in text for w in ("buy", "sell", "undervalued", "overvalued", "should invest", "proves"))
        assert "hypothesis" in text or "possible meaning" in text


# ----------------------------------------------------------------- correlations
def daily_from_monthly_returns(r, start="2020-01-31", base=100.0):
    """Daily-frequency series whose month-end values follow monthly returns r (one point per month end)."""
    idx = pd.date_range(start, periods=len(r) + 1, freq="ME")
    vals = base * np.cumprod(np.r_[1.0, 1.0 + np.asarray(r)])
    return pd.Series(vals, index=idx)


def test_monthly_change_for_prices_and_rates():
    p = daily_from_monthly_returns([0.10, -0.05])
    assert monthly_vals(reconcile.monthly_change(p, rate=False)) == pytest.approx([0.10, -0.05])
    rate = pd.Series([4.0, 4.5, 4.25], index=pd.date_range("2024-01-31", periods=3, freq="ME"))
    assert monthly_vals(reconcile.monthly_change(rate, rate=True)) == pytest.approx([0.5, -0.25])


def monthly_vals(s):
    return list(s.values)


def test_perfect_link_is_found_and_random_is_noise():
    rng = np.random.default_rng(7)
    f_ret = rng.normal(0, 0.05, 60)
    factor = daily_from_monthly_returns(f_ret)
    stock = daily_from_monthly_returns(2.0 * f_ret)                   # moves exactly twice the factor
    out = reconcile.factor_correlations(stock, {"brent": (factor, False)})
    assert out.loc["brent", "corr"] == pytest.approx(1.0, abs=1e-9)
    assert out.loc["brent", "n"] == 60 and out.loc["brent", "reading"] == "positive hint"
    assert out.loc["brent", "noise_band"] == pytest.approx(2 / np.sqrt(60))
    unrelated = daily_from_monthly_returns(rng.normal(0, 0.05, 60))
    out2 = reconcile.factor_correlations(stock, {"brent": (unrelated, False)})
    assert out2.loc["brent", "reading"] == "indistinguishable from noise"


def test_negative_link_and_rate_difference():
    rng = np.random.default_rng(3)
    d = rng.normal(0, 0.25, 60)                                      # monthly change in a rate, in points
    idx = pd.date_range("2020-01-31", periods=61, freq="ME")
    rate = pd.Series(5 + np.r_[0.0, np.cumsum(d)], index=idx)
    stock = daily_from_monthly_returns(-0.1 * d)                      # falls when the rate rises
    out = reconcile.factor_correlations(stock, {"in_repo": (rate, True)})
    assert out.loc["in_repo", "corr"] == pytest.approx(-1.0, abs=1e-9) and out.loc["in_repo", "reading"] == "negative hint"


def test_beyond_market_removes_the_market_effect():
    rng = np.random.default_rng(11)
    m = rng.normal(0, 0.04, 60)
    f = 0.8 * m + rng.normal(0, 0.02, 60)                             # factor is partly the market
    stock_ret = 1.2 * m + rng.normal(0, 0.01, 60)                     # market-driven plus its own noise
    out = reconcile.factor_correlations(daily_from_monthly_returns(stock_ret),
                                        {"copper": (daily_from_monthly_returns(f), False)},
                                        market_daily=daily_from_monthly_returns(m))
    assert out.loc["copper", "corr"] > 0.5                           # looks linked on the surface
    band = out.loc["copper", "noise_band"]
    assert abs(out.loc["copper", "corr_beyond_market"]) < band       # nothing left once the market is removed
    assert out.loc["copper", "reading"] == "indistinguishable from noise"


def test_short_history_is_not_reported():
    f = daily_from_monthly_returns(np.random.default_rng(1).normal(0, 0.05, 20))
    out = reconcile.factor_correlations(f, {"x": (f, False)}, min_obs=36)
    assert np.isnan(out.loc["x", "corr"]) and out.loc["x", "reading"] == "not enough monthly history"
