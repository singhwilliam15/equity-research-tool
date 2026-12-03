"""Single entry point for company data. Always says where numbers came from.

fetch_company() never raises for a data problem. If Yahoo fails it falls back to the
saved snapshot in data/snapshots/companies/<ticker>.csv and marks is_fallback=True.
If there is no snapshot either, data is None and `note` explains what happened.
"""
from __future__ import annotations
from datetime import date
from pathlib import Path
from typing import NamedTuple
import numpy as np
import pandas as pd

from . import data as _data
from .schema import COLUMNS

SNAP_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "companies"
HISTORY_DIR = Path(__file__).resolve().parent.parent / "data" / "history"
INR_CRORE = 1e7
MILLION = 1e6


class Fetched(NamedTuple):
    data: pd.DataFrame | None
    as_of: str          # date the data was pulled / saved (ISO)
    source: str
    is_fallback: bool
    meta: dict          # info (name, price, sector...), unit label, note


INDIAN_SUFFIXES = (".NS", ".BO")


def _yf():
    """The yfinance module. One place to import it, so tests can swap in a fake with no network."""
    import yfinance
    return yfinance


def currency_for(ticker: str, info: dict | None, fast_info_currency: str | None) -> str | None:
    """Currency of the listing: info["currency"], else the fast_info currency, else INR for .NS and .BO tickers.
    Yahoo often returns an empty info on cloud hosts, so an Indian ticker must never come out unknown."""
    for c in ((info or {}).get("currency"), fast_info_currency):
        if c:
            return str(c).upper()
    return "INR" if ticker.strip().upper().endswith(INDIAN_SUFFIXES) else None


class Quote(NamedTuple):
    price: float | None
    as_of: pd.Timestamp | None     # time of the trade, in Asia/Kolkata for Indian listings; None when not known
    source: str                    # e.g. "Yahoo Finance fast_info (delayed about 15 minutes)"
    kind: str                      # "intraday" | "close" | "snapshot" | "none"
    currency: str | None
    exchange: str = ""             # "NSE" | "BSE" | ""


def _get(obj, key):
    """Value from a dict-like or attribute-style object (yfinance's fast_info supports both)."""
    try:
        return obj[key]
    except Exception:
        return getattr(obj, key, None)


