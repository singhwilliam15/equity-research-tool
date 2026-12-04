"""Quarterly results saved from XBRL result files: data/quarters/<TICKER>.csv, and the table the Growth and margins tab shows."""
from __future__ import annotations
from pathlib import Path

import pandas as pd

QUARTER_DIR = Path(__file__).resolve().parent.parent / "data" / "quarters"
QUARTER_COLUMNS = ["fy", "q", "period_end", "revenue", "pretax_income", "interest", "depreciation", "tax", "net_income",
                   "source", "as_of", "unit"]


def load(ticker: str, directory: Path | None = None) -> pd.DataFrame | None:
    p = Path(directory or QUARTER_DIR) / f"{ticker.upper()}.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    return d.sort_values(["fy", "q"]).reset_index(drop=True) if len(d) else None


def table(q: pd.DataFrame, last: int = 8) -> pd.DataFrame:
    """Last `last` quarters: revenue, EBITDA (profit before tax + finance costs + depreciation), EBITDA margin, net profit,
    and year-on-year growth of revenue and net profit against the same quarter a year earlier (blank if that quarter is
    not saved). Rows are labelled like 'Q2 FY2026'."""
    d = q.sort_values(["fy", "q"]).copy()
    d["ebitda"] = d["pretax_income"] + d["interest"].fillna(0) + d["depreciation"].fillna(0)
    d["ebitda_margin"] = d["ebitda"] / d["revenue"]
    key = d.set_index(["fy", "q"])
    for col, name in (("revenue", "revenue_yoy"), ("net_income", "net_income_yoy")):
        d[name] = [
            (r[col] / key.loc[(r["fy"] - 1, r["q"]), col] - 1) if (r["fy"] - 1, r["q"]) in key.index and key.loc[(r["fy"] - 1, r["q"]), col] > 0
            else float("nan") for _, r in d.iterrows()]
    d["label"] = "Q" + d["q"].astype(int).astype(str) + " FY" + d["fy"].astype(int).astype(str)
    return d.tail(last).set_index("label")[["revenue", "revenue_yoy", "ebitda", "ebitda_margin", "net_income", "net_income_yoy"]]
