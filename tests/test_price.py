"""Latest-price and currency tests. A fake yfinance object stands in for the network."""
import numpy as np
import pandas as pd
import pytest

from er import data as _data, fetch, valuation as v
from er.reconcile import SHOWCASE
from er.schema import COLUMNS

IST = "Asia/Kolkata"


class FakeTicker:
    def __init__(self, fast=None, fast_error=False, minute=None, daily=None, info=None, info_error=False):
        self._fast, self._fast_error, self._minute, self._daily = fast, fast_error, minute, daily
        self._info, self._info_error = info, info_error

    @property
    def fast_info(self):
        if self._fast_error:
            raise RuntimeError("fast_info down")
        return self._fast

    @property
    def info(self):
        if self._info_error:
            raise RuntimeError("info down")
        return self._info or {}

    def history(self, period=None, interval=None, **kw):
        frame = self._minute if interval == "1m" else self._daily
        if frame is None:
            raise RuntimeError("history down")
        return frame


class FakeYF:
    def __init__(self, ticker):
        self._t = ticker

    def Ticker(self, symbol):
        return self._t


def no_snapshot(_):
    return None


def minute_frame(last="2026-12-03 14:32"):
    idx = pd.DatetimeIndex(["2026-12-03 14:30", last]).tz_localize(IST)
    return pd.DataFrame({"Close": [2499.0, 2499.7]}, index=idx)


def daily_frame(closes):
    idx = pd.DatetimeIndex([d for d, _ in closes]).tz_localize(IST)
    return pd.DataFrame({"Close": [c for _, c in closes]}, index=idx)


def test_fast_info_with_a_minute_bar_gives_an_intraday_quote():
    t = FakeTicker(fast={"last_price": 2499.7, "currency": "INR"}, minute=minute_frame())
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price == 2499.7 and q.kind == "intraday" and q.currency == "INR" and q.exchange == "NSE"
    assert q.as_of == pd.Timestamp("2026-12-03 14:32", tz=IST)
    assert "delayed about 15 minutes" in q.source
    assert fetch.price_caption(q) == ("Rs 2,499.70, last traded 3 Dec 2026, 14:32 IST on NSE "
                                      "(Yahoo Finance fast_info (delayed about 15 minutes)).")


def test_fast_info_without_a_minute_bar_uses_todays_date_as_a_close():
    t = FakeTicker(fast={"last_price": 2499.7, "currency": "INR"}, minute=None)
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price == 2499.7 and q.kind == "close" and q.as_of == pd.Timestamp(pd.Timestamp.today().date())
    assert "trade time not available" in fetch.price_caption(q)


def test_daily_history_is_used_when_fast_info_fails():
    t = FakeTicker(fast_error=True, daily=daily_frame([("2026-12-01", 2480.0), ("2026-12-02", 2499.7)]))
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price == 2499.7 and q.kind == "close" and q.as_of == pd.Timestamp("2026-12-02")
    assert fetch.price_caption(q).startswith("Rs 2,499.70, closing price on 2 Dec 2026 (Yahoo Finance")


def test_a_nan_last_close_is_skipped():
    t = FakeTicker(fast_error=True, daily=daily_frame([("2026-12-01", 2480.0), ("2026-12-02", np.nan)]))
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price == 2480.0 and q.as_of == pd.Timestamp("2026-12-01")


def test_info_price_is_used_when_history_fails_and_the_date_is_unknown():
    t = FakeTicker(fast_error=True, info={"currentPrice": 2500.0, "currency": "INR"})
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price == 2500.0 and q.as_of is None and "not known" in q.source
    assert "trade date not known" in fetch.price_caption(q)


class Snap:
    def __init__(self, price, as_of="2026-12-03"):
        self.as_of = as_of
        self.meta = {"info": {"currentPrice": price}, "price_as_of": as_of}


def test_snapshot_price_is_the_last_resort():
    t = FakeTicker(fast_error=True, info_error=True)
    q = fetch.latest_price("TCS.NS", FakeYF(t), lambda _: Snap(2490.0))
    assert q.price == 2490.0 and q.kind == "snapshot" and q.as_of == pd.Timestamp("2026-12-03")
    assert fetch.price_caption(q) == "Rs 2,490.00 from the saved snapshot of 3 Dec 2026, not live."


def test_no_price_anywhere_gives_none_not_zero():
    t = FakeTicker(fast_error=True, info_error=True)
    q = fetch.latest_price("TCS.NS", FakeYF(t), no_snapshot)
    assert q.price is None and q.kind == "none" and fetch.price_caption(q) == ""
    q2 = fetch.latest_price("TCS.NS", FakeYF(FakeTicker(fast={"last_price": 0.0}, daily=daily_frame([("2026-12-01", np.nan)]))), no_snapshot)
    assert q2.price is None                                           # a zero or NaN price is never accepted


def test_one_failing_source_never_stops_the_next():
    class Boom:
        def Ticker(self, s):
            raise RuntimeError("no network")
    q = fetch.latest_price("TCS.NS", Boom(), lambda _: Snap(2490.0))
    assert q.price == 2490.0 and q.kind == "snapshot"


# ------------------------------------------------------------ currency and shares
def test_currency_for_indian_tickers_is_never_unknown():
    assert fetch.currency_for("TCS.NS", {}, None) == "INR"
    assert fetch.currency_for("X.BO", None, None) == "INR"
    assert fetch.currency_for("TCS.NS", {"currency": "usd"}, "EUR") == "USD"          # info wins
    assert fetch.currency_for("AAPL", {}, "USD") == "USD"                              # then fast_info
    assert fetch.currency_for("AAPL", {}, None) is None                                # non-Indian and unknown stays unknown


