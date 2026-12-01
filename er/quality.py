"""Quality and management measures. Pure functions on the common-schema frame.

Everything here either comes from the financial statements already loaded, from a dated snapshot file,
or from a reviewed record with a source link. Nothing is estimated.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd

QUALITY_DIR = Path(__file__).resolve().parent.parent / "data" / "quality"
SHAREHOLDING_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "shareholding"
ITEM_TYPES = ("related_party", "auditor_remark", "contingent_liability")
SHAREHOLDING_COLUMNS = ["date", "promoter_pct", "pledged_pct_of_promoter", "fii_pct", "dii_pct", "source",
                        "source_url", "as_of"]


# ------------------------------------------------------------ earnings vs cash
def earnings_vs_cash(df: pd.DataFrame, window: int = 3) -> dict:
    """Profit against cash by year, and over the last `window` years taken together.

    accrual_ratio = (net income - CFO) / net income. Positive means profit not yet backed by cash.
    """
    t = pd.DataFrame({"net_income": df["net_income"], "cfo": df["cfo"]})
    t["cfo_to_ni"] = t["cfo"] / t["net_income"].where(t["net_income"] > 0)
    t["gap"] = t["net_income"] - t["cfo"]
    last = t.dropna(subset=["net_income", "cfo"]).tail(window)
    cum_ni, cum_cfo = last["net_income"].sum(), last["cfo"].sum()
    cum_ratio = float(cum_cfo / cum_ni) if len(last) == window and cum_ni > 0 else float("nan")
    if np.isnan(cum_ratio):
        flag = "Not enough years with both profit and cash flow."
    elif cum_ratio < 0.7:
        flag = (f"Over the last {window} years cash from operations was {cum_ratio:.0%} of net income. "
                "Possible meaning: profit is being tied up in receivables or inventory, or includes non-cash gains. "
                "Check working capital and other income.")
    elif cum_ratio > 1.3:
        flag = (f"Cash from operations was {cum_ratio:.0%} of net income over {window} years. "
                "Possible meaning: strong collections or large non-cash charges. Check that it is not a one-off working-capital release.")
    else:
        flag = f"Cash from operations was {cum_ratio:.0%} of net income over {window} years, a normal range (70% to 130%)."
    return {"table": t, "window": window, "cum_ratio": cum_ratio, "flag": flag}


# --------------------------------------------------------- capital allocation
def capital_allocation(df: pd.DataFrame, window: int = 3) -> dict:
    """Where operating cash went over the last `window` years.

    Shares are of cumulative CFO. Needs CFO, capex, dividends and buybacks in every year used; any year
    missing one of them is left out (and the count of years used is returned) rather than guessed.
    """
    t = pd.DataFrame({
        "cfo": df["cfo"], "capex": df["capex"].abs(),
        "dividends": df["dividends_paid"].abs(), "buybacks": df["buybacks"].abs(),
        "debt_repaid": df["debt_repayment"].abs(), "debt_raised": df["debt_issued"],
        "net_income": df["net_income"]})
    ok = t.dropna(subset=["cfo", "capex", "dividends"]).copy()
    ok["buybacks"] = ok["buybacks"].fillna(0.0)  # a blank buyback line means none was reported
    ok["after_returns"] = ok["cfo"] - ok["capex"] - ok["dividends"] - ok["buybacks"]
    ok["net_borrowing"] = ok["debt_raised"] - ok["debt_repaid"]
    win = ok.tail(window)
    tot = win["cfo"].sum()
    out = {"table": ok, "years_used": list(win.index), "window": window}
    if len(win) == 0 or tot <= 0:
        out["shares"] = {}
        out["payout_ratio"] = out["reinvestment_rate"] = float("nan")
        return out
    out["shares"] = {"Capex": win["capex"].sum() / tot, "Dividends": win["dividends"].sum() / tot,
                     "Buybacks": win["buybacks"].sum() / tot, "Left over": win["after_returns"].sum() / tot}
    ni = win["net_income"].sum()
    out["payout_ratio"] = float((win["dividends"].sum() + win["buybacks"].sum()) / ni) if ni > 0 else float("nan")
    out["reinvestment_rate"] = float(win["capex"].sum() / tot)
    nb = win["net_borrowing"].dropna()
    out["net_borrowing"] = float(nb.sum()) if len(nb) == len(win) else float("nan")
    return out


def allocation_reading(a: dict) -> str:
    """One hedged sentence about the allocation mix."""
    if not a.get("shares"):
        return "Not enough data to read capital allocation."
    s = a["shares"]
    bits = [f"Over {len(a['years_used'])} years, {s['Capex']:.0%} of operating cash went to capex, "
            f"{s['Dividends']:.0%} to dividends and {s['Buybacks']:.0%} to buybacks; {s['Left over']:.0%} was left over."]
    if pd.notna(a.get("payout_ratio")) and a["payout_ratio"] > 1.0:
        bits.append("Shareholder payouts exceeded net income: check whether this is funded from cash on hand or new borrowing.")
    if s["Left over"] < 0:
        bits.append("Spending exceeded operating cash: the gap was met by cash on hand or borrowing.")
    if pd.notna(a.get("net_borrowing")) and a["net_borrowing"] > 0 and s["Left over"] < 0.05:
        bits.append("Net borrowing was positive while little cash was left over: check what the debt is funding.")
    bits.append("Possible meaning only: compare with stated plans and with peers.")
    return " ".join(bits)


# --------------------------------------------------------------- shareholding
def load_shareholding(ticker: str, directory: Path | None = None) -> pd.DataFrame | None:
    """Promoter / pledge rows saved by hand from the BSE shareholding pattern. None if none saved."""
    p = Path(directory or SHAREHOLDING_DIR) / f"{ticker.upper()}.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    if d.empty:
        return None
    d["date"] = pd.to_datetime(d["date"])
    return d.sort_values("date")


def pledge_flag(row) -> str:
    """Plain reading of the latest saved pledge percentage (of promoter holding)."""
    v = row.get("pledged_pct_of_promoter")
    if pd.isna(v):
        return "Pledge not recorded."
    if v >= 25:
        return f"{v:.1f}% of promoter shares pledged: high. Possible meaning: promoters have borrowed against their stake. Check why and the lenders' trigger prices."
    if v > 0:
        return f"{v:.1f}% of promoter shares pledged: some pledge. Check the trend in the next filings."
    return "No promoter shares pledged in the latest saved filing."


# ------------------------------------------------------ reviewed qualitative items
def validate_item(i: dict) -> list[str]:
    p = [f"missing {k}" for k in ["type", "fy", "summary", "quote", "passage", "source", "source_url", "page", "reviewed_by"]
         if k not in i or i[k] in (None, "")]
    if p:
        return p
    if i["type"] not in ITEM_TYPES:
        p.append(f"type must be one of {ITEM_TYPES}")
    if not str(i["source_url"]).startswith("http"):
        p.append("source_url must be a link")
    if " ".join(i["quote"].split()) not in " ".join(i["passage"].split()):
        p.append("quote is not inside the stored source passage")
    return p


def load_items(ticker: str, directory: Path | None = None) -> list[dict]:
    p = Path(directory or QUALITY_DIR) / f"{ticker.upper()}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf8")).get("items", [])
