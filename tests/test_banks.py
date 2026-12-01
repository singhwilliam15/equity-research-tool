"""Bank module tests. Expected values are hand-calculated from BANK below.

BANK (Rs crore):
2025: revenue 1000, NII 600, interest income 1500, interest expense 900, opex 400, staff 120, NI 300,
      assets 10000, equity 1200, net loans 6000, investments 2500, borrowings 1000, liabilities 8800
2026: revenue 1100, NII 660, interest income 1600, interest expense 940, opex 420, staff 130, NI 330,
      assets 11000, equity 1300, net loans 6900, investments 2600, borrowings 1100, liabilities 9700
"""
import numpy as np
import pandas as pd
import pytest

from er import banks
from er.schema import COLUMNS

ROWS = {
    2025: dict(revenue=1000, net_interest_income=600, interest_income=1500, interest=900, opex=400, staff_cost=120,
               net_income=300, total_assets=10000, equity=1200, net_loans=6000, investments=2500, debt=1000,
               total_liabilities=8800),
    2026: dict(revenue=1100, net_interest_income=660, interest_income=1600, interest=940, opex=420, staff_cost=130,
               net_income=330, total_assets=11000, equity=1300, net_loans=6900, investments=2600, debt=1100,
               total_liabilities=9700),
}


def bank(**over):
    df = pd.DataFrame(ROWS).T.reindex(columns=COLUMNS).astype(float)
    for k, v in over.items():
        df.loc[2026, k] = v
    return df


# --------------------------------------------------------------------- derived
def test_income_side_proxies():
    d = banks.derive(bank())
    assert d.loc[2026, "non_interest_income"] == pytest.approx(440)           # 1100 - 660
    assert d.loc[2026, "fee_share"] == pytest.approx(0.4)
    assert d.loc[2026, "nii_growth"] == pytest.approx(0.10)                    # 660 / 600
    # earning assets 8500 -> 9500, average 9000
    assert d.loc[2026, "nim_proxy"] == pytest.approx(660 / 9000)
    assert d.loc[2026, "yield_proxy"] == pytest.approx(1600 / 9000)
    assert d.loc[2026, "cost_of_funds_proxy"] == pytest.approx(940 / ((9700 + 8800) / 2))
    assert d.loc[2026, "cost_to_income_proxy"] == pytest.approx(420 / 1100)
    assert d.loc[2026, "staff_share_of_opex"] == pytest.approx(130 / 420)


def test_returns_and_balance_sheet():
    d = banks.derive(bank())
    assert d.loc[2026, "roa"] == pytest.approx(330 / 10500)                    # average assets
    assert d.loc[2026, "roe"] == pytest.approx(330 / 1250)                     # average equity = 26.4%
    assert d.loc[2026, "equity_multiplier"] == pytest.approx(11000 / 1300)
    assert d.loc[2026, "loan_growth"] == pytest.approx(0.15)
    assert d.loc[2026, "loans_to_assets"] == pytest.approx(6900 / 11000)
    assert d.loc[2026, "borrowings_to_liabilities"] == pytest.approx(1100 / 9700)


def test_first_year_uses_closing_balances():
    d = banks.derive(bank())
    assert d.loc[2025, "roe"] == pytest.approx(300 / 1200)
    assert np.isnan(d.loc[2025, "loan_growth"])


def test_structural_break_is_flagged():
    assert banks.break_years(banks.derive(bank())) == []
    assert banks.break_years(banks.derive(bank(total_assets=14000))) == [2026]     # +40% assets in a year


def test_missing_inputs_give_nan_not_a_guess():
    d = banks.derive(bank(net_interest_income=np.nan, net_loans=np.nan))
    assert np.isnan(d.loc[2026, "nim_proxy"]) and np.isnan(d.loc[2026, "loans_to_assets"])


# ------------------------------------------------------------------- valuation
def test_justified_pb_and_implied_roe_round_trip():
    pb = banks.justified_pb(0.15, 0.12, 0.05)
    assert pb == pytest.approx(0.10 / 0.07)                                      # 1.4286
    assert banks.implied_roe(pb, 0.12, 0.05) == pytest.approx(0.15)
    assert np.isnan(banks.justified_pb(0.15, 0.05, 0.05))                        # cost of equity must exceed growth


def test_bank_value_per_share():
    # justified P/B 1.4286 x book 1000 / 10 shares
    assert banks.bank_value_per_share(0.15, 0.12, 0.05, 1000, 10) == pytest.approx(142.857, rel=1e-4)
    assert np.isnan(banks.bank_value_per_share(0.15, 0.12, 0.05, 1000, 0))


def test_starting_roe_cases():
    d = banks.derive(bank())
    c = banks.starting_roe_cases(d)
    assert c["Base"] == pytest.approx(0.264) and c["Bear"] == pytest.approx(0.244) and c["Bull"] == pytest.approx(0.284)