def _statements():
    df = pd.DataFrame(np.nan, index=[2025, 2026], columns=COLUMNS)
    df["revenue"] = [2.0e12, 2.4e12]                                   # raw rupees, as Yahoo gives them
    df["total_assets"] = [1.0e12, 1.2e12]
    df["shares_out"] = [3_618_087_518.0, 3_618_087_518.0]
    df.attrs["period_ends"] = {2025: "2025-03-31", 2026: "2026-03-31"}
    return df


def test_empty_info_still_gives_rs_crore_and_crore_shares(monkeypatch):
    monkeypatch.setattr(_data, "fetch_live", lambda t: (_statements(), {}))
    monkeypatch.setattr(fetch, "_yf", lambda: FakeYF(FakeTicker(fast_error=True)))      # fast_info down too
    r = fetch.fetch_company("NOSNAPSHOT.NS")
    assert not r.is_fallback and r.meta["unit"] == "Rs crore" and r.meta["divisor"] == 1e7
    assert r.meta["info"]["currency"] == "INR"
    assert r.data["shares_out"].iloc[-1] == pytest.approx(361.8087518)                # 3,618,087,518 raw -> 361.81 crore
    assert r.data["revenue"].iloc[-1] == pytest.approx(240000.0)                      # Rs crore


def test_shares_come_from_info_then_fast_info_then_statements(monkeypatch):
    assert fetch.shares_from_yahoo("TCS.NS", {"sharesOutstanding": 5e9}) == (5e9, "Yahoo info (sharesOutstanding)")
    monkeypatch.setattr(fetch, "_yf", lambda: FakeYF(FakeTicker(fast={"shares": 3.6e9})))
    assert fetch.shares_from_yahoo("TCS.NS", {}) == (3.6e9, "Yahoo fast_info (shares)")
    monkeypatch.setattr(fetch, "_yf", lambda: FakeYF(FakeTicker(fast_error=True)))
    assert fetch.shares_from_yahoo("TCS.NS", {})[0] is None                           # the app then uses the statements' shares_out


def test_fast_info_shares_fill_an_empty_info(monkeypatch):
    monkeypatch.setattr(_data, "fetch_live", lambda t: (_statements(), {}))
    monkeypatch.setattr(fetch, "_yf", lambda: FakeYF(FakeTicker(fast={"shares": 3_618_087_518})))
    r = fetch.fetch_company("NOSNAPSHOT.NS")
    assert r.meta["info"]["sharesOutstanding"] / r.meta["divisor"] == pytest.approx(361.8087518)
    assert r.meta["shares_source"] == "Yahoo fast_info (shares)"


# ------------------------------------------------------------ the app's offline behaviour
def _offline(monkeypatch):
    def boom(ticker):
        raise RuntimeError("network off")
    monkeypatch.setattr(_data, "fetch_live", boom)
    monkeypatch.setattr(fetch, "_yf", lambda: type("Y", (), {"Ticker": staticmethod(lambda s: (_ for _ in ()).throw(RuntimeError("off")))})())


def test_every_showcase_company_has_a_snapshot_price_offline(monkeypatch):
    _offline(monkeypatch)
    for t in SHOWCASE:
        q = fetch.latest_price(t)
        assert q.price and q.price > 0 and q.kind == "snapshot", t
        assert "saved snapshot" in fetch.price_caption(q) and q.as_of is not None
        r = fetch.fetch_company(t)
        assert r.meta["unit"] == "Rs crore" and r.meta["info"]["currency"] == "INR" and r.meta["divisor"] == 1e7
        shares = r.meta["info"]["sharesOutstanding"] / r.meta["divisor"]
        assert 1 < shares < 5000, (t, shares)                                          # crore, not millions


def test_valuation_page_opens_with_a_snapshot_price_and_caption_offline(monkeypatch):
    from streamlit.testing.v1 import AppTest
    _offline(monkeypatch)
    from pathlib import Path
    app = str(Path(__file__).resolve().parent.parent / "app.py")
    at = AppTest.from_file(app, default_timeout=240)
    at.run()
    sel = at.sidebar.selectbox[0]
    sel.select(next(o for o in sel.options if "(TCS.NS)" in o)).run()
    assert not at.exception
    prices = [n for n in at.number_input if n.label == "Current market price (Rs)"]
    assert prices and prices[0].value > 0
    caps = " ".join(c.value for c in at.caption)
    assert "saved snapshot" in caps and "Rs crore" in caps
    assert not any("could not be drawn" in w.value for w in at.warning)


def test_peer_price_comes_from_the_quote_function():
    from er import peers

    class R:
        data = pd.DataFrame({"net_income": [50.0], "equity": [400.0], "revenue": [1000.0], "ebitda": [200.0],
                             "ebit": [150.0], "debt": [100.0], "cash": [50.0], "shares_out": [10.0]}, index=[2026])
        meta = {"info": {}, "divisor": 10.0, "period_ends": {2025: "2025-03-31", 2026: "2026-03-31"}}   # no price, no shares in info
        is_fallback, as_of = False, "2026-12-03"
    quote = fetch.Quote(100.0, pd.Timestamp("2026-12-03"), "saved snapshot of 2026-12-03", "snapshot", "INR", "NSE")
    table, warns, notes = peers.peer_multiples(["X.NS"], lambda t: R(), lambda t: quote)
    assert table.loc["X.NS", "pe"] == pytest.approx(20.0)                              # mcap 100 x 10 = 1000 / NI 50
    assert any("saved snapshot" in n for n in notes) and not warns
