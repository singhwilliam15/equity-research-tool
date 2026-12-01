"""Simple, transparent valuation helpers. Inputs are always shown to the user, never hidden."""
from __future__ import annotations
import numpy as np
import pandas as pd


def multiples(price: float, shares: float, df: pd.DataFrame) -> dict:
    last = df.iloc[-1]
    mcap = price * shares
    ev = mcap + (last["debt"] if pd.notna(last["debt"]) else 0) - (last["cash"] if pd.notna(last["cash"]) else 0)
    eps = last["net_income"] / shares if shares else np.nan
    return {
        "market_cap": mcap, "enterprise_value": ev, "eps": eps,
        "pe": price / eps if eps and eps > 0 else np.nan,
        "ev_ebitda": ev / last["ebitda"] if last["ebitda"] and last["ebitda"] > 0 else np.nan,
        "price_to_book": mcap / last["equity"] if last["equity"] and last["equity"] > 0 else np.nan,
    }


def dcf_per_share(base_fcf: float, growth: float, years: int, terminal_growth: float,
                  discount_rate: float, net_debt: float, shares: float) -> float:
    if discount_rate <= terminal_growth:
        raise ValueError("Discount rate must be higher than terminal growth.")
    flows = [base_fcf * (1 + growth) ** t for t in range(1, years + 1)]
    pv = sum(f / (1 + discount_rate) ** t for t, f in enumerate(flows, start=1))
    terminal = flows[-1] * (1 + terminal_growth) / (discount_rate - terminal_growth)
    pv_terminal = terminal / (1 + discount_rate) ** years
    return (pv + pv_terminal - net_debt) / shares


def sensitivity(base_fcf, growth, years, net_debt, shares, rates, terminal_growths) -> pd.DataFrame:
    rows = {}
    for r in rates:
        rows[f"{r:.1%}"] = [dcf_per_share(base_fcf, growth, years, g, r, net_debt, shares)
                            for g in terminal_growths]
    return pd.DataFrame(rows, index=[f"g {g:.1%}" for g in terminal_growths]).T
