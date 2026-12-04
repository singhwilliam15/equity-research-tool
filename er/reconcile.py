"""Macro link and reconciliation: how global and India factors relate to a company, and whether the
bottom-up growth assumption sits inside a top-down range.

Everything here is a hypothesis aid. Correlations are labelled hints and compared with a noise band;
the written note never makes a buy or sell call.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd

SECTOR_MAP_FILE = Path(__file__).resolve().parent.parent / "data" / "sector_map.json"

# the ten showcase companies and their sector (CLAUDE.md)
SHOWCASE = {
    "HDFCBANK.NS": ("HDFC Bank", "Finance"),
    "LT.NS": ("Larsen & Toubro", "Producer Manufacturing"),
    "TATASTEEL.NS": ("Tata Steel", "Non-Energy Minerals"),
    "TCS.NS": ("TCS", "Technology Services"),
    "TITAN.NS": ("Titan", "Consumer Durables"),
    "SUNPHARMA.NS": ("Sun Pharma", "Health Technology"),
    "RELIANCE.NS": ("Reliance Industries", "Energy Minerals"),
    "BRITANNIA.NS": ("Britannia", "Consumer Non-Durables"),
    "ASIANPAINT.NS": ("Asian Paints", "Process Industries"),
    "NTPC.NS": ("NTPC", "Utilities"),
    "ETERNAL.NS": ("Eternal (Zomato)", "Consumer internet and platforms"),
}
# Yahoo sector -> nearest of the ten sectors (Basic Materials is split by industry below)
YAHOO_SECTOR = {
    "financial services": "Finance", "industrials": "Producer Manufacturing", "technology": "Technology Services",
    "consumer cyclical": "Consumer Durables", "healthcare": "Health Technology", "energy": "Energy Minerals",
    "consumer defensive": "Consumer Non-Durables", "utilities": "Utilities", "basic materials": "Process Industries",
    "communication services": "Technology Services",
}
# Yahoo industry strings (lower case) that map straight to a sector map. Checked on 2026-12-04: Yahoo returns
# "Internet Retail" for both ETERNAL.NS and SWIGGY.NS. "Specialty Retail" is not listed because it cannot tell an
# online business from a shop.
YAHOO_INDUSTRY = {"internet retail": "Consumer internet and platforms",
                  "internet content & information": "Consumer internet and platforms"}
MINERAL_WORDS = ("steel", "metal", "mining", "aluminum", "aluminium", "copper", "coal", "gold")
# factors that are interest rates or spreads move in points, everything else in per cent
RATE_KEYS = {"us10y", "fed_rate", "in_gsec10", "in_repo", "vix"}


def sector_for(ticker: str, yahoo_sector: str | None = None, yahoo_industry: str | None = None) -> str | None:
    """Best guess at one of the ten sectors. Showcase tickers are fixed; others are mapped from Yahoo's labels."""
    if ticker.upper() in SHOWCASE:
        return SHOWCASE[ticker.upper()][1]
    sec = (yahoo_sector or "").lower().strip()
    ind = (yahoo_industry or "").lower().strip()
    if ind in YAHOO_INDUSTRY:
        return YAHOO_INDUSTRY[ind]
    if sec == "basic materials" and any(w in ind for w in MINERAL_WORDS):
        return "Non-Energy Minerals"
    return YAHOO_SECTOR.get(sec)


def load_sector_map(path: Path | None = None) -> dict:
    return json.loads(Path(path or SECTOR_MAP_FILE).read_text(encoding="utf8"))["sectors"]


# ------------------------------------------------------------------ top-down range
def nominal_gdp_growth(real: pd.Series, cpi: pd.Series) -> pd.Series:
    """Rough nominal GDP growth: real growth + consumer inflation, by year (an approximation, not the GDP deflator)."""
    r = real.copy()
    r.index = [pd.Timestamp(i).year for i in r.index]
    c = cpi.copy()
    c.index = [pd.Timestamp(i).year for i in c.index]
    return (r + c).dropna().sort_index()


def top_down_range(gdp_low: float, gdp_base: float, gdp_high: float, gap: float) -> dict:
    """Sector growth range = GDP range + the sector's gap to GDP (all in the same units)."""
    return {"low": gdp_low + gap, "base": gdp_base + gap, "high": gdp_high + gap, "gap": gap}


def position(bottom_up: float, low: float, high: float) -> dict:
    """Where the bottom-up growth sits against the range. 'distance' is in the same units, 0 if inside."""
    if bottom_up < low:
        return {"label": "below", "distance": low - bottom_up}
    if bottom_up > high:
        return {"label": "above", "distance": bottom_up - high}
    return {"label": "inside", "distance": 0.0}


