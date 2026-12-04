"""Every test runs with the network switched off, so a test that forgets to fake a fetch fails at once instead of
waiting for a timeout (and so CI never depends on Yahoo, FRED or the World Bank being up).

A test that needs a fetch swaps in its own fake with monkeypatch; its patch is applied after these and wins."""
import pytest


class NetworkBlocked(RuntimeError):
    pass


def _blocked(*a, **k):
    raise NetworkBlocked("network access is switched off in tests; fake the fetch in the test")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    try:
        import streamlit as st
        st.cache_data.clear()      # no cached result may leak from one test into the next
    except Exception:
        pass
    import requests
    import yfinance
    from er import data as _data, fetch
    monkeypatch.setattr(requests.sessions.Session, "request", _blocked)
    monkeypatch.setattr(yfinance, "Ticker", _blocked)
    monkeypatch.setattr(fetch, "_yf", lambda: type("Blocked", (), {"Ticker": staticmethod(_blocked)})())
    monkeypatch.setattr(_data, "fetch_live", _blocked)
    yield
