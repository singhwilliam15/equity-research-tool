"""Ratios an analyst reads first. Every function takes the common-schema frame."""
from __future__ import annotations
import numpy as np
import pandas as pd


def cagr(series: pd.Series, years: int | None = None) -> float:
    s = series.dropna()
    if len(s) < 2 or s.iloc[0] <= 0 or s.iloc[-1] <= 0:
        return float("nan")
    n = years if years else (s.index[-1] - s.index[0])
    return float((s.iloc[-1] / s.iloc[0]) ** (1 / n) - 1)


STATUTORY_TAX = 0.2517  # India new-regime corporate rate; used only where the filing gives no tax line
DAYS = 365


def effective_tax(df: pd.DataFrame) -> pd.Series:
    """Tax / pre-tax income when both exist and the result is sensible, else the statutory rate."""
    eff = (df["tax"] / df["pretax_income"]).where(df["pretax_income"] > 0)
    return eff.where((eff >= 0) & (eff <= 0.45)).fillna(STATUTORY_TAX)


def build(df: pd.DataFrame) -> pd.DataFrame:
    m = pd.DataFrame(index=df.index)
    m["revenue_growth"] = df["revenue"].pct_change()
    m["net_income_growth"] = df["net_income"].pct_change()
    m["ebitda_margin"] = df["ebitda"] / df["revenue"]
    m["ebit_margin"] = df["ebit"] / df["revenue"]
    m["net_margin"] = df["net_income"] / df["revenue"]
    avg_equity = (df["equity"] + df["equity"].shift(1)) / 2
    avg_equity = avg_equity.fillna(df["equity"])
    m["roe"] = df["net_income"] / avg_equity
    capital_employed = df["total_assets"] - df["current_liabilities"]
    m["roce"] = df["ebit"] / capital_employed
    m["fcf"] = df["cfo"] - df["capex"].abs()
    m["fcf_margin"] = m["fcf"] / df["revenue"]
    m["cfo_to_net_income"] = df["cfo"] / df["net_income"]
    m["debt_to_equity"] = df["debt"] / df["equity"]
    m["net_debt"] = df["debt"] - df["cash"]
    m["interest_cover"] = df["ebit"] / df["interest"].abs().replace(0, np.nan)
    # DuPont: ROE = net margin x asset turnover x equity multiplier
    # all three parts use the same average balances as ROE, so they multiply back to the ROE shown
    avg_assets = ((df["total_assets"] + df["total_assets"].shift(1)) / 2).fillna(df["total_assets"])
    m["asset_turnover"] = df["revenue"] / avg_assets
    m["equity_multiplier"] = avg_assets / avg_equity

    # --- returns on capital ---
    m["tax_rate"] = effective_tax(df)
    nopat = df["ebit"] * (1 - m["tax_rate"])
    invested = df["equity"] + df["debt"] - df["cash"]
    m["nopat"] = nopat
    m["invested_capital"] = invested
    m["roic"] = nopat / invested.where(invested > 0)
    # incremental ROCE: change in EBIT per unit of change in capital employed
    d_cap = capital_employed.diff()
    m["incremental_roce"] = (df["ebit"].diff() / d_cap.where(d_cap.abs() > 1e-9))

    # --- cash quality ---
    m["cfo_to_ebitda"] = df["cfo"] / df["ebitda"]
    m["capex_to_depreciation"] = df["capex"].abs() / df["depreciation"].where(df["depreciation"] > 0)
    nwc = df["receivables"] + df["inventory"] - df["payables"]
    m["nwc"] = nwc
    m["reinvestment_rate"] = (df["capex"].abs() - df["depreciation"] + nwc.diff()) / nopat.where(nopat > 0)

    # --- leverage ---
    m["net_debt_to_ebitda"] = m["net_debt"] / df["ebitda"].where(df["ebitda"] > 0)
    # approximate: no scheduled-repayment data is free, so use debt actually repaid in the year
    m["dscr"] = df["ebitda"] / (df["interest"].abs() + df["debt_repayment"].abs()).replace(0, np.nan)

    # --- working capital (year-end balances) ---
    m["debtor_days"] = df["receivables"] / df["revenue"] * DAYS
    m["inventory_days"] = df["inventory"] / df["cogs"].where(df["cogs"] > 0) * DAYS
    m["payable_days"] = df["payables"] / df["cogs"].where(df["cogs"] > 0) * DAYS
    m["cash_conversion_cycle"] = m["debtor_days"] + m["inventory_days"] - m["payable_days"]
    return m


def debt_to_equity_ex_gold(df: pd.DataFrame, gold_metal_loans: float) -> pd.Series:
    """(Debt - gold metal loans) / equity for the latest year only: the figure is a single year's, so earlier years stay NaN."""
    out = pd.Series(np.nan, index=df.index, name="debt_to_equity_ex_gold")
    if gold_metal_loans and gold_metal_loans > 0:
        out.iloc[-1] = (df["debt"].iloc[-1] - gold_metal_loans) / df["equity"].iloc[-1]
    return out


def red_flags(df: pd.DataFrame, m: pd.DataFrame, gold_metal_loans: float = 0.0) -> list[str]:
    """Things to check. Gold metal loans (a jeweller's working capital, repaid in gold) are not counted as debt."""
    flags = []
    last3 = m.tail(3)
    if last3["cfo_to_net_income"].mean() < 0.7:
        flags.append("Cash flow from operations is below 70% of net income on average over the last 3 years: check receivables, inventory and one-off gains.")
    if len(m.dropna(subset=["ebitda_margin"])) >= 3 and m["ebitda_margin"].iloc[-1] < m["ebitda_margin"].iloc[-3] - 0.02:
        flags.append("EBITDA margin is more than 2 points lower than two years ago: find out whether cost, price or mix caused it.")
    if m["interest_cover"].iloc[-1] < 3:
        flags.append("Interest cover is below 3x: earnings cover interest thinly.")
    de = m["debt_to_equity"].iloc[-1]
    if gold_metal_loans and gold_metal_loans > 0:
        de = (df["debt"].iloc[-1] - gold_metal_loans) / df["equity"].iloc[-1]
    if de > 1:
        flags.append("Debt is higher than equity: check refinancing risk and cost of debt.")
    if (m["fcf"].tail(3) < 0).all():
        flags.append("Free cash flow has been negative for three years: growth is being funded from outside.")
    if m["roce"].iloc[-1] < 0.10:
        flags.append("ROCE is below 10%: the business earns less than a typical cost of capital.")
    return flags


def fcf_yield(fcf: float, market_cap: float) -> float:
    """Free cash flow / market cap (same unit scale)."""
    return float(fcf / market_cap) if market_cap and market_cap > 0 and pd.notna(fcf) else float("nan")