def test_starting_roe_prefers_reported_over_derived():
    d = banks.derive(bank())
    rep = pd.DataFrame({"roe_pct": [np.nan, 14.29]})
    c = banks.starting_roe_cases(d, rep)
    assert c["Base"] == pytest.approx(0.1429) and c["Bear"] == pytest.approx(0.1229) and c["Bull"] == pytest.approx(0.1629)
    assert banks.starting_roe_cases(d, pd.DataFrame({"roe_pct": [np.nan]}))["Base"] == pytest.approx(0.264)   # falls back
    assert np.isnan(banks.latest_reported(None, "roe_pct"))


def test_shipped_hdfc_has_reported_roe_and_roa_with_links():
    r = banks.load_reported("HDFCBANK.NS")
    assert banks.latest_reported(r, "roe_pct") == pytest.approx(0.1429)
    assert banks.latest_reported(r, "roa_pct") == pytest.approx(0.0194)                  # annual report p460
    assert r.loc[r["roe_pct"].notna(), "source_url"].str.startswith("http").all()


# --------------------------------------------------------------------- reported
def test_implied_coverage():
    assert banks.implied_coverage(1.15, 0.38) == pytest.approx(0.77 / 1.15)       # 66.96%
    assert np.isnan(banks.implied_coverage(np.nan, 0.38)) and np.isnan(banks.implied_coverage(0.0, 0.0))


def reported(**kw):
    row = {c: np.nan for c in banks.REPORTED_COLUMNS}
    row.update(period_end=pd.Timestamp("2026-03-31"), gnpa_pct=1.15, nnpa_pct=0.38, source="s",
               source_url="https://x", as_of="2026-04-18", note="", basis="press coverage (secondary)")
    row.update(kw)
    return pd.DataFrame([row])


def test_validate_reported():
    assert banks.validate_reported(reported()) == []
    assert any("source and a link" in p for p in banks.validate_reported(reported(source_url="n/a")))
    assert any("net NPA is above gross" in p for p in banks.validate_reported(reported(gnpa_pct=0.38, nnpa_pct=1.15)))
    assert any("plausible percentage" in p for p in banks.validate_reported(reported(casa_pct=140.0)))


def test_shipped_bank_disclosures_validate_and_are_sourced():
    r = banks.load_reported("HDFCBANK.NS")
    assert r is not None and banks.validate_reported(r) == []
    assert r["gnpa_pct"].notna().sum() >= 4 and (r["period_end"].diff().dropna() >= pd.Timedelta(0)).all()
    assert banks.load_reported("NOBANK.NS") is None


# ---------------------------------------------------------------- interpretation
def test_interpret_bank_uses_hedged_language_and_reported_trend():
    r = banks.load_reported("HDFCBANK.NS")
    items = banks.interpret_bank(banks.derive(bank()), r)
    by = {i["metric"]: i for i in items}
    assert by["gnpa"]["direction"] == "down" and by["gnpa"]["tone"] == "good"          # 1.33% -> 1.11%
    assert "write-offs" in by["gnpa"]["meaning"] and "Check" in by["gnpa"]["check"]
    assert "coverage" in by                                                         # Mar 2026 has GNPA and NNPA
    text = " ".join(i["meaning"] + i["check"] for i in items).lower()
    assert not any(w in text for w in ("proves", "certainly", "guarantee", "buy", "sell"))


def test_trends_start_after_a_structural_break():
    # three years: 2024 assets jump 50%; the trend must not compare 2024's merged ratios with 2023's
    df = pd.DataFrame({2023: ROWS[2025], 2024: ROWS[2025], 2025: ROWS[2026], 2026: ROWS[2026]}).T.reindex(columns=COLUMNS).astype(float)
    df.loc[2024, ["total_assets", "equity", "net_loans"]] = [15000.0, 1800.0, 9000.0]
    df.loc[2025, ["total_assets", "equity", "net_loans"]] = [15500.0, 1900.0, 9400.0]
    df.loc[2026, ["total_assets", "equity", "net_loans"]] = [16500.0, 2000.0, 10000.0]
    d = banks.derive(df)
    assert banks.break_years(d) == [2024]
    items = banks.interpret_bank(d, None, lookback=3)
    roe = next(i for i in items if i["metric"] == "roe")
    assert roe["move"].endswith("over 1 yr")                      # only 2025 -> 2026 are compared


def test_interpret_bank_capital_cushion_text():
    rep = reported(car_pct=18.0)
    cap = [i for i in banks.interpret_bank(banks.derive(bank()), rep) if i["metric"] == "car"][0]
    assert "+6.5 points" in cap["meaning"] and cap["tone"] == "good"                 # 18.0 - 11.5


def test_is_bank_like():
    assert banks.is_bank_like("Financial Services", "Banks - Regional") and not banks.is_bank_like("Technology")
