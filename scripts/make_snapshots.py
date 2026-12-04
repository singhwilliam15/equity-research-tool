"""Refresh data/snapshots/companies from live Yahoo data. Run: python scripts/make_snapshots.py [TICKER ...]
Snapshots are real pulls labelled with source and date; nothing is estimated."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json
from er import fetch, peers as peers_mod

SHOWCASE = ["HDFCBANK.NS", "LT.NS", "TATASTEEL.NS", "TCS.NS", "TITAN.NS",
            "SUNPHARMA.NS", "RELIANCE.NS", "BRITANNIA.NS", "ASIANPAINT.NS", "NTPC.NS", "ETERNAL.NS"]

def peer_tickers() -> list[str]:
    doc = json.loads(peers_mod.PEERS_FILE.read_text(encoding="utf8"))
    out = []
    for e in doc["companies"].values():
        out += [p["ticker"] for p in e["peers"] if p["ticker"] not in out and p["ticker"] not in SHOWCASE]
    ind = json.loads(peers_mod.INDUSTRY_FILE.read_text(encoding="utf8"))
    for e in ind["industries"].values():
        out += [p["ticker"] for p in e["peers"] if p["ticker"] not in out and p["ticker"] not in SHOWCASE]
    return out


# "--prices": add a dated price and share count to the existing snapshots of the ten showcase companies and all peers,
# without touching any statement figure.
# default: the ten showcase companies' peers (saved with price and share count so peer multiples work offline).
# pass tickers to refresh specific ones; pass "--showcase" to refresh the ten showcase companies as well.
args = sys.argv[1:]
if args == ["--prices"]:
    for t in SHOWCASE + peer_tickers():
        q = fetch.latest_price(t)
        info = fetch.load_snapshot(t).meta["info"]
        sh, _ = fetch.shares_from_yahoo(t, info)
        if q.price and q.kind != "snapshot":
            fetch.update_snapshot_quote(t, q, sh)
            print(f"{t}: price {q.price:,.2f} ({q.kind}, {q.as_of}), shares {sh}")
        else:
            print(f"{t}: FAILED to get a live price")
    sys.exit(0)
if not args:
    targets = peer_tickers()
elif args == ["--showcase"]:
    targets = SHOWCASE + peer_tickers()
else:
    targets = args
for t in targets:
    r = fetch.fetch_company(t)
    if r.data is None or r.is_fallback:
        print(f"{t}: FAILED ({r.meta['note']})")
        continue
    q = fetch.latest_price(t)
    info = dict(r.meta["info"])
    if q.price and q.kind != "snapshot":
        info["currentPrice"] = q.price
        info["price_as_of"] = q.as_of.isoformat() if q.as_of is not None else ""
    p = fetch.save_snapshot(t, r.data, r.source, r.as_of, r.meta["unit"], info, r.meta.get("period_ends"), r.meta.get("fx_note", ""))
    filled = int(r.data.notna().sum().sum()); total = r.data.size
    print(f"{t}: {len(r.data)} years {list(r.data.index)}, {filled}/{total} cells filled -> {p.name}")
