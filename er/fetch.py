"""Single entry point for company data. Always says where numbers came from.

fetch_company() never raises for a data problem. If Yahoo fails it falls back to the
saved snapshot in data/snapshots/companies/<ticker>.csv and marks is_fallback=True.
If there is no snapshot either, data is None and `note` explains what happened.
"""
from __future__ import annotations
from datetime import date
from pathlib import Path
from typing import NamedTuple
import pandas as pd

from . import data as _data
from .schema import COLUMNS

SNAP_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "companies"
INR_CRORE = 1e7
MILLION = 1e6


class Fetched(NamedTuple):
    data: pd.DataFrame | None
    as_of: str          # date the data was pulled / saved (ISO)
    source: str
    is_fallback: bool
    meta: dict          # info (name, price, sector...), unit label, note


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


def save_snapshot(ticker: str, df: pd.DataFrame, source: str, as_of: str, unit: str, info: dict) -> Path:
    out = df.copy()
    out.index.name = "year"
    out["source"], out["as_of"], out["unit"] = source, as_of, unit
    out["name"] = info.get("longName") or ""
    out["sector"] = info.get("sector") or ""
    out["currency"] = info.get("currency") or ""
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    p = snapshot_path(ticker)
    out.to_csv(p)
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
                     "currency": first.get("currency") if pd.notna(first.get("currency")) else None},
            "unit": first.get("unit", ""), "note": ""}
    return Fetched(df, str(first["as_of"]), str(first["source"]), True, meta)


def fetch_company(ticker: str) -> Fetched:
    ticker = ticker.strip().upper()
    try:
        raw, info = _data.fetch_live(ticker)
        divisor, unit = unit_for(info.get("currency"))
        df = rescale(raw, divisor)
        if df.dropna(how="all").empty:
            raise RuntimeError("Yahoo returned empty statements.")
        meta = {"info": info, "unit": unit, "note": "", "divisor": divisor}
        return Fetched(df, date.today().isoformat(), "Yahoo Finance via yfinance", False, meta)
    except Exception as e:  # any failure: network, rate limit, bad ticker
        snap = load_snapshot(ticker)
        if snap is not None:
            snap.meta["note"] = (f"Live fetch failed ({e}). Showing the saved snapshot from {snap.as_of}.")
            return snap
        return Fetched(None, date.today().isoformat(), "none", False,
                       {"info": {}, "unit": "", "note": f"Could not get data for {ticker}: {e}. "
                        "No saved snapshot exists for this ticker. Try the NSE form (e.g. TCS.NS) or upload a file."})
