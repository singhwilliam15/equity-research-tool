"""Refresh data/snapshots/companies from live Yahoo data. Run: python scripts/make_snapshots.py [TICKER ...]
Snapshots are real pulls labelled with source and date; nothing is estimated."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import fetch

SHOWCASE = ["HDFCBANK.NS", "LT.NS", "TATASTEEL.NS", "TCS.NS", "TITAN.NS",
            "SUNPHARMA.NS", "RELIANCE.NS", "BRITANNIA.NS", "ASIANPAINT.NS", "NTPC.NS"]

for t in (sys.argv[1:] or SHOWCASE):
    r = fetch.fetch_company(t)
    if r.data is None or r.is_fallback:
        print(f"{t}: FAILED ({r.meta['note']})")
        continue
    p = fetch.save_snapshot(t, r.data, r.source, r.as_of, r.meta["unit"], r.meta["info"])
    filled = int(r.data.notna().sum().sum()); total = r.data.size
    print(f"{t}: {len(r.data)} years {list(r.data.index)}, {filled}/{total} cells filled -> {p.name}")
