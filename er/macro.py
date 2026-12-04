"""Macro indicators for the Global and India tabs.

Every indicator is read live where a stable free endpoint exists (World Bank, FRED, Yahoo Finance)
and otherwise from a dated snapshot in data/snapshots/macro/macro.csv. If a live fetch fails the
snapshot is used and the reading is marked as such. An indicator with neither is shown as missing,
never estimated.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import fetch

SNAP_FILE = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "macro" / "macro.csv"
GEO_FILE = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "macro" / "geopolitics.csv"
SNAP_COLUMNS = ["key", "date", "value", "source", "as_of", "source_url", "note"]

SECTORS = ["Finance", "Producer Manufacturing", "Non-Energy Minerals", "Technology Services",
           "Consumer Durables", "Health Technology", "Energy Minerals", "Consumer Non-Durables",
           "Process Industries", "Utilities", "Consumer internet and platforms"]

# a reading older than this (days since its period) is flagged as stale on screen
STALE_DAYS = {"daily": 10, "monthly": 75, "annual": 550}
# window used for the "direction" arrow
DIRECTION_DAYS = {"daily": 30, "monthly": 90, "annual": 360}


@dataclass(frozen=True)
class Indicator:
    key: str
    name: str
    region: str            # "global" | "india"
    theme: str
    unit: str
    freq: str              # daily | monthly | annual
    provider: str          # worldbank | fred | yahoo | manual
    code: str = ""
    country: str = ""
    scale: float = 1.0     # multiply fetched values (e.g. US$ million -> US$ billion = 0.001)
    note: str = ""
    higher_is: str = ""    # plain-words hint for the reader, optional


GLOBAL = [
    Indicator("world_gdp", "World GDP growth", "global", "Growth", "% a year", "annual", "worldbank",
              "NY.GDP.MKTP.KD.ZG", "WLD"),
    Indicator("us_gdp", "US GDP growth", "global", "Growth", "% a year", "annual", "worldbank",
              "NY.GDP.MKTP.KD.ZG", "USA"),
    Indicator("us10y", "US 10-year Treasury yield", "global", "Rates", "%", "daily", "fred", "DGS10"),
    Indicator("fed_rate", "US Fed funds rate (effective)", "global", "Rates", "%", "monthly", "fred", "FEDFUNDS"),
    Indicator("dxy", "US dollar index (DXY)", "global", "Currency", "index", "daily", "yahoo", "DX-Y.NYB"),
    Indicator("brent", "Brent crude oil", "global", "Commodities", "US$ / barrel", "daily", "yahoo", "BZ=F"),
    Indicator("copper", "Copper", "global", "Commodities", "US$ / lb", "daily", "yahoo", "HG=F"),
    Indicator("steel", "Steel (US hot-rolled coil futures, a proxy)", "global", "Commodities",
              "US$ / short ton", "daily", "yahoo", "HRC=F",
              note="No reliable free Indian or global steel price exists. This is the US HRC futures contract, "
                   "a rough guide to direction only."),
    Indicator("vix", "VIX (US equity volatility)", "global", "Risk", "index", "daily", "yahoo", "^VIX"),
]

INDIA = [
    # Growth
    Indicator("in_gdp", "GDP growth", "india", "Growth", "% a year", "annual", "worldbank", "NY.GDP.MKTP.KD.ZG", "IND"),
    Indicator("in_iip", "Index of Industrial Production (IIP), growth", "india", "Growth", "% y/y", "monthly", "manual"),
    Indicator("in_core8", "Eight core industries, growth", "india", "Growth", "% y/y", "monthly", "manual"),
    Indicator("in_pmi_mfg", "Manufacturing PMI (HSBC India)", "india", "Growth", "index (50 = no change)", "monthly", "manual"),
    Indicator("in_pmi_svc", "Services PMI (HSBC India)", "india", "Growth", "index (50 = no change)", "monthly", "manual"),
    Indicator("in_gst", "Gross GST collections", "india", "Growth", "Rs lakh crore", "monthly", "manual"),
    # Prices
    Indicator("in_cpi", "CPI inflation", "india", "Prices", "% y/y", "monthly", "manual"),
    Indicator("in_wpi", "WPI inflation", "india", "Prices", "% y/y", "monthly", "manual"),
    # Money
    Indicator("in_repo", "RBI repo rate", "india", "Money", "%", "monthly", "manual"),
    Indicator("in_gsec10", "10-year G-sec yield", "india", "Money", "%", "monthly", "fred", "INDIRLTLT01STM",
              note="OECD monthly series via FRED, so it lags the daily market yield by a few weeks."),
    Indicator("in_credit", "Bank credit growth", "india", "Money", "% y/y", "monthly", "manual"),
    Indicator("in_cd", "Credit-to-deposit ratio", "india", "Money", "%", "monthly", "manual"),
    Indicator("in_liquidity", "System liquidity (LAF net position)", "india", "Money", "Rs lakh crore", "daily", "manual"),
    # External
    Indicator("in_usdinr", "USD/INR", "india", "External", "Rs per US$", "daily", "yahoo", "INR=X"),
    Indicator("in_forex", "Foreign exchange reserves", "india", "External", "US$ billion", "monthly", "fred",
              "TRESEGINM194N", scale=0.001, note="IMF data via FRED, total reserves excluding gold."),
    Indicator("in_cad", "Current account balance", "india", "External", "% of GDP", "annual", "worldbank",
              "BN.CAB.XOKA.GD.ZS", "IND"),
    Indicator("in_fii", "FII net flows", "india", "External", "Rs crore", "monthly", "manual"),
    # Fiscal
    Indicator("in_fiscal", "General government net lending (+) / borrowing (-)", "india", "Fiscal", "% of GDP",
              "annual", "worldbank", "GC.NLD.TOTL.GD.ZS", "IND",
              note="World Bank general-government measure, not the Union Budget fiscal deficit, and it lags by years."),
    # Markets
    Indicator("in_nifty", "Nifty 50 level", "india", "Markets", "index", "daily", "yahoo", "^NSEI"),
    Indicator("in_nifty_pe", "Nifty 50 P/E", "india", "Markets", "x", "daily", "manual"),
    # Sector demand
    Indicator("in_pv", "Passenger vehicle sales", "india", "Sector demand", "units", "monthly", "manual"),
    Indicator("in_2w", "Two-wheeler sales", "india", "Sector demand", "units", "monthly", "manual"),
    Indicator("in_petrol", "Petrol consumption", "india", "Sector demand", "million tonnes", "monthly", "manual"),
    Indicator("in_power", "Power demand", "india", "Sector demand", "billion units", "monthly", "manual"),
    Indicator("in_rural", "Rural demand (patchy)", "india", "Sector demand", "see note", "monthly", "manual",
              note="No single free rural-demand series exists; add a dated reading with its source when you have one."),
]
# Where each hand-entered India indicator comes from: shown when no dated reading is saved yet, so the empty state
# says where to get one. Add a dated row with its source link to data/snapshots/macro/macro.csv.
SOURCE_NOTES = {
    "in_pmi_mfg": "Primary source: HSBC India Manufacturing PMI, compiled by S&P Global (spglobal.com/marketintelligence, PMI release page).",
    "in_pmi_svc": "Primary source: HSBC India Services PMI, compiled by S&P Global (spglobal.com/marketintelligence, PMI release page).",
    "in_wpi": "Primary source: Office of the Economic Adviser, DPIIT, monthly WPI press release (eaindustry.nic.in, Press Release).",
    "in_credit": "Primary source: RBI Weekly Statistical Supplement, scheduled commercial banks' non-food credit (rbi.org.in, WSS).",
    "in_cd": "Primary source: RBI Weekly Statistical Supplement, scheduled commercial banks' credit and deposits (rbi.org.in, WSS).",
    "in_liquidity": "Primary source: RBI Weekly Statistical Supplement and daily money-market operations (rbi.org.in, WSS).",
    "in_fii": "Primary source: NSDL FPI Monitor, monthly FPI investment reports (fpi.nsdl.co.in, Reports).",
    "in_nifty_pe": "Primary source: NSE Indices, Nifty 50 P/E, P/B and dividend yield (nseindia.com, Indices). NSE blocks scripts, so enter it by hand.",
    "in_pv": "Primary source: SIAM monthly auto industry performance (siam.in, Press Releases). SIAM restricts republishing its statistics, so read its terms before copying.",
    "in_2w": "Primary source: SIAM monthly auto industry performance (siam.in, Press Releases). SIAM restricts republishing its statistics, so read its terms before copying.",
    "in_petrol": "Primary source: PPAC monthly flash report on oil and gas, MS (petrol) consumption (ppac.gov.in, Consumption).",
    "in_power": "Primary source: Grid-India monthly energy and peak demand reports (grid-india.in, Reports).",
    "in_rural": "Proxy sources: tractor sales (Tractor and Mechanization Association) or MGNREGA work demand (nrega.dord.gov.in). Patchy: no single series covers rural demand.",
}
INDIA = [replace(i, note=" ".join(x for x in (i.note, SOURCE_NOTES.get(i.key, "")) if x)) for i in INDIA]
ALL = GLOBAL + INDIA
BY_KEY = {i.key: i for i in ALL}
INDIA_THEMES = ["Growth", "Prices", "Money", "External", "Fiscal", "Markets", "Sector demand"]


@dataclass
class Reading:
    indicator: Indicator
    series: pd.Series | None = None
    latest: float = float("nan")
    latest_date: pd.Timestamp | None = None
    source: str = ""
    as_of: str = ""            # date fetched (live) or released/saved (snapshot)
    source_url: str = ""
    status: str = "missing"    # live | snapshot | snapshot (live fetch failed) | missing
    note: str = ""
    low_5y: float = float("nan")
    high_5y: float = float("nan")
    direction: str = "n/a"
    stale: bool = False
    extra: dict = field(default_factory=dict)


# ----------------------------------------------------------------- pure helpers
def summarize(series: pd.Series, freq: str, today: date | None = None) -> dict:
    """Latest value and date, 5-year range, direction vs. one window earlier, and staleness."""
    s = series.dropna().sort_index()
    if s.empty:
        return {}
    today = pd.Timestamp(today or date.today())
    latest_date, latest = s.index[-1], float(s.iloc[-1])
    last5 = s[s.index >= latest_date - pd.DateOffset(years=5)]
    # a range from fewer than 4 points says little, so it is left blank rather than shown
    low, high = (float(last5.min()), float(last5.max())) if len(last5) >= 4 else (float("nan"), float("nan"))
    cut = latest_date - pd.Timedelta(days=DIRECTION_DAYS[freq])
    earlier = s[s.index <= cut]
    if earlier.empty:
        direction = "n/a"
    else:
        prev = float(earlier.iloc[-1])
        band = max(abs(prev) * 0.002, 1e-9)       # moves under 0.2% count as flat
        direction = "flat" if abs(latest - prev) <= band else ("up" if latest > prev else "down")
    stale = (today - latest_date).days > STALE_DAYS[freq]
    return {"latest": latest, "latest_date": latest_date, "low_5y": low, "high_5y": high,
            "direction": direction, "stale": stale}


def load_snapshot_file(path: Path | None = None) -> pd.DataFrame:
    p = path or SNAP_FILE
    if not Path(p).exists():
        return pd.DataFrame(columns=SNAP_COLUMNS)
    df = pd.read_csv(p, dtype={"key": str})
    for c in SNAP_COLUMNS:
        if c not in df.columns:
            df[c] = ""
    df["date"] = pd.to_datetime(df["date"])
    return df


def _from_snapshot(ind: Indicator, snap: pd.DataFrame, status: str, note: str = "") -> Reading:
    rows = snap[snap["key"] == ind.key].sort_values("date")
    if rows.empty:
        return Reading(ind, status="missing",
                       note=note or "No saved reading yet. Add a dated row with its source to "
                                    "data/snapshots/macro/macro.csv.")
    s = pd.Series(rows["value"].astype(float).values, index=rows["date"])
    last = rows.iloc[-1]
    r = Reading(ind, series=s, source=str(last["source"]), as_of=str(last["as_of"]),
                source_url=str(last["source_url"]) if pd.notna(last["source_url"]) else "",
                status=status, note=" ".join(x for x in [note, "" if pd.isna(last["note"]) else str(last["note"])] if x))
    for k, v in summarize(s, ind.freq).items():
        setattr(r, k, v)
    return r


def _saved_after_failure(ind: Indicator, snap: pd.DataFrame, err: Exception | str) -> Reading:
    """The saved reading with a plain-words note; the technical error goes in extra['error'] (shown in an expander)."""
    r = _from_snapshot(ind, snap, "snapshot (live fetch failed)")
    r.extra["error"] = f"{type(err).__name__}: {str(err)[:300]}" if isinstance(err, Exception) else str(err)
    if r.status == "missing":
        r.note = "Live source did not respond and no saved reading exists."
    else:
        r.note = f"Live source did not respond; showing the saved reading of {fetch.fmt_day(r.latest_date)}."
    return r


def read_indicator(ind: Indicator, snap: pd.DataFrame, fetcher=None) -> Reading:
    """Live where possible, else the saved snapshot, else missing. Never raises."""
    fetcher = fetcher or fetch.fetch_macro_series
    if ind.provider == "manual":
        return _from_snapshot(ind, snap, "snapshot")
    try:
        res = fetcher(ind.provider, ind.code, ind.country or None)
        s = res.data * ind.scale
        r = Reading(ind, series=s, source=res.source, as_of=res.as_of, status="live", note=ind.note)
        for k, v in summarize(s, ind.freq).items():
            setattr(r, k, v)
        return r
    except Exception as e:
        return _saved_after_failure(ind, snap, e)


MANUAL_GSEC10_KEY = "in_gsec10_manual"


def risk_free_reading(fred: Reading, snap: pd.DataFrame) -> Reading:
    """The India 10-year yield to use for the discount rate: the newer of the FRED reading (live or saved) and
    the latest hand-entered `in_gsec10_manual` row in macro.csv (an official dated source, with its URL).

    On a tie FRED is used. The returned Reading's `note` says which was used and why, with both dates."""
    rows = snap[snap["key"] == MANUAL_GSEC10_KEY].sort_values("date") if len(snap) else snap
    fred_ok = fred is not None and fred.status != "missing" and pd.notna(fred.latest) and fred.latest_date is not None
    if rows.empty:
        return fred
    last = rows.iloc[-1]
    m_date = pd.Timestamp(last["date"])
    if fred_ok and pd.Timestamp(fred.latest_date) >= m_date:
        out = replace(fred)
        out.note = (" ".join(x for x in [fred.note, f"Used the {fred.status} FRED reading of {pd.Timestamp(fred.latest_date):%d %b %Y}; "
                    f"the hand-entered reading of {m_date:%d %b %Y} is not newer."] if x))
        return out
    s = pd.Series([float(last["value"])], index=[m_date])
    out = Reading(fred.indicator if fred is not None else None, series=s, latest=float(last["value"]), latest_date=m_date,
                  source=str(last["source"]), as_of=str(last["as_of"]),
                  source_url=str(last["source_url"]) if pd.notna(last["source_url"]) else "", status="manual entry")
    out.note = (f"Used the hand-entered reading of {m_date:%d %b %Y}"
                + (f", newer than the FRED reading of {pd.Timestamp(fred.latest_date):%d %b %Y}." if fred_ok else
                   ", because no FRED reading was available."))
    return out