def reconciliation_note(company: str, sector: str, bottom_up: float, rng: dict, justifiers: dict,
                        stage1: float | None = None) -> str:
    """Plain-language note on inside / above / below and what would justify it. Percent inputs are fractions."""
    pos = position(bottom_up, rng["low"], rng["high"])
    span = f"{rng['low']:.1%} to {rng['high']:.1%}"
    first = f" (stage-1 rate {stage1:.1%}, fading toward terminal growth)" if stage1 is not None else ""
    head = (f"The bottom-up base case for {company} averages {bottom_up:.1%} a year{first}; "
            f"the top-down range for {sector} is {span}")
    if pos["label"] == "inside":
        return (f"{head}. It sits inside the range. Possible meaning: the company is assumed to grow roughly in line "
                "with the economy and the sector. Check that the margin and capex assumptions fit that pace, and "
                "whether the range itself is too wide to be informative.")
    key = "above_justified_by" if pos["label"] == "above" else "below_justified_by"
    reasons = "; ".join(justifiers.get(key, [])) or "none listed for this sector"
    verb = "out-grow" if pos["label"] == "above" else "under-grow"
    return (f"{head}. It sits {pos['label']} the range by {pos['distance'] * 100:.1f} percentage points. "
            f"This is a hypothesis, not a verdict: for the base case to hold, the company would need to {verb} its sector. "
            f"Things that could justify that in this sector: {reasons}. Check which of these show up in order books, "
            "capacity plans, guidance records or segment data, and otherwise consider moving the base case or the range.")


# ------------------------------------------------------------------ correlation hints
def _month_end(s: pd.Series) -> pd.Series:
    s = s.dropna().copy()
    s.index = pd.DatetimeIndex(s.index).tz_localize(None)
    try:
        return s.resample("ME").last().dropna()
    except ValueError:       # older pandas
        return s.resample("M").last().dropna()


def monthly_change(series: pd.Series, rate: bool) -> pd.Series:
    """Month-end to month-end change: difference for rates, percentage change for prices and indices."""
    m = _month_end(series)
    return (m.diff() if rate else m.pct_change()).dropna()


def factor_correlations(stock_daily: pd.Series, factors: dict, market_daily: pd.Series | None = None,
                        years: int = 5, min_obs: int = 36) -> pd.DataFrame:
    """Correlation of the stock's monthly returns with each factor's monthly change, over the last `years`.

    `factors` maps key -> (series, is_rate). Two correlations are given: raw, and 'beyond market' (the
    stock's return after removing its beta to the market). Both are compared with a noise band of 2/sqrt(n):
    a correlation inside that band cannot be told apart from chance.
    """
    s = monthly_change(stock_daily, rate=False)
    mkt = monthly_change(market_daily, rate=False) if market_daily is not None else None
    cutoff = s.index[-1] - pd.DateOffset(years=years) if len(s) else None
    rows = []
    for key, (ser, is_rate) in factors.items():
        f = monthly_change(ser, rate=is_rate)
        cols = {"s": s, "f": f}
        if mkt is not None:
            cols["m"] = mkt
        d = pd.concat(cols, axis=1).dropna()
        if cutoff is not None:
            d = d[d.index > cutoff]
        if len(d) < min_obs:
            rows.append({"factor": key, "n": len(d), "corr": np.nan, "corr_beyond_market": np.nan,
                         "noise_band": np.nan, "reading": "not enough monthly history"})
            continue
        raw = float(d["s"].corr(d["f"]))
        beyond = np.nan
        if "m" in d and d["m"].var() > 0 and d["f"].corr(d["m"]) < 0.98:      # skip when the factor is the market
            beta = d["s"].cov(d["m"]) / d["m"].var()
            beyond = float((d["s"] - beta * d["m"]).corr(d["f"]))
        band = 2 / np.sqrt(len(d))
        lead = beyond if pd.notna(beyond) else raw
        reading = ("indistinguishable from noise" if abs(lead) < band else
                   ("positive hint" if lead > 0 else "negative hint"))
        rows.append({"factor": key, "n": len(d), "corr": raw, "corr_beyond_market": beyond,
                     "noise_band": band, "reading": reading})
    return pd.DataFrame(rows).set_index("factor") if rows else pd.DataFrame()


# ------------------------------------------------------------------ region-weighted top-down growth
# revenue-mix keys (data/erp/revenue_mix.json) -> the region whose nominal GDP growth stands in for them
REGION_CODE = {"india": "IND", "us": "USA", "uk": "GBR", "euro": "EMU", "world": "WLD"}
REGION_LABEL = {"india": "India", "us": "United States", "uk": "United Kingdom", "euro": "Euro area",
                "world": "World aggregate (rest of world)"}
_MIX_REGION = {"india": "india", "united_states": "us", "region_north_america": "us", "united_kingdom": "uk",
               "region_western_europe": "euro", "germany": "euro", "netherlands": "euro"}


def region_of(mix_key: str) -> str:
    """Which growth region a revenue-mix key belongs to; anything not listed is 'world'."""
    return _MIX_REGION.get(mix_key, "world")


def region_shares(shares: dict) -> dict:
    """Revenue shares by growth region (adds mix keys that fall in the same region)."""
    out: dict = {}
    for k, s in shares.items():
        r = region_of(k)
        out[r] = out.get(r, 0.0) + float(s)
    return out


def weighted_nominal_growth(shares: dict, growth: dict) -> dict:
    """Revenue-share-weighted nominal GDP growth. `shares` is by mix key, `growth` by region (fractions).
    A region with no growth figure borrows the world figure; if that is missing too, returns value None.
    Returns {'value', 'rows': [{region, share, growth, note}]}."""
    rows, total = [], 0.0
    for r, s in region_shares(shares).items():
        g, note = growth.get(r), ""
        if g is None or pd.isna(g):
            g, note = growth.get("world"), "no series loaded; world figure used"
        if g is None or pd.isna(g):
            return {"value": None, "rows": rows}
        rows.append({"region": r, "share": s, "growth": float(g), "note": note})
        total += s * float(g)
    return {"value": total, "rows": rows}
