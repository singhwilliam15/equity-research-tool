"""Whole-app smoke tests with every network call switched off.

A stranger opening the link must get a working app even if Yahoo, FRED or the World Bank are down:
the ten showcase companies fall back to saved snapshots and no tab may show a traceback.
"""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from er import data, fetch, reconcile

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LABELS = {t: f"{n} ({t})" for t, (n, _) in reconcile.SHOWCASE.items()}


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


def run(label=None):
    at = AppTest.from_file(APP, default_timeout=180).run()
    if label:
        at.sidebar.selectbox[0].set_value(label).run()
    return at


@pytest.mark.parametrize("ticker", list(LABELS))
def test_showcase_company_works_offline(ticker):
    at = run(LABELS[ticker])
    assert not at.exception, [e.value[:200] for e in at.exception]
    assert not [w for w in at.warning if "could not be drawn" in w.value], "a tab failed and was guarded"
    assert len(at.tabs) == (14 if ticker == "HDFCBANK.NS" else 13)          # banks also get a Bank view tab
    assert ("Bank view" in [t.label for t in at.tabs]) == (ticker == "HDFCBANK.NS")
    # the offline state must be announced on screen with the snapshot date, never silent
    assert any("saved snapshot" in w.value.lower() for w in at.warning), "no fallback banner"


def test_no_company_still_shows_macro_tabs():
    at = run("Other: type a ticker")
    assert not at.exception
    assert [t.label for t in at.tabs] == ["Global", "India"]


def test_unknown_ticker_gets_a_plain_message_not_an_error_page():
    at = run("Other: type a ticker")
    at.sidebar.text_input[0].set_value("NOSUCHCO.NS").run()
    assert not at.exception
    assert any("No saved snapshot" in e.value or "Could not get data" in e.value for e in at.error)
