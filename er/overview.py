"""Content for the Overview tab: latest-year cards, a year-by-year table and plain-English highlights.
Everything is calculated from the statements already loaded; nothing is estimated."""
from __future__ import annotations
import pandas as pd

from . import metrics


def _last(s: pd.Series):
    s = s.dropna()
    return float(s.iloc[-1]) if len(s) else float("nan")


def _yoy(s: pd.Series) -> float:
    s = s.dropna()
    if len(s) < 2 or s.iloc[-2] <= 0 or s.iloc[-1] <= 0:
        return float("nan")
    return float(s.iloc[-1] / s.iloc[-2] - 1)


def latest_cards(df: pd.DataFrame, m: pd.DataFrame, lender: bool = False) -> list[dict]:
    """[{label, value, change, kind}] for the latest year. kind: 'money' or 'pct'. change = year-on-year (or None)."""
    cards = [{"label": "Revenue", "value": _last(df["revenue"]), "change": _yoy(df["revenue"]), "kind": "money"},
             {"label": "Net income", "value": _last(df["net_income"]), "change": _yoy(df["net_income"]), "kind": "money"}]
    if not lender:
        cards.insert(1, {"label": "EBITDA", "value": _last(df["ebitda"]), "change": _yoy(df["ebitda"]), "kind": "money"})
        cards.append({"label": "Free cash flow", "value": _last(m["fcf"]), "change": None, "kind": "money"})
        nd = metrics.net_debt_with_treasury(df)
        cards.append({"label": "Net debt (negative = net cash)", "value": nd, "change": None, "kind": "money"})
    return cards


def history_table(df: pd.DataFrame, m: pd.DataFrame, lender: bool = False) -> pd.DataFrame:
    """One column per fiscal year. Money rows in the statement unit, ratios as fractions."""
    rows = {"Revenue": df["revenue"], "Revenue growth": m["revenue_growth"], "Net income": df["net_income"],
            "Net margin": m["net_margin"], "ROE": m["roe"]}
    if not lender:
        rows = {"Revenue": df["revenue"], "Revenue growth": m["revenue_growth"], "EBITDA": df["ebitda"],
                "EBITDA margin": m["ebitda_margin"], "EBIT margin": m["ebit_margin"], "Net income": df["net_income"],
                "Net margin": m["net_margin"], "Free cash flow": m["fcf"], "ROE": m["roe"], "ROCE": m["roce"],
                "Debt to equity": m["debt_to_equity"]}
    return pd.DataFrame(rows).T


PERCENT_ROWS = {"Revenue growth", "EBITDA margin", "EBIT margin", "Net margin", "ROE", "ROCE"}


def highlights(df: pd.DataFrame, m: pd.DataFrame, lender: bool = False, growth: float | None = None) -> list[str]:
    """Plain facts from the numbers, each one a sentence. No view on the share price."""
    out = []
    n = len(df.dropna(how="all"))
    g = metrics.cagr(df["revenue"]) if growth is None else growth       # a lender passes its merger-adjusted figure
    y = _yoy(df["revenue"])
    if pd.notna(y):
        trend = f"; the compound rate over the {n} years of data is {g:.1%} a year" if pd.notna(g) and n >= 3 else ""
        out.append(f"Revenue {'grew' if y >= 0 else 'fell'} {abs(y):.1%} in the latest year{trend}.")
    note = metrics.loss_start_note(df["net_income"])
    if note:
        out.append(f"Net income growth is {note}.")
    if not lender:
        em = m["ebitda_margin"].dropna()
        if len(em) >= 3:
            d = em.iloc[-1] - em.iloc[0]
            out.append(f"EBITDA margin moved from {em.iloc[0]:.1%} to {em.iloc[-1]:.1%} over the period "
                       f"({'up' if d > 0.005 else 'down' if d < -0.005 else 'about flat'}).")
        nd = metrics.net_debt_with_treasury(df)
        if pd.notna(nd):
            out.append("The company holds more cash and treasury investments than debt (net cash)." if nd <= 0 else
                       f"Net debt is {nd:,.0f} (debt less cash and investments); that is "
                       f"{nd / df['ebitda'].dropna().iloc[-1]:.1f}x EBITDA." if len(df["ebitda"].dropna()) and df["ebitda"].dropna().iloc[-1] > 0
                       else f"Net debt is {nd:,.0f} (debt less cash and investments).")
        c = m["cfo_to_net_income"].dropna()
        if len(c) and pd.notna(c.iloc[-1]):
            out.append(f"Cash flow from operations was {c.iloc[-1]:.1f}x net income in the latest year"
                       f"{' (earnings are backed by cash)' if c.iloc[-1] >= 1 else ' (below net income: check receivables and one-offs)'}.")
        r = m["roce"].dropna()
        if len(r):
            out.append(f"Return on capital employed is {r.iloc[-1]:.1%} against a rough cost of capital of 10 to 12%.")
    else:
        r = m["roe"].dropna()
        if len(r):
            out.append(f"Return on equity calculated from Yahoo's statements is {r.iloc[-1]:.1%}; for a lender prefer the reported figure.")
    return out
