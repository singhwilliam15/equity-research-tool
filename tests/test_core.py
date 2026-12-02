import numpy as np
import pandas as pd
import pytest
from er import data, metrics, valuation

SAMPLE = "sample_data/sample_company.csv"


def load():
    return data.load_upload(open(SAMPLE))


def test_upload_schema():
    df = load()
    assert df.index[0] == 2019 and df.index[-1] == 2026
    assert list(df.columns) == data.COLUMNS


def test_upload_needs_year(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("revenue\n1\n")
    with pytest.raises(ValueError):
        data.load_upload(open(p))


def test_metrics_known_values():
    df = load()
    m = metrics.build(df)
    assert m.loc[2026, "ebitda_margin"] == pytest.approx(300 / 1850)
    assert m.loc[2026, "roce"] == pytest.approx(246 / (1930 - 410))
    assert m.loc[2026, "fcf"] == pytest.approx(190 - 150)
    assert m.loc[2026, "debt_to_equity"] == pytest.approx(190 / 1290)
    avg_eq = (1290 + 1150) / 2
    assert m.loc[2026, "roe"] == pytest.approx(176 / avg_eq)


def test_dupont_identity():
    df = load()
    m = metrics.build(df)
    # Phase 6 step 1: all DuPont parts use average balances, so they multiply to the ROE shown (average equity)
    prod = m["net_margin"] * m["asset_turnover"] * m["equity_multiplier"]
    assert np.allclose(m["roe"], prod)


def test_cagr():
    s = pd.Series([100, 121], index=[2024, 2026])
    assert metrics.cagr(s) == pytest.approx(0.10)
    assert np.isnan(metrics.cagr(pd.Series([0, 5], index=[2024, 2026])))


def test_dcf_flat_perpetuity():
    # zero stage-1 growth, terminal growth 0: value = FCF / r
    v = valuation.dcf_per_share(100, 0.0, 5, 0.0, 0.10, 0, 1)
    assert v == pytest.approx(1000, rel=1e-6)


def test_dcf_rejects_bad_rates():
    with pytest.raises(ValueError):
        valuation.dcf_per_share(100, 0.05, 5, 0.12, 0.10, 0, 1)


def test_merge_upload_wins():
    live = pd.DataFrame({"revenue": [1.0, 2.0]}, index=[2025, 2026])
    up = pd.DataFrame({"revenue": [9.0, np.nan, ]}, index=[2025, 2024])
    out = data.merge_preferring_upload(live, up)
    assert out.loc[2025, "revenue"] == 9.0 and out.loc[2026, "revenue"] == 2.0


def test_yfinance_frame_mapping():
    cols = pd.to_datetime(["2026-03-31", "2025-03-31"])
    inc = pd.DataFrame([[200.0, 180.0], [40.0, 35.0], [30.0, 26.0], [20.0, 17.0], [2.0, 2.0]],
                       index=["Total Revenue", "EBITDA", "EBIT", "Net Income", "Interest Expense"], columns=cols)
    bal = pd.DataFrame([[100.0, 90.0], [20.0, 20.0], [150.0, 140.0], [30.0, 28.0], [10.0, 9.0]],
                       index=["Stockholders Equity", "Total Debt", "Total Assets", "Current Liabilities",
                              "Cash And Cash Equivalents"], columns=cols)
    cf = pd.DataFrame([[25.0, 22.0], [-12.0, -10.0]], index=["Operating Cash Flow", "Capital Expenditure"], columns=cols)
    out = data.from_yfinance_frames(inc, bal, cf)
    assert list(out.index) == [2025, 2026]
    assert out.loc[2026, "revenue"] == 200.0 and out.loc[2026, "capex"] == -12.0


def test_red_flags_fire():
    df = load()
    df.loc[2026, "cfo"] = 10
    df.loc[2025, "cfo"] = 10
    df.loc[2024, "cfo"] = 10
    m = metrics.build(df)
    assert any("70%" in f for f in metrics.red_flags(df, m))
