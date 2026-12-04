"""Reports pipeline, part 2: checks on extracted figures, and the approval step.

Checks only report. They never change a figure. Review files are long format, one row per figure, each with its
citation: data/history/review/<TICKER>.csv with columns
report_fy, fy, column, value, file, page, label, period   (period = current | comparative)."""
from __future__ import annotations
import csv
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import COLUMNS

ROOT = Path(__file__).resolve().parent.parent
HISTORY_DIR = ROOT / "data" / "history"
REVIEW_DIR = HISTORY_DIR / "review"
REVIEW_COLUMNS = ["report_fy", "fy", "column", "value", "file", "page", "label", "period"]
BALANCE_TOL = 0.01
RESTATE_TOL = 0.01


def load_review(ticker: str, directory: Path | None = None) -> pd.DataFrame:
    p = Path(directory or REVIEW_DIR) / f"{ticker.upper()}.csv"
    if not p.exists():
        return pd.DataFrame(columns=REVIEW_COLUMNS)
    return pd.read_csv(p)


def wide_from_review(review: pd.DataFrame) -> pd.DataFrame:
    """One row per fiscal year, from the 'current' figures; a year with only a comparative figure uses that."""
    if review.empty:
        return pd.DataFrame(columns=COLUMNS)
    r = review.copy()
    r["rank"] = (r["period"] != "current").astype(int)
    r = r.sort_values(["fy", "column", "rank"]).drop_duplicates(["fy", "column"])
    return r.pivot(index="fy", columns="column", values="value").sort_index()


# --------------------------------------------------------------------- the checks
def balance_check(row, tol: float = BALANCE_TOL) -> str | None:
    """Assets should equal liabilities + equity + minority interest, within `tol`. Returns a message or None."""
    ta, tl, eq = row.get("total_assets"), row.get("total_liabilities"), row.get("equity")
    if any(pd.isna(x) for x in (ta, tl, eq)) or ta == 0:
        return None
    mi = row.get("minority_interest")
    rhs = tl + eq + (0.0 if pd.isna(mi) else mi)
    gap = abs(ta - rhs) / abs(ta)
    return None if gap <= tol else f"assets {ta:,.0f} differ from liabilities + equity + minority {rhs:,.0f} by {gap:.1%} (limit {tol:.0%})"


def year_checks(fy, row) -> list[str]:
    out = []
    rev, eb, ebit = row.get("revenue"), row.get("ebitda"), row.get("ebit")
    if pd.notna(rev) and rev <= 0:
        out.append(f"FY{fy}: revenue {rev:,.0f} is not above zero")
    if pd.notna(eb) and pd.notna(ebit) and eb < ebit:
        out.append(f"FY{fy}: EBITDA {eb:,.0f} is below EBIT {ebit:,.0f}")
    bc = balance_check(row)
    if bc:
        out.append(f"FY{fy}: {bc}")
    return out


def restated_flags(review: pd.DataFrame, tol: float = RESTATE_TOL) -> list[str]:
    """A figure's comparative-year value (in the next report) against its current-year value (in its own report)."""
    out = []
    cur = review[review["period"] == "current"].set_index(["fy", "column"])["value"]
    comp = review[review["period"] == "comparative"]
    for _, r in comp.iterrows():
        key = (r["fy"], r["column"])
        if key in cur.index and pd.notna(cur[key]) and cur[key] != 0:
            gap = abs(r["value"] - cur[key]) / abs(cur[key])
            if gap > tol:
                out.append(f"FY{int(r['fy'])} {r['column']}: {r['value']:,.0f} in the FY{int(r['report_fy'])} report against "
                           f"{cur[key]:,.0f} in its own report ({gap:.1%} gap): restated?")
    return out


def unit_jump_flags(wide: pd.DataFrame, cols=("revenue", "total_assets"), factor: float = 10.0) -> list[str]:
    """A year-on-year change of 10x or more (up or down) in revenue or total assets usually means crore, lakh and million got mixed."""
    out = []
    for c in cols:
        if c not in wide.columns:
            continue
        s = wide[c].dropna()
        for (y0, a), (y1, b) in zip(s.items(), list(s.items())[1:]):
            if a > 0 and b > 0 and (b / a >= factor or a / b >= factor):
                out.append(f"{c}: FY{int(y0)} {a:,.0f} to FY{int(y1)} {b:,.0f} is a {max(b / a, a / b):,.0f}x jump: unit problem (crore, lakh or million)?")
    return out


def run_checks(review: pd.DataFrame) -> list[str]:
    """Every failure, as a plain sentence. Empty list = nothing to report."""
    if review.empty:
        return ["No figures in the review file yet."]
    wide = wide_from_review(review)
    out = []
    for fy, row in wide.iterrows():
        out += year_checks(int(fy), row)
    out += restated_flags(review)
    out += unit_jump_flags(wide)
    return out


# --------------------------------------------------------------------- approval
def approve(ticker: str, answer: str, history_dir: Path | None = None, review_dir: Path | None = None,
            today: str | None = None, commit: bool = False) -> bool:
    """Copy the reviewed figures into data/history/<TICKER>.csv (and their citations into citations/<TICKER>.csv)
    only if `answer` is exactly 'yes'. Anything else changes nothing and returns False."""
    if (answer or "").strip().lower() != "yes":
        return False
    hist = Path(history_dir or HISTORY_DIR)
    review = load_review(ticker, review_dir)
    if review.empty:
        return False
    today = today or date.today().isoformat()
    wide = wide_from_review(review)
    path = hist / f"{ticker.upper()}.csv"
    cur = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["year"] + COLUMNS + ["source", "as_of", "unit"])
    cur = cur.set_index("year").astype(object)          # text columns (source, unit) sit beside the numbers
    pages = review.groupby("fy")["page"].apply(lambda s: ", ".join(str(int(x)) for x in sorted(set(s.dropna()))))
    for fy, row in wide.iterrows():
        fy = int(fy)
        for c in wide.columns:
            if c in COLUMNS and pd.notna(row[c]):
                cur.loc[fy, c] = float(row[c])
        cur.loc[fy, "source"] = f"Annual report FY{fy}, consolidated, page {pages.get(fy, '')}"
        cur.loc[fy, "as_of"] = today
        cur.loc[fy, "unit"] = "Rs crore"
    for c in cur.columns:
        if c in COLUMNS:
            cur[c] = pd.to_numeric(cur[c], errors="coerce")
    cur.index.name = "year"
    cur = cur.sort_index().reset_index()
    cur.to_csv(path, index=False)
    cit = hist / "citations"
    cit.mkdir(parents=True, exist_ok=True)
    review.to_csv(cit / f"{ticker.upper()}.csv", index=False)
    if commit:
        subprocess.run(["git", "add", str(path), str(cit / f"{ticker.upper()}.csv")], cwd=ROOT, check=False)
        subprocess.run(["git", "commit", "-m", f"History for {ticker.upper()} from annual reports, approved {today}"], cwd=ROOT, check=False)
    return True