def _positive(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if x > 0 and not np.isnan(x) else None


def _exchange(ticker: str) -> str:
    t = ticker.upper()
    return "NSE" if t.endswith(".NS") else "BSE" if t.endswith(".BO") else ""


def _to_local(ts, ticker: str) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if _exchange(ticker):
        ts = ts.tz_localize("Asia/Kolkata") if ts.tzinfo is None else ts.tz_convert("Asia/Kolkata")
    return ts


def latest_price(ticker: str, yf_module=None, snapshot_loader=None) -> Quote:
    """The most recent traded price the app can get, with the time it was traded.

    Sources, first positive price wins; each is wrapped so one failing never stops the next:
      1. fast_info last_price (time from the latest 1-minute bar when that call works, else today's date, kind "close")
      2. daily history, last non-NaN close and its date (kind "close")
      3. info currentPrice / regularMarketPrice (trade date unknown)
      4. the saved snapshot's price and date (kind "snapshot")
    Otherwise price None, kind "none". `yf_module` and `snapshot_loader` exist so tests need no network."""
    ticker = ticker.strip().upper()
    ex = _exchange(ticker)
    ccy = currency_for(ticker, None, None)
    try:
        yf = yf_module or _yf()
        t = yf.Ticker(ticker)
    except Exception:
        t = None
    if t is not None:
        try:                                                                  # 1. fast_info
            fi = t.fast_info
            price = _positive(_get(fi, "last_price"))
            fi_ccy = _get(fi, "currency")
            ccy = currency_for(ticker, None, fi_ccy)
            if price:
                try:
                    h = t.history(period="1d", interval="1m")["Close"].dropna()
                    if h.empty:
                        raise ValueError("no intraday rows")
                    return Quote(price, _to_local(h.index[-1], ticker), "Yahoo Finance fast_info (delayed about 15 minutes)",
                                 "intraday", ccy, ex)
                except Exception:
                    return Quote(price, pd.Timestamp(date.today()), "Yahoo Finance fast_info, trade time not available",
                                 "close", ccy, ex)
        except Exception:
            pass
        try:                                                                  # 2. daily history
            c = t.history(period="5d", interval="1d")["Close"].dropna()
            c = c[c > 0]
            if not c.empty:
                return Quote(float(c.iloc[-1]), pd.Timestamp(c.index[-1]).tz_localize(None).normalize(),
                             "Yahoo Finance daily history", "close", ccy, ex)
        except Exception:
            pass
        try:                                                                  # 3. info
            info = t.info or {}
            price = _positive(info.get("currentPrice")) or _positive(info.get("regularMarketPrice"))
            if price:
                return Quote(price, None, "Yahoo Finance info, trade date not known", "close", currency_for(ticker, info, ccy), ex)
        except Exception:
            pass
    try:                                                                      # 4. saved snapshot
        snap = (snapshot_loader or load_snapshot)(ticker)
        price = _positive(((snap.meta or {}).get("info") or {}).get("currentPrice")) if snap is not None else None
        if price:
            when = snap.meta.get("price_as_of") or snap.as_of
            return Quote(price, pd.Timestamp(when), f"saved snapshot of {when}", "snapshot", ccy, ex)
    except Exception:
        pass
    return Quote(None, None, "no price available", "none", ccy, ex)


def fmt_day(ts) -> str:
    """'3 Dec 2026' on every platform (strftime's %-d does not exist on Windows)."""
    ts = pd.Timestamp(ts)
    return f"{ts.day} {ts:%b %Y}"


def price_caption(q: Quote) -> str:
    """One line saying what the price is and when it was traded. Empty for kind "none" (the app shows an info box)."""
    if q.price is None or q.kind == "none":
        return ""
    sym = "Rs" if (q.currency or "").upper() == "INR" else (q.currency or "")
    p = f"{sym} {q.price:,.2f}".strip()
    if q.kind == "snapshot":
        return f"{p} from the saved snapshot of {fmt_day(q.as_of)}, not live." if q.as_of is not None else f"{p} from a saved snapshot, not live."
    if q.kind == "intraday":
        on = f" on {q.exchange}" if q.exchange else ""
        zone = " IST" if q.exchange else ""
        return f"{p}, last traded {fmt_day(q.as_of)}, {q.as_of:%H:%M}{zone}{on} ({q.source})."
    if q.as_of is None:
        return f"{p}, latest price with the trade date not known ({q.source})."
    if "time not available" in q.source:
        return f"{p}, latest price as of {fmt_day(q.as_of)}, trade time not available ({q.source})."
    return f"{p}, closing price on {fmt_day(q.as_of)} ({q.source})."


def shares_from_yahoo(ticker: str, info: dict | None, yf_module=None) -> tuple[float | None, str]:
    """Raw shares outstanding: info["sharesOutstanding"], else fast_info["shares"]. Returns (value, where it came from)."""
    v = _positive((info or {}).get("sharesOutstanding"))
    if v:
        return v, "Yahoo info (sharesOutstanding)"
    try:
        yf = yf_module or _yf()
        v = _positive(_get(yf.Ticker(ticker).fast_info, "shares"))
        if v:
            return v, "Yahoo fast_info (shares)"
    except Exception:
        pass
    return None, ""


def unit_for(currency: str | None) -> tuple[float, str]:
    """Divisor and label so money columns are in Rs crore (INR) or millions (other)."""
    if (currency or "").upper() == "INR":
        return INR_CRORE, "Rs crore"
    return MILLION, f"{currency or 'currency'} million"


def rescale(df: pd.DataFrame, divisor: float) -> pd.DataFrame:
    """Divide every column by `divisor` (money and share counts share one scale)."""
    return df / divisor


def snapshot_path(ticker: str) -> Path:
    return SNAP_DIR / f"{ticker.upper()}.csv"


def save_snapshot(ticker: str, df: pd.DataFrame, source: str, as_of: str, unit: str, info: dict,
                  period_ends: dict | None = None, fx_text: str = "") -> Path:
    out = df.copy()
    out.index.name = "year"
    out["source"], out["as_of"], out["unit"] = source, as_of, unit
    out["name"] = info.get("longName") or ""
    out["sector"] = info.get("sector") or ""
    out["industry"] = info.get("industry") or ""
    out["currency"] = info.get("currency") or ""
    # price and share count (raw units) as of the snapshot date, so peer multiples work offline
    out["price"] = info.get("currentPrice") or info.get("regularMarketPrice") or float("nan")
    out["price_as_of"] = info.get("price_as_of") or (as_of if out["price"].notna().any() else "")
    out["shares_raw"] = info.get("sharesOutstanding") or float("nan")
    out["period_end"] = [(period_ends or {}).get(int(y), "") for y in out.index]
    out["fx_note"] = fx_text or ""
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    p = snapshot_path(ticker)
    out.to_csv(p)
    return p


def update_snapshot_quote(ticker: str, quote: Quote, shares_raw: float | None = None) -> Path:
    """Patch an existing snapshot with a dated price (and share count), leaving every statement figure untouched."""
    p = snapshot_path(ticker)
    raw = pd.read_csv(p)
    if quote.price:
        raw["price"] = float(quote.price)
        raw["price_as_of"] = (quote.as_of.isoformat() if quote.as_of is not None else date.today().isoformat())
    if shares_raw:
        raw["shares_raw"] = float(shares_raw)
    raw.to_csv(p, index=False)
    return p


def load_snapshot(ticker: str) -> Fetched | None:
    p = snapshot_path(ticker)
    if not p.exists():
        return None
    raw = pd.read_csv(p).set_index("year")
    first = raw.iloc[0]
    df = raw.reindex(columns=COLUMNS).astype(float)
    meta = {"info": {"longName": first.get("name") if pd.notna(first.get("name")) else None,
                     "sector": first.get("sector") if pd.notna(first.get("sector")) else None,
                     "industry": first.get("industry") if pd.notna(first.get("industry")) else None,
                     "currency": first.get("currency") if pd.notna(first.get("currency")) else None},
            "unit": first.get("unit", ""), "note": ""}
    if "period_end" in raw.columns:
        meta["period_ends"] = {int(y): str(v) for y, v in raw["period_end"].items() if pd.notna(v) and str(v)}
    if pd.notna(first.get("fx_note")) and str(first.get("fx_note")):
        meta["fx_note"] = str(first["fx_note"])
    if pd.notna(first.get("price")):
        meta["info"]["currentPrice"] = float(first["price"])
        pa = first.get("price_as_of")
        meta["price_as_of"] = str(pa) if pd.notna(pa) and str(pa) else str(first["as_of"])
    if pd.notna(first.get("shares_raw")):
        meta["info"]["sharesOutstanding"] = float(first["shares_raw"])
    meta["info"]["currency"] = currency_for(ticker, meta["info"], None)
    meta["divisor"] = unit_for(meta["info"]["currency"])[0]
    return Fetched(df, str(first["as_of"]), str(first["source"]), True, meta)


def load_history(ticker: str, directory: Path | None = None, unit: str | None = None):
    """Older years saved by hand from annual reports: data/history/<TICKER>.csv.

    Same columns as the upload template plus `source`, `as_of` (and `unit`). Returns (frame, description) or None.
    A file whose unit differs from the company's unit is ignored, never converted.
    """
    p = Path(directory or HISTORY_DIR) / f"{ticker.upper()}.csv"
    if not p.exists():
        return None
    raw = pd.read_csv(p)
    if "year" not in raw.columns:
        return None
    if unit and "unit" in raw.columns and raw["unit"].notna().any() and (raw["unit"].dropna().astype(str) != unit).any():
        return None
    raw = raw.set_index("year").sort_index()
    df = raw.reindex(columns=COLUMNS).astype(float).dropna(how="all")
    if df.empty:
        return None
    srcs = sorted({str(s) for s in raw.get("source", pd.Series(dtype=object)).dropna()})
    asof = sorted({str(s) for s in raw.get("as_of", pd.Series(dtype=object)).dropna()})
    desc = (f"history file data/history/{ticker.upper()}.csv, years {int(df.index[0])} to {int(df.index[-1])}"
            + (f" ({srcs[0]}" + (f" and {len(srcs) - 1} more" if len(srcs) > 1 else "") + ")" if srcs else "")
            + (f", entered {asof[-1]}" if asof else ""))
    return df, desc


def merge_history(df: pd.DataFrame, history: pd.DataFrame | None) -> pd.DataFrame:
    """History goes underneath: live or snapshot values win wherever both have one."""
    if history is None or history.empty:
        return df
    return df.combine_first(history).sort_index()[list(df.columns)]


def convert_currency(raw: pd.DataFrame, period_ends: dict, fx_daily: pd.Series) -> pd.DataFrame:
    """Statements in another currency, restated at `fx_daily` (units of the price currency per unit of statement currency).

    Balance-sheet lines use the rate on the last trading day on or before the period end; income and cash-flow
    lines use the average daily rate over the 12 months to the period end. Share counts are not money and are
    not converted. A year without a period-end date is left as NaN, never guessed."""
    from .data import _STMT
    fx = fx_daily.dropna().copy()
    fx.index = pd.DatetimeIndex(fx.index).tz_localize(None).normalize()
    out = raw.copy()
    for year in out.index:
        end = period_ends.get(int(year))
        if end is None:
            out.loc[year, :] = np.nan
            continue
        end = pd.Timestamp(end)
        upto = fx[fx.index <= end]
        window = fx[(fx.index > end - pd.Timedelta(days=365)) & (fx.index <= end)]
        if upto.empty or window.empty or upto.index[-1] < end - pd.Timedelta(days=10):
            out.loc[year, :] = np.nan
            continue
        end_rate, avg_rate = float(upto.iloc[-1]), float(window.mean())
        for col in out.columns:
            if col == "shares_out":
                continue
            out.loc[year, col] = raw.loc[year, col] * (end_rate if _STMT.get(col) == "balance" else avg_rate)
    return out


def fx_note(stmt_ccy: str, price_ccy: str) -> str:
    return (f"Yahoo reports this company's statements in {stmt_ccy} while its price is in {price_ccy}. They are converted to "
            f"{price_ccy} using {stmt_ccy}/{price_ccy} (Yahoo {stmt_ccy}{price_ccy}=X): the rate at each fiscal year end for "
            "balance-sheet lines and the 12-month average rate for income and cash-flow lines. Check against the "
            f"company's own {price_ccy} reporting.")


def fetch_fx(stmt_ccy: str, price_ccy: str) -> pd.Series:
    import yfinance as yf
    s = yf.Ticker(f"{stmt_ccy}{price_ccy}=X").history(period="max", auto_adjust=False)["Close"].dropna()
    if s.empty:
        raise RuntimeError(f"no {stmt_ccy}/{price_ccy} exchange-rate history returned")
    return s


def latest_period_months(period_ends: dict | None) -> float | None:
    """Length in months of the latest period, from the gap to the previous period end in the data.
    None when it cannot be told (fewer than two period ends)."""
    if not period_ends or len(period_ends) < 2:
        return None
    ds = sorted(pd.Timestamp(v) for v in period_ends.values())
    return (ds[-1] - ds[-2]).days / 30.4375


def period_is_twelve_months(months: float | None) -> bool:
    """True when the latest period is about 12 months (11 to 13), or its length is unknown; False if it is different
    or if the data skips a year, so the gap says nothing about the period itself."""
    return months is None or 11.0 <= months <= 13.0


def fetch_company(ticker: str) -> Fetched:
    """Live data (or the saved snapshot), with any hand-entered history file merged underneath."""
    res = _fetch_core(ticker)
    if res.data is None:
        return res
    h = load_history(ticker, unit=res.meta.get("unit") or None)
    if h is None:
        return res
    hist, desc = h
    merged = merge_history(res.data, hist)
    meta = dict(res.meta, history=desc)
    return Fetched(merged, res.as_of, f"{res.source} + {desc}", res.is_fallback, meta)


def _fetch_core(ticker: str) -> Fetched:
    ticker = ticker.strip().upper()
    try:
        raw, info = _data.fetch_live(ticker)
        period_ends = dict(raw.attrs.get("period_ends", {}))
        note_fx = ""
        info = dict(info or {})
        fast_ccy = None
        if not info.get("currency") and not ticker.endswith(INDIAN_SUFFIXES):
            try:
                fast_ccy = _get(_yf().Ticker(ticker).fast_info, "currency")
            except Exception:
                fast_ccy = None
        info["currency"] = currency_for(ticker, info, fast_ccy)               # never unknown for .NS / .BO, even if info is empty
        sh_raw, sh_src = shares_from_yahoo(ticker, info)
        if sh_raw:
            info["sharesOutstanding"] = sh_raw
        stmt_ccy, price_ccy = (info.get("financialCurrency") or "").upper(), (info.get("currency") or "").upper()
        if stmt_ccy and price_ccy and stmt_ccy != price_ccy:
            # statements and price in different currencies: restate rather than show wrong multiples
            raw = convert_currency(raw, period_ends, fetch_fx(stmt_ccy, price_ccy))
            note_fx = fx_note(stmt_ccy, price_ccy)
        divisor, unit = unit_for(info.get("currency"))
        df = rescale(raw, divisor)
        if df.dropna(how="all").empty:
            raise RuntimeError("Yahoo returned empty statements.")
        meta = {"info": info, "unit": unit, "note": "", "divisor": divisor, "period_ends": period_ends, "fx_note": note_fx,
                "shares_source": sh_src}
        return Fetched(df, date.today().isoformat(), "Yahoo Finance via yfinance", False, meta)
    except Exception as e:  # any failure: network, rate limit, bad ticker
        snap = load_snapshot(ticker)
        if snap is not None:
            snap.meta["note"] = (f"Live fetch failed ({e}). Showing the saved snapshot from {snap.as_of}.")
            return snap
        return Fetched(None, date.today().isoformat(), "none", False,
                       {"info": {}, "unit": "", "note": f"Could not get data for {ticker}: {e}. "
                        "No saved snapshot exists for this ticker. Try the NSE form (e.g. TCS.NS) or upload a file."})


def fiscal_year_prices(daily_close: pd.Series, fy_end_month: int) -> pd.Series:
    """Last close on or before each fiscal year end, indexed by the year the fiscal year ends in.

    Indian companies end in March (fiscal 2026 = year to 31 Mar 2026), others in December.
    """
    s = daily_close.dropna().copy()
    s.index = pd.DatetimeIndex(s.index).tz_localize(None)
    out = {}
    for y in sorted({d.year for d in s.index}):
        end = pd.Timestamp(year=y, month=fy_end_month, day=1) + pd.offsets.MonthEnd(0)
        window = s[s.index <= end]
        if len(window) and window.index[-1] > end - pd.Timedelta(days=10):  # must be a real year-end quote
            out[y] = float(window.iloc[-1])
    return pd.Series(out, dtype=float)


def split_factors(splits: pd.Series, years: list[int], fy_end_month: int) -> pd.Series:
    """Product of split/bonus ratios that happened after each fiscal year end.

    Yahoo closes are split-adjusted but old balance-sheet share counts are not, so shares x this factor
    puts them on the same footing as the adjusted price.
    """
    out = {}
    idx = pd.DatetimeIndex(splits.index).tz_localize(None) if len(splits) else pd.DatetimeIndex([])
    for y in years:
        end = pd.Timestamp(year=y, month=fy_end_month, day=1) + pd.offsets.MonthEnd(0)
        later = splits[idx > end] if len(splits) else splits
        out[y] = float(later.prod()) if len(later) else 1.0
    return pd.Series(out, dtype=float)


# ----------------------------------------------------------------- macro series
HEADERS = {"User-Agent": "Mozilla/5.0 (equity-research-app; educational use)"}


def parse_worldbank(payload) -> pd.Series:
    """World Bank API JSON -> Series indexed by 31 Dec of each year. Empty years are dropped."""
    rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and payload[1] else []
    s = {pd.Timestamp(f"{r['date']}-12-31"): float(r["value"]) for r in rows if r.get("value") is not None}
    return pd.Series(s, dtype=float).sort_index()


def parse_fred(text: str) -> pd.Series:
    """FRED fredgraph.csv text -> Series. FRED marks missing days with '.', which are dropped."""
    from io import StringIO
    raw = pd.read_csv(StringIO(text))
    if raw.shape[1] < 2:
        raise ValueError("unexpected FRED response")
    s = pd.Series(pd.to_numeric(raw.iloc[:, 1], errors="coerce").values,
                  index=pd.to_datetime(raw.iloc[:, 0]), dtype=float)
    return s.dropna().sort_index()


FRED_RETRY_TIMEOUT = 30


def fetch_macro_series(provider: str, code: str, country: str | None = None, timeout: int = 15) -> Fetched:
    """One macro time series. Raises RuntimeError with a plain message on any failure.

    provider: "worldbank" (country + indicator code), "fred" (series id) or "yahoo" (symbol).
    """
    import requests
    try:
        if provider == "worldbank":
            url = f"https://api.worldbank.org/v2/country/{country}/indicator/{code}?format=json&per_page=60"
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            s, src = parse_worldbank(r.json()), f"World Bank Open Data, {code} ({country})"
        elif provider == "fred":
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}&cosd=2016-01-01"
            try:
                r = requests.get(url, headers=HEADERS, timeout=timeout)
                r.raise_for_status()
            except Exception:
                # FRED is slow or refuses from some hosts (seen on Streamlit Cloud): one retry with a longer wait
                r = requests.get(url, headers=HEADERS, timeout=FRED_RETRY_TIMEOUT)
                r.raise_for_status()
            s, src = parse_fred(r.text), f"FRED (St. Louis Fed), series {code}"
        elif provider == "yahoo":
            import yfinance as yf
            s = yf.Ticker(code).history(period="6y", auto_adjust=False)["Close"].dropna()
            s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
            src = f"Yahoo Finance, symbol {code}"
        else:
            raise ValueError(f"unknown provider {provider}")
    except Exception as e:
        raise RuntimeError(f"{provider} {code}: {e}") from e
    if s.empty:
        raise RuntimeError(f"{provider} {code}: no data returned")
    return Fetched(s, date.today().isoformat(), src, False, {"url": ""})


