"""Writes a blank history file for one company: data/history/<TICKER>.csv.

    python scripts/make_history_template.py TITAN.NS

Yahoo gives about four years of statements. Fill this file by hand from the company's annual reports (or
Screener's documents list) to extend the record back to FY2016. It is merged underneath the live or saved data:
wherever Yahoo or the snapshot has a value, that value wins.

Rules for filling it in:
- Money in the same unit as the app: Rs crore for Indian companies (the `unit` column is pre-filled; a file
  whose unit differs from the company's is ignored). `shares_out` is in crore.
- `year` is the year the fiscal year ends in (FY2020 = year to 31 March 2020 = 2020).
- Leave a cell empty if the report does not give it. Never estimate.
- Keep `source` pointing at the report you took the row from, and fill `as_of` with the date you entered it.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er.schema import COLUMNS  # noqa: E402

FIRST, LAST = 2016, 2022


def template(ticker: str) -> pd.DataFrame:
    unit = "Rs crore" if ticker.upper().endswith((".NS", ".BO")) else ""
    rows = [{"year": y, **{c: None for c in COLUMNS}, "source": f"Annual report FY{y}, consolidated", "as_of": "",
             "unit": unit} for y in range(FIRST, LAST + 1)]
    return pd.DataFrame(rows, columns=["year"] + COLUMNS + ["source", "as_of", "unit"])


def main(ticker: str) -> None:
    out = ROOT / "data" / "history"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{ticker.upper()}.csv"
    if path.exists():
        raise SystemExit(f"{path} already exists; not overwriting it.")
    template(ticker).to_csv(path, index=False)
    print(f"wrote {path.relative_to(ROOT)}: fill the blank cells from the annual reports, then re-run the app")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python scripts/make_history_template.py TICKER")
    main(sys.argv[1])
