"""Banks, NBFCs and insurers are treated separately: classification, NBFC metrics, routing in the app."""
import numpy as np
import pandas as pd
import pytest
import streamlit as st
from pathlib import Path
from streamlit.testing.v1 import AppTest

from er import banks, data, fetch, nbfc
from er.schema import COLUMNS

APP = str(Path(__file__).resolve().parent.parent / "app.py")


# ------------------------------------------------------------- classification
@pytest.mark.parametrize("ticker,sector,industry,expected", [
    ("HDFCBANK.NS", None, None, "bank"),                                   # showcase override works offline
    ("ICICIBANK.NS", "Financial Services", "Banks - Regional", "bank"),
    ("SBIN.NS", "Financial Services", "Banks - Diversified", "bank"),
    ("BAJFINANCE.NS", "Financial Services", "Credit Services", "nbfc"),
    ("LICHSGFIN.NS", "Financial Services", "Mortgage Finance", "nbfc"),
    ("HDFCLIFE.NS", "Financial Services", "Insurance - Life", "insurer"),
    ("ICICIGI.NS", "Financial Services", "Insurance - Diversified", "insurer"),
    ("HDFCAMC.NS", "Financial Services", "Asset Management", "capital_markets"),
    ("XYZ.NS", "Financial Services", "", "other_financial"),
    ("TCS.NS", "Technology", "Information Technology Services", None),
])
def test_classify(ticker, sector, industry, expected):
    assert banks.classify(ticker, sector, industry) == expected


# ---------------------------------------------------------------- NBFC metrics
NBFC = {
    2025: dict(interest_income=1000, interest=400, net_interest_income=600, net_loans=5000, debt=4000, equity=1000,
               total_assets=6000, total_liabilities=5000, net_income=150),
    2026: dict(interest_income=1300, interest=520, net_interest_income=780, net_loans=6500, debt=5200, equity=1150,
               total_assets=7600, total_liabilities=6450, net_income=195),
}


def nbfc_frame():
    return pd.DataFrame(NBFC).T.reindex(columns=COLUMNS).astype(float)


def test_nbfc_spread_and_funding():
    d = nbfc.derive_nbfc(nbfc_frame())
    # average loans 5750, average debt 4600
    assert d.loc[2026, "yield_proxy"] == pytest.approx(1300 / 5750)                      # 22.61%
    assert d.loc[2026, "cost_of_borrowings_proxy"] == pytest.approx(520 / 4600)          # 11.30%
    assert d.loc[2026, "spread_proxy"] == pytest.approx(1300 / 5750 - 520 / 4600)        # 11.30%
    assert d.loc[2026, "nim_proxy"] == pytest.approx(780 / 5750)
    assert d.loc[2026, "loan_growth"] == pytest.approx(0.30) and d.loc[2026, "borrowing_growth"] == pytest.approx(0.30)


def test_nbfc_leverage_and_returns():
    d = nbfc.derive_nbfc(nbfc_frame())
    assert d.loc[2026, "debt_to_equity"] == pytest.approx(5200 / 1150)
    assert d.loc[2026, "equity_multiplier"] == pytest.approx(7600 / 1150)
    assert d.loc[2026, "roa"] == pytest.approx(195 / 6800)                               # average assets (7600 + 6000) / 2
    assert d.loc[2026, "roe"] == pytest.approx(195 / 1075)                               # average equity (1150 + 1000) / 2
    assert d.loc[2026, "borrowings_to_liabilities"] == pytest.approx(5200 / 6450)


def test_nbfc_growth_is_not_mistaken_for_a_merger():
    d = nbfc.derive_nbfc(nbfc_frame())                                                    # assets +26.7%
    assert not d["structural_break"].any()
    big = nbfc_frame()
    big.loc[2026, "total_assets"] = 12000                                                 # +100%
    assert nbfc.derive_nbfc(big)["structural_break"].iloc[-1]


def test_nbfc_has_no_cost_ratios_because_the_yahoo_opex_line_is_unreliable():
    assert not [c for c in nbfc.derive_nbfc(nbfc_frame()).columns if "cost_to_income" in c or "opex" in c]


def test_nbfc_uses_the_15_percent_capital_minimum():
    rep = pd.DataFrame([{**{c: np.nan for c in banks.REPORTED_COLUMNS}, "period_end": pd.Timestamp("2026-03-31"),
                         "car_pct": 21.0}])
    cap = [i for i in nbfc.interpret_nbfc(nbfc.derive_nbfc(nbfc_frame()), rep) if i["metric"] == "car"][0]
    assert "+6.0 points" in cap["meaning"] and "15.0%" in cap["meaning"]                  # 21.0 - 15.0
    bank_cap = [i for i in banks.interpret_bank(banks.derive(nbfc_frame()), rep) if i["metric"] == "car"][0]
    assert "11.5%" in bank_cap["meaning"]


def test_nbfc_interpretation_is_hedged():
    items = nbfc.interpret_nbfc(nbfc.derive_nbfc(nbfc_frame()), None, lookback=1)
    assert items
    text = " ".join(i["meaning"] + i["check"] for i in items).lower()
    assert not any(w in text for w in ("proves", "certainly", "guarantee", "buy", "sell"))


# ------------------------------------------------------------- routing in the app
def fake_company(industry, sector="Financial Services"):
    def f(ticker):
        frame = nbfc_frame().assign(revenue=[900.0, 1100.0], ebitda=np.nan)
        frame.index = [2025, 2026]
        return fetch.Fetched(frame, "2026-12-01", "Test feed", False,
                             {"info": {"longName": "Test Co", "sector": sector, "industry": industry, "currency": "INR",
                                       "currentPrice": 100.0, "sharesOutstanding": 1.0e7},
                              "unit": "Rs crore", "note": "", "divisor": 1e7})
    return f


@pytest.fixture
def offline_app(monkeypatch):
    def down(*a, **k):
        raise RuntimeError("simulated outage")
    monkeypatch.setattr(fetch, "fetch_macro_series", down)
    monkeypatch.setattr(data, "fetch_live", down)
    monkeypatch.setattr(fetch, "fetch_prices", lambda *a, **k: fetch.Fetched(
        None, "2026-12-01", "none", False,
        {"daily": None, "fy": None, "low_52w": float("nan"), "high_52w": float("nan"), "note": "outage"}))
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def open_company(monkeypatch, industry):
    monkeypatch.setattr(fetch, "fetch_company", fake_company(industry))
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.selectbox[0].set_value("Other: type a ticker").run()
    at.sidebar.text_input[0].set_value("TEST.NS").run()
    return at


@pytest.mark.parametrize("industry,tab", [("Credit Services", "NBFC view"), ("Insurance - Life", "Insurer note"),
                                          ("Banks - Regional", "Bank view")])
def test_each_financial_type_gets_its_own_tab(offline_app, monkeypatch, industry, tab):
    at = open_company(monkeypatch, industry)
    assert not at.exception, [e.value[:200] for e in at.exception]
    assert not [w for w in at.warning if "could not be drawn" in w.value]
    labels = [t.label for t in at.tabs]
    assert tab in labels and sum(x in labels for x in ("Bank view", "NBFC view", "Insurer note")) == 1


def test_a_normal_company_gets_no_lender_tab(offline_app, monkeypatch):
    at = open_company(monkeypatch, "Information Technology Services")
    assert not at.exception
    assert not any(x in [t.label for t in at.tabs] for x in ("Bank view", "NBFC view", "Insurer note"))
