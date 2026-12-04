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


def apply_gold_metal_loans(df: pd.DataFrame, gold: dict | None) -> pd.DataFrame:
    """Return a copy with gold metal loans reclassified from debt to an operating liability.

    gold = {"by_year": {2026: 16070.0, ...}, ...} from the assumptions file. For each year that has a figure:
    debt -= gold; a new column `gold_metal_loans` holds the amount (NaN in years without a figure).
    Years without a figure are left unchanged. Nothing is estimated for missing years."""
    out = df.copy()
    out["gold_metal_loans"] = np.nan
    by_year = (gold or {}).get("by_year") or {}
    for year, amount in by_year.items():
        y = int(year)
        if y in out.index and pd.notna(amount) and amount:
            out.loc[y, "gold_metal_loans"] = float(amount)
            out.loc[y, "debt"] = out.loc[y, "debt"] - float(amount)
    return out


def _gold_col(df: pd.DataFrame) -> pd.Series:
    return df["gold_metal_loans"].fillna(0.0) if "gold_metal_loans" in df.columns else pd.Series(0.0, index=df.index)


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
    nwc = df["receivables"] + df["inventory"] - df["payables"] - _gold_col(df)     # gold metal loans fund the gold inventory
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


def debt_to_equity_reported(df: pd.DataFrame) -> pd.Series:
    """Debt to equity as the company reports it: reclassified gold metal loans put back into debt."""
    return (df["debt"] + _gold_col(df)) / df["equity"]


SCALING_MARGIN, SCALING_GROWTH = 0.05, 0.25


def is_scaling_company(df: pd.DataFrame, m: pd.DataFrame) -> bool:
    """True for a company still scaling or only just profitable: latest EBIT margin below 5% with a revenue CAGR above
    25%, or an operating loss in any of the last 3 years. Needs the statements (for revenue) as well as the metrics."""
    margins = m["ebit_margin"].dropna()
    if not len(margins):
        return False
    g = cagr(df["revenue"])
    if margins.iloc[-1] < SCALING_MARGIN and pd.notna(g) and g > SCALING_GROWTH:
        return True
    return bool((margins.tail(3) < 0).any())


def net_debt_with_treasury(df: pd.DataFrame) -> float:
    """Latest debt less cash, short-term investments and long-term treasury investments (when the column exists)."""
    last = df.iloc[-1]
    cash = sum(float(last[c]) for c in ("cash", "short_term_investments", "long_term_investments")
               if c in df.columns and pd.notna(last[c]))
    return (float(last["debt"]) if pd.notna(last["debt"]) else 0.0) - cash


def loss_start_note(series: pd.Series) -> str | None:
    """When a growth figure cannot be worked out because the first year was a loss: 'not meaningful (loss in FY2023),
    profitable since FY2025'. None when the first year was positive."""
    s = series.dropna()
    if not len(s) or s.iloc[0] > 0:
        return None
    first_loss = int(s.index[0])
    later = [int(y) for y, x in s.items() if x > 0 and y > s.index[0]]
    # profitable since: first year after which every year is positive
    since = None
    for y in sorted(later):
        if all(s[s.index >= y] > 0):
            since = y
            break
    return (f"not meaningful (loss in FY{first_loss}), profitable since FY{since}" if since
            else f"not meaningful (loss in FY{first_loss})")


def red_flags(df: pd.DataFrame, m: pd.DataFrame) -> list[str]:
    """Things to check. Debt is already net of any reclassified gold metal loans (apply_gold_metal_loans)."""
    flags = []
    last3 = m.tail(3)
    if last3["cfo_to_net_income"].mean() < 0.7:
        flags.append("Cash flow from operations is below 70% of net income on average over the last 3 years: check receivables, inventory and one-off gains.")
    if len(m.dropna(subset=["ebitda_margin"])) >= 3 and m["ebitda_margin"].iloc[-1] < m["ebitda_margin"].iloc[-3] - 0.02:
        flags.append("EBITDA margin is more than 2 points lower than two years ago: find out whether cost, price or mix caused it.")
    if m["interest_cover"].iloc[-1] < 3:
        if net_debt_with_treasury(df) <= 0:
            flags.append("Net cash company: interest is mostly on leases, so the interest cover test is not used.")
        else:
            flags.append("Interest cover is below 3x: earnings cover interest thinly.")
    if m["debt_to_equity"].iloc[-1] > 1:
        flags.append("Debt is higher than equity: check refinancing risk and cost of debt.")
    if (m["fcf"].tail(3) < 0).all():
        flags.append("Free cash flow has been negative for three years: growth is being funded from outside.")
    if m["roce"].iloc[-1] < 0.10:
        flags.append("ROCE is below 10%: the business earns less than a typical cost of capital.")
    return flags


def fcf_yield(fcf: float, market_cap: float) -> float:
    """Free cash flow / market cap (same unit scale)."""
    return float(fcf / market_cap) if market_cap and market_cap > 0 and pd.notna(fcf) else float("nan")