BOARD_BUDGET_S = 12.0


def load_board(indicators: list[Indicator] | None = None, fetcher=None, snap: pd.DataFrame | None = None,
               budget: float = BOARD_BUDGET_S) -> dict:
    """All readings, fetched in parallel within an overall time budget. Returns {key: Reading}.

    Anything not back within `budget` seconds is shown from its saved reading, so a slow source can never hold the
    page for long. Worker threads are daemons: a stuck request is abandoned, not waited for."""
    import queue
    import threading
    import time
    indicators = indicators or ALL
    snap = load_snapshot_file() if snap is None else snap
    todo, results = queue.Queue(), {}
    for i in indicators:
        todo.put(i)
    deadline = time.monotonic() + budget

    def worker():
        while time.monotonic() < deadline:
            try:
                ind = todo.get_nowait()
            except queue.Empty:
                return
            results[ind.key] = read_indicator(ind, snap, fetcher)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))
    out = {}
    for ind in indicators:
        r = results.get(ind.key)
        if r is None:
            r = _saved_after_failure(ind, snap, "no answer within the time budget")
        out[ind.key] = r
    return out


def refresh_snapshot(fetcher=None, path: Path | None = None) -> dict:
    """Re-save every live indicator into the snapshot file; hand-entered rows are kept untouched.

    Daily series are stored weekly to keep the file small. Returns {key: "ok" | error message}.
    """
    p = Path(path or SNAP_FILE)
    old = load_snapshot_file(p)
    live = [i for i in ALL if i.provider != "manual"]
    fetcher = fetcher or fetch.fetch_macro_series
    status, new_rows = {}, []
    for ind in live:
        try:
            res = fetcher(ind.provider, ind.code, ind.country or None)
            s = (res.data * ind.scale)
            if ind.freq == "daily":
                s = s.resample("W").last().dropna()
            for d, v in s.items():
                new_rows.append({"key": ind.key, "date": d.date().isoformat(), "value": round(float(v), 6),
                                 "source": res.source, "as_of": res.as_of, "source_url": "", "note": ""})
            status[ind.key] = "ok"
        except Exception as e:
            status[ind.key] = f"FAILED: {e}"
    ok_keys = {k for k, v in status.items() if v == "ok"}
    keep = old[~old["key"].isin(ok_keys)].copy()
    keep["date"] = keep["date"].dt.date.astype(str)
    out = pd.concat([keep, pd.DataFrame(new_rows, columns=SNAP_COLUMNS)], ignore_index=True)
    out = out.sort_values(["key", "date"])
    p.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(p, index=False)
    return status


def load_geopolitics(path: Path | None = None) -> pd.DataFrame:
    p = Path(path or GEO_FILE)
    cols = ["date", "event", "sectors", "why_it_matters", "source", "source_url", "status_note"]
    if not p.exists():
        return pd.DataFrame(columns=cols)
    g = pd.read_csv(p)
    g["date"] = pd.to_datetime(g["date"])
    return g.sort_values("date", ascending=False).reset_index(drop=True)


def geopolitics_for(g: pd.DataFrame, sector: str | None) -> pd.DataFrame:
    """Rows tagged with `sector` (or 'All'); everything if sector is None."""
    if sector is None or g.empty:
        return g
    mask = g["sectors"].fillna("").apply(lambda t: sector in [x.strip() for x in t.split(";")] or "All" in t)
    return g[mask]
