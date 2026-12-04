"""Turning what a person types into a ticker the data source understands."""
from __future__ import annotations
import json
from pathlib import Path

ALIAS_FILE = Path(__file__).resolve().parent.parent / "data" / "ticker_aliases.json"
SUFFIXES = (".NS", ".BO")
INDIAN_EXCHANGES = ("NSI", "NSE", "BSE", "BOM")


def load_aliases(path: Path | None = None) -> dict:
    p = Path(path or ALIAS_FILE)
    return json.loads(p.read_text(encoding="utf8")).get("aliases", {}) if p.exists() else {}


def resolve(text: str, has_data, aliases: dict | None = None) -> dict:
    """Work out the ticker to use. `has_data(ticker)` says whether statements exist for it.

    Returns {'ticker', 'messages': [plain sentences to show], 'found': bool}. Trims and upper-cases; applies a
    renamed-listing alias; with no exchange suffix tries .NS then .BO and says which was used."""
    raw = (text or "").strip().upper()
    messages: list[str] = []
    if not raw:
        return {"ticker": "", "messages": [], "found": False}
    aliases = load_aliases() if aliases is None else aliases
    base, suffix = (raw.rsplit(".", 1)[0], "." + raw.rsplit(".", 1)[1]) if raw.endswith(SUFFIXES) else (raw, "")
    al = aliases.get(base)
    if al:
        messages.append(f"{base} is now listed as {al['now'].upper()} ({al['source']}).")
        base = al["now"].upper()
    if suffix or "." in base or base.startswith("^") or "=" in base:
        return {"ticker": base + suffix, "messages": messages, "found": True}
    for suf in SUFFIXES:
        if has_data(base + suf):
            messages.append(f"No exchange given, so {base}{suf} was used ({'NSE' if suf == '.NS' else 'BSE'}).")
            return {"ticker": base + suf, "messages": messages, "found": True}
    return {"ticker": base + SUFFIXES[0], "messages": messages, "found": False}


def search_by_name(query: str, yf_module=None, limit: int = 5) -> list[dict]:
    """Up to `limit` NSE or BSE listings matching a company name: [{'ticker', 'name'}]. Empty if search is unavailable."""
    try:
        if yf_module is None:
            from . import fetch
            yf_module = fetch._yf()
        quotes = yf_module.Search(query, max_results=15, news_count=0).quotes
    except Exception:
        return []
    out, seen = [], set()
    for q in quotes or []:
        sym = str(q.get("symbol", "")).upper()
        if sym.endswith(SUFFIXES) and sym not in seen:
            seen.add(sym)
            out.append({"ticker": sym, "name": q.get("longname") or q.get("shortname") or sym})
        if len(out) >= limit:
            break
    return out


def display_name(info: dict | None, ticker: str, snapshot_info: dict | None = None) -> str:
    """Company name for headers: longName, shortName, the saved snapshot's name; the ticker only as a last resort."""
    for src in (info or {}, snapshot_info or {}):
        for k in ("longName", "shortName", "name"):
            if src.get(k):
                return str(src[k])
    return ticker or "Uploaded company"
