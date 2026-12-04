"""Default peers for the showcase companies (data/peers.json) and peer multiples from live data or saved snapshots."""
from __future__ import annotations
import json
from pathlib import Path

import pandas as pd

from . import fetch, valuation as v

PEERS_FILE = Path(__file__).resolve().parent.parent / "data" / "peers.json"
INDUSTRY_FILE = Path(__file__).resolve().parent.parent / "data" / "industry_peers.json"


def load(ticker: str, path: Path | None = None, industry: str | None = None, industry_path: Path | None = None) -> dict:
    """{'peers': [{'ticker', 'reason'}], 'note': str, 'source': 'company list' | 'industry list' | ''} for a ticker.

    The company's own entry in peers.json comes first; if it has none, the entry for its Yahoo industry in
    industry_peers.json is used, minus the company itself."""
    try:
        doc = json.loads(Path(path or PEERS_FILE).read_text(encoding="utf8"))
    except (OSError, ValueError):
        doc = {}
    e = doc.get("companies", {}).get(ticker.upper(), {})
    if e.get("peers"):
        return {"peers": list(e["peers"]), "note": e.get("note", "") or "", "source": "company list"}
    if industry:
        try:
            ind = json.loads(Path(industry_path or INDUSTRY_FILE).read_text(encoding="utf8")).get("industries", {}).get(industry, {})
        except (OSError, ValueError):
            ind = {}
        peers = [p for p in ind.get("peers", []) if p["ticker"].upper() != ticker.upper()]
        if peers:
            return {"peers": peers, "note": ind.get("note", "") or "", "source": "industry list"}
    return {"peers": [], "note": "", "source": ""}


def default_text(ticker: str, include_self: bool = False, path: Path | None = None, industry: str | None = None) -> str:
    """Comma-separated peer tickers for a text box; empty for a ticker with no entry."""
    p = [x["ticker"] for x in load(ticker, path, industry)["peers"]]
    return ", ".join(([ticker.upper()] if include_self and p else []) + p)


def peer_multiples(tickers: list[str], load_company, quote_fn=None) -> tuple[pd.DataFrame | None, list[str], list[str]]:
    """Peers' current multiples from each peer's latest statements and price.

    load_company(ticker) returns an er.fetch.Fetched; quote_fn(ticker) (optional) returns an er.fetch.Quote and gives the price. A peer is left out, with a plain message, when its price
    or share count is missing. Returns (table or None, warnings, notes naming any saved snapshots used)."""
    rows, warns, notes = {}, [], []
    for p in tickers:
        r = load_company(p)
        info = (r.meta or {}).get("info", {})
        q = quote_fn(p) if quote_fn else None
        price = (q.price if q is not None and q.price else None) or info.get("currentPrice") or info.get("regularMarketPrice")
        sh = 0
        if r.data is not None:
            if info.get("sharesOutstanding"):
                sh = info["sharesOutstanding"] / r.meta.get("divisor", 1e7)
            elif "shares_out" in r.data.columns and r.data["shares_out"].notna().any():
                sh = float(r.data["shares_out"].dropna().iloc[-1])          # already in crore after rescaling
        if r.data is None or not price or not sh:
            warns.append(f"{p}: price or share count not available, so it is left out of the peer multiples.")
            continue
        months = fetch.latest_period_months(r.meta.get("period_ends"))
        if not fetch.period_is_twelve_months(months):
            warns.append(f"{p}: left out of the peer multiples. Its latest statement period looks like {months:.0f} months, "
                         "not 12 (the gap to the previous period end in Yahoo's data; a skipped year or a change of "
                         "year end can cause this), so its multiples would not compare with a 12-month company. "
                         "Check its annual report.")
            continue
        rows[p] = {k: v.multiples(price, sh, r.data.dropna(how="all"))[k] for k in v.MULTIPLE_KEYS}
        if q is not None and q.kind == "snapshot":
            notes.append(f"{p}: price from the saved snapshot of {fetch.fmt_day(q.as_of)}")
        if r.is_fallback:
            notes.append(f"{p}: saved snapshot from {r.as_of}")
        if (r.meta or {}).get("fx_note"):
            notes.append(f"{p}: statements converted from another currency (see the Data tab note for that company)")
    return (pd.DataFrame(rows).T if rows else None), warns, notes


def peer_ebit_margins(tickers: list[str], load_company) -> dict:
    """Latest EBIT margin of each peer that has statements: {ticker: margin}. Peers without data are left out."""
    from . import metrics
    out = {}
    for p in tickers:
        try:
            r = load_company(p)
            if r.data is None or r.data.dropna(how="all").empty:
                continue
            mg = metrics.build(r.data.dropna(how="all"))["ebit_margin"].dropna()
            if len(mg):
                out[p] = float(mg.iloc[-1])
        except Exception:
            continue
    return out


def target_margin_from_peers(margins: dict) -> tuple[float | None, list[str]]:
    """Median of the peers' positive EBIT margins and the peers used; (None, []) when no peer has a positive margin."""
    pos = {k: x for k, x in margins.items() if pd.notna(x) and x > 0}
    if not pos:
        return None, []
    return float(pd.Series(pos).median()), sorted(pos)
