"""The cost-of-equity inputs and the TCS guidance finding, as they appear on screen (offline)."""
import json
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from er import data, erp, fetch, guidance, macro, reconcile

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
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


def open_showcase(ticker):
    at = AppTest.from_file(APP, default_timeout=180).run()
    name, _ = reconcile.SHOWCASE[ticker]
    at.sidebar.selectbox[0].set_value(f"{name} ({ticker})").run()
    # offline there is no live price, so the Valuation tab asks for one; enter it as a user would
    next(n for n in at.number_input if n.label == "Current market price (Rs)").set_value(500.0).run()
    return at


def test_risk_free_is_locked_and_reduced_once_by_the_default_spread():
    at = open_showcase("HDFCBANK.NS")
    assert not at.exception
    rf = next(n for n in at.number_input if n.label.startswith("Risk-free"))
    snap = macro.load_snapshot_file()
    gross = snap[snap["key"] == "in_gsec10"].sort_values("date").iloc[-1]["value"]
    spread = erp.load_table().loc["india", "default_spread"] * 100
    assert rf.disabled is True
    assert rf.value == pytest.approx(gross - spread, abs=0.01)                      # e.g. 7.38 - 1.87 = 5.51


def test_hdfc_erp_comes_from_its_annual_report_revenue_mix():
    at = open_showcase("HDFCBANK.NS")
    e = next(n for n in at.number_input if n.label.startswith("Equity risk premium"))
    assert e.value == pytest.approx(erp.company_erp("HDFCBANK.NS")["erp"] * 100, abs=0.01)     # about 7.06%
    assert any("revenue-weighted from the annual report" in c.value for c in at.caption)
    assert any("How this company's equity risk premium is built" in x.label for x in at.expander)
    assert not [i for i in at.info if "market default" in i.value]                  # no 'default' warning for this company


def test_a_company_without_a_saved_mix_is_told_it_uses_the_default(monkeypatch):
    from er import erp
    monkeypatch.setattr(erp, "load_mixes", lambda *a, **k: {})          # every showcase company now has one, so simulate none
    at = open_showcase("ASIANPAINT.NS")
    e = next(n for n in at.number_input if n.label.startswith("Equity risk premium"))
    assert e.value == pytest.approx(5.5)
    assert [i for i in at.info if "not specific to this company" in i.value]


def test_tcs_guidance_is_a_recorded_finding_not_a_gap():
    doc = guidance.load_guidance("TCS.NS")
    pol = doc["meta"]["policy"]
    assert doc["records"] == [] and pol["page"] == 3 and pol["source_url"].startswith("http")
    assert "don't provide any specific revenue or earnings guidance" in pol["statement"]
    at = open_showcase("TCS.NS")
    assert not at.exception
    assert any("no specific revenue or earnings guidance" in i.value for i in at.info)
