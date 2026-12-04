"""Phase 1 tests. Every expected value below is calculated by hand from FRAME.

FRAME (Rs crore), two years:
2025: rev 1000, GP 400, COGS 600, SGA 100, dep 50, EBITDA 250, EBIT 200, int 20, PBT 180, tax 45, NI 135,
      equity 800, debt 200 (LT 150), TA 1500, CA 500, CL 300, cash 100, recv 100, inv 150, pay 90, PPE 700,
      TL 700, RE 500, CFO 160, capex -120, repaid 30, shares 10
2026: rev 1200, GP 510, COGS 690, SGA 120, dep 60, EBITDA 300, EBIT 240, int 20, PBT 220, tax 55, NI 165,
      equity 950, debt 180 (LT 120), TA 1700, CA 600, CL 320, cash 150, recv 150, inv 180, pay 100, PPE 760,
      TL 750, RE 640, CFO 200, capex -150, repaid 40, shares 10
"""
import numpy as np
import pandas as pd
import pytest

from er import fetch, interpret, metrics, scores
from er.schema import COLUMNS

ROWS = {
    2025: dict(revenue=1000, gross_profit=400, cogs=600, sga=100, depreciation=50, ebitda=250, ebit=200,
               interest=20, pretax_income=180, tax=45, net_income=135, equity=800, debt=200, long_term_debt=150,
               total_assets=1500, current_assets=500, current_liabilities=300, cash=100, receivables=100,
               inventory=150, payables=90, ppe=700, total_liabilities=700, retained_earnings=500, cfo=160,
               capex=-120, debt_repayment=-30, shares_out=10),
    2026: dict(revenue=1200, gross_profit=510, cogs=690, sga=120, depreciation=60, ebitda=300, ebit=240,
               interest=20, pretax_income=220, tax=55, net_income=165, equity=950, debt=180, long_term_debt=120,
               total_assets=1700, current_assets=600, current_liabilities=320, cash=150, receivables=150,
               inventory=180, payables=100, ppe=760, total_liabilities=750, retained_earnings=640, cfo=200,
               capex=-150, debt_repayment=-40, shares_out=10),
}


def frame(**override_2026):
    df = pd.DataFrame(ROWS).T.reindex(columns=COLUMNS).astype(float)
    for k, v in override_2026.items():
        df.loc[2026, k] = v
    return df


# ---------------------------------------------------------------- metrics
def test_roic_uses_effective_tax():
    m = metrics.build(frame())
    assert m.loc[2026, "tax_rate"] == pytest.approx(55 / 220)           # 0.25
    assert m.loc[2026, "nopat"] == pytest.approx(240 * 0.75)            # 180
    assert m.loc[2026, "roic"] == pytest.approx(180 / (950 + 180 - 150))  # 180/980


def test_tax_falls_back_to_statutory_when_missing():
    df = frame()
    df[["tax", "pretax_income"]] = np.nan
    assert metrics.build(df).loc[2026, "tax_rate"] == pytest.approx(metrics.STATUTORY_TAX)


def test_incremental_roce():
    # dEBIT 40, capital employed 1380 - 1200 = 180
    assert metrics.build(frame()).loc[2026, "incremental_roce"] == pytest.approx(40 / 180)


def test_cash_quality_ratios():
    m = metrics.build(frame())
    assert m.loc[2026, "cfo_to_ebitda"] == pytest.approx(200 / 300)
    assert m.loc[2026, "capex_to_depreciation"] == pytest.approx(150 / 60)
    # NWC 2026 = 150+180-100 = 230, 2025 = 100+150-90 = 160, change 70
    assert m.loc[2026, "reinvestment_rate"] == pytest.approx((150 - 60 + 70) / 180)


def test_leverage_ratios():
    m = metrics.build(frame())
    assert m.loc[2026, "net_debt_to_ebitda"] == pytest.approx(30 / 300)
    assert m.loc[2026, "dscr"] == pytest.approx(300 / (20 + 40))


def test_working_capital_days():
    m = metrics.build(frame())
    assert m.loc[2026, "debtor_days"] == pytest.approx(150 / 1200 * 365)   # 45.625
    assert m.loc[2026, "inventory_days"] == pytest.approx(180 / 690 * 365)
    assert m.loc[2026, "payable_days"] == pytest.approx(100 / 690 * 365)
    assert m.loc[2026, "cash_conversion_cycle"] == pytest.approx(
        150 / 1200 * 365 + 180 / 690 * 365 - 100 / 690 * 365)


def test_missing_inputs_give_nan_not_a_guess():
    df = frame()
    df["receivables"] = np.nan
    assert np.isnan(metrics.build(df).loc[2026, "debtor_days"])


def test_fcf_yield():
    assert metrics.fcf_yield(50, 1000) == pytest.approx(0.05)
    assert np.isnan(metrics.fcf_yield(50, 0))


# ------------------------------------------------------------- Piotroski
def test_piotroski_all_nine_pass():
    r = scores.piotroski(frame())
    assert r["score"] == 9 and r["available"] == 9 and r["band"].startswith("Strong")


def test_piotroski_counts_failures():
    # more shares and CFO below NI: two tests fail
    r = scores.piotroski(frame(shares_out=11, cfo=100))
    assert r["score"] == 7 and r["available"] == 9


def test_piotroski_missing_data_is_not_scored():
    r = scores.piotroski(frame(gross_profit=np.nan))
    assert r["available"] == 8 and r["score"] == 8 and r["band"].startswith("Incomplete")


