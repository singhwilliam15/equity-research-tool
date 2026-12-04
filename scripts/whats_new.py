"""List the annual reports and quarterly results that should exist by now but are not saved, and where to get them.
Does not download anything and is not scheduled. Usage: python scripts/whats_new.py"""
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import quarters, reports, reconcile, whatsnew
from er.historycheck import HISTORY_DIR


def have_annual(t: str) -> set[int]:
    p = HISTORY_DIR / f"{t}.csv"
    got = set()
    if p.exists():
        d = pd.read_csv(p)
        if "revenue" in d.columns:
            got |= {int(y) for y in d.loc[d["revenue"].notna(), "year"]}
    from er import fetch
    snap = fetch.load_snapshot(t)
    if snap is not None and snap.data is not None:
        got |= {int(y) for y in snap.data.index}             # the saved Yahoo snapshot already covers these years
    return got


def main() -> int:
    reg = json.loads((reports.ROOT / "data" / "ir_pages.json").read_text(encoding="utf8"))["companies"]
    today = date.today()
    for t in reconcile.SHOWCASE:
        q = quarters.load(t)
        hq = set() if q is None else {(int(r.fy), int(r.q)) for r in q.itertuples()}
        miss = whatsnew.missing(today, have_annual(t), hq)
        page = reg.get(t, {}).get("ir_annual_reports_url") or "the company's investor-relations page"
        print(f"\n{t}")
        if not miss["annual"] and not miss["quarters"]:
            print("  nothing due")
        for y in miss["annual"]:
            print(f"  annual report FY{y}: save as data/inbox/{t}_AR_FY{y}.pdf from {page}")
        for fy, qq in miss["quarters"]:
            print(f"  Q{qq} FY{fy} results (XBRL): save as data/inbox/{t}_Q{qq}FY{fy}.xml from BSE or NSE corporate filings, Financial Results")
    return 0


if __name__ == "__main__":
    sys.exit(main())