def fetch_prices(ticker: str, currency: str | None = "INR") -> Fetched:
    """Daily closes plus fiscal-year-end prices. data=None (with a note) if Yahoo has nothing.

    meta: {"daily": Series, "fy": Series, "low_52w": float, "high_52w": float, "note": str}
    """
    ticker = ticker.strip().upper()
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period="max", auto_adjust=False)
        close = hist["Close"].dropna()
        if close.empty:
            raise RuntimeError("no price history returned")
        month = 3 if (currency or "").upper() == "INR" else 12
        fy = fiscal_year_prices(close, month)
        last_year = close[close.index >= close.index[-1] - pd.Timedelta(days=365)]
        try:
            splits = yf.Ticker(ticker).splits
        except Exception:
            splits = pd.Series(dtype=float)
        beta, beta_note = float("nan"), "Beta is only calculated for Indian (INR) listings, against the Nifty 50."
        if month == 3:
            try:
                from .valuation import beta_from_prices
                nifty = yf.Ticker("^NSEI").history(period="5y", auto_adjust=False)["Close"]
                beta = beta_from_prices(close[close.index >= close.index[-1] - pd.Timedelta(days=5 * 365)], nifty)
                beta_note = "Beta: 5 years of weekly returns against the Nifty 50 (Yahoo Finance)."
            except Exception as e:
                beta_note = f"Beta could not be calculated ({e})."
        meta = {"daily": close, "fy": fy, "low_52w": float(last_year.min()), "high_52w": float(last_year.max()),
                "split_factor": split_factors(splits, list(fy.index), month), "beta": beta,
                "beta_note": beta_note, "note": ""}
        return Fetched(fy, date.today().isoformat(), "Yahoo Finance via yfinance (unadjusted closes)", False, meta)
    except Exception as e:
        return Fetched(None, date.today().isoformat(), "none", False,
                       {"daily": None, "fy": None, "low_52w": float("nan"), "high_52w": float("nan"),
                        "note": f"Price history unavailable ({e}). Historical-multiple and 52-week "
                                "ranges are left out rather than estimated."})