# ---------------------------------------------------------------- Altman
def test_altman_z_book_equity():
    # X1 280/1700, X2 640/1700, X3 240/1700, X4 950/750, X5 1200/1700
    expected = 1.2 * 280 / 1700 + 1.4 * 640 / 1700 + 3.3 * 240 / 1700 + 0.6 * 950 / 750 + 1200 / 1700
    r = scores.altman_z(frame())
    assert r["z"] == pytest.approx(expected) and expected == pytest.approx(2.65647, abs=1e-4)
    assert r["zone"].startswith("Grey") and r["x4_basis"] == "book equity"


def test_altman_uses_market_cap_when_given():
    r = scores.altman_z(frame(), market_cap=1500)
    expected = 1.2 * 280 / 1700 + 1.4 * 640 / 1700 + 3.3 * 240 / 1700 + 0.6 * 1500 / 750 + 1200 / 1700
    assert r["z"] == pytest.approx(expected) and r["zone"].startswith("Safe")


def test_altman_warns_for_banks():
    r = scores.altman_z(frame(), sector="Financial Services")
    assert "not meaningful for banks" in r["warning"]
    assert scores.altman_z(frame(), sector="Consumer Cyclical")["warning"] == ""


# --------------------------------------------------------------- Beneish
def test_beneish_indices_and_score():
    r = scores.beneish_m(frame())
    i = r["indices"]
    assert i["DSRI"] == pytest.approx(1.25)
    assert i["GMI"] == pytest.approx(0.4 / 0.425)
    assert i["AQI"] == pytest.approx(1.0)
    assert i["SGI"] == pytest.approx(1.2)
    assert i["DEPI"] == pytest.approx((50 / 750) / (60 / 820))
    assert i["SGAI"] == pytest.approx(1.0)
    assert i["LVGI"] == pytest.approx((440 / 1700) / (450 / 1500))
    assert i["TATA"] == pytest.approx(-35 / 1700)
    assert r["m"] == pytest.approx(-2.1643, abs=1e-3)
    assert r["flag"].startswith("Below")


def test_beneish_flags_aggressive_pattern():
    # receivables ballooning while cash lags profit
    r = scores.beneish_m(frame(receivables=400, cfo=-100))
    assert r["m"] > scores.BENEISH_THRESHOLD and r["flag"].startswith("Above")


def test_beneish_reports_missing_inputs():
    r = scores.beneish_m(frame(sga=np.nan))
    assert np.isnan(r["m"]) and "sga" in r["missing"]


# ----------------------------------------------------------------- Sloan
def test_sloan_accruals():
    r = scores.sloan_accruals(frame())
    assert r["ratio"] == pytest.approx(-35 / 1600) and r["reading"].startswith("Normal")
    high = scores.sloan_accruals(frame(cfo=-100))   # (165+100)/1600 = 0.166
    assert high["ratio"] == pytest.approx(265 / 1600) and high["reading"].startswith("High")


# ------------------------------------------------------------- interpret
def test_trend_direction_and_tolerance():
    s = pd.Series([0.10, 0.12, 0.15], index=[2024, 2025, 2026])
    assert interpret.trend(s, 3, 0.01)["direction"] == "up"
    assert interpret.trend(s, 3, 0.10)["direction"] == "flat"
    assert interpret.trend(pd.Series([1.0], index=[2026])) is None


def test_interpret_uses_hypothesis_wording_and_both_readings_for_de():
    m = pd.DataFrame({"debt_to_equity": [0.9, 0.7, 0.5]}, index=[2024, 2025, 2026])
    out = interpret.interpret(m)[0]
    assert out["direction"] == "down" and out["tone"] == "depends"
    assert "equity raised after stress" in out["meaning"] and "cash flow" in out["check"]


def test_interpret_skips_missing_metrics():
    m = pd.DataFrame({"roe": [np.nan, np.nan]}, index=[2025, 2026])
    assert interpret.interpret(m) == []


def test_no_verdict_language():
    banned = ("proves", "definitely", "certainly", "guarantee")
    for _, (_, _, _, rules) in interpret.RULES.items():
        for _, meaning, check in rules.values():
            assert not any(b in (meaning + check).lower() for b in banned)


# ----------------------------------------------------------------- fetch
def test_unit_for_inr_and_other():
    assert fetch.unit_for("INR") == (1e7, "Rs crore")
    assert fetch.unit_for("USD")[0] == 1e6


def test_rescale_to_crore():
    df = pd.DataFrame({"revenue": [5e10]}, index=[2026])
    assert fetch.rescale(df, 1e7).loc[2026, "revenue"] == pytest.approx(5000)


def test_fallback_to_snapshot_when_live_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "SNAP_DIR", tmp_path)
    fetch.save_snapshot("TEST.NS", frame(), "Yahoo Finance via yfinance", "2026-11-30", "Rs crore",
                        {"longName": "Test Ltd", "sector": "Industrials", "currency": "INR"})

    def boom(_):
        raise RuntimeError("network down")
    monkeypatch.setattr(fetch._data, "fetch_live", boom)
    r = fetch.fetch_company("test.ns")
    assert r.is_fallback and r.as_of == "2026-11-30" and "did not respond" in r.meta["note"] and "network down" in r.meta["error"]
    assert r.data.loc[2026, "revenue"] == 1200 and r.meta["info"]["longName"] == "Test Ltd"


def test_no_snapshot_no_live_returns_note_not_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "SNAP_DIR", tmp_path)
    monkeypatch.setattr(fetch._data, "fetch_live", lambda t: (_ for _ in ()).throw(RuntimeError("x")))
    r = fetch.fetch_company("NOPE.NS")
    assert r.data is None and "No saved snapshot" in r.meta["note"]
