"""Read XBRL result files from data/inbox/ (<TICKER>_Q<n>FY<year>.xml) into data/quarters/<TICKER>.csv.

Usage: python scripts/extract_quarters.py TITAN.NS --divisor 1e7
--divisor converts the rupees in the file to the table's unit (1e7 = Rs crore if the file states full rupees; 1e5 would
give lakh). You must say it: the script prints the raw figures first so you can see what the file holds. Then run
scripts/check_history.py-style judgment by eye: nothing is estimated and a tag that is missing stays blank."""
import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import quarters, reports


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--divisor", type=float, required=True)
    a = ap.parse_args(argv)
    t = a.ticker.upper()
    files = reports.inbox_files(t)["quarters"]
    if not files:
        print(f"No <TICKER>_Q<n>FY<year>.xml files for {t} in data/inbox/. Download the XBRL result files by hand "
              "(BSE or NSE corporate filings, Financial Results) and save them there.")
        return 1
    rows = []
    for (fy, q), path in sorted(files.items()):
        mapped = reports.map_facts(reports.parse_xbrl(path.read_bytes()))
        print(f"{path.name}: " + ", ".join(f"{k}={v['value']:,.0f} [{v['tag']}]" for k, v in mapped.items()))
        row = {"fy": fy, "q": q, "period_end": next((v["end"] for v in mapped.values()), ""),
               "source": f"{path.name}, tags " + ", ".join(v["tag"] for v in mapped.values()), "as_of": date.today().isoformat(),
               "unit": {1e7: "Rs crore", 1e5: "Rs lakh", 1e6: "Rs million"}.get(a.divisor, f"divided by {a.divisor:g}")}
        for col in ("revenue", "pretax_income", "interest", "depreciation", "tax", "net_income"):
            row[col] = mapped[col]["value"] / a.divisor if col in mapped else float("nan")
        rows.append(row)
    out = quarters.QUARTER_DIR / f"{t}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows)[quarters.QUARTER_COLUMNS].to_csv(out, index=False)
    print(f"Wrote {len(rows)} quarter(s) to {out}. Review before committing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
