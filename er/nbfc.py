"""NBFC view. A non-bank lender funds itself by borrowing, not deposits, so its economics are the spread
between what it earns on loans and what it pays on borrowings, and how far it is levered.

Derived from the common-schema frame as labelled proxies. Yahoo's operating-expense line is not reliable for
NBFCs (it shows a few tens of crore for a company with thousands of crore of costs), so no cost ratios are
derived. Asset quality (stage 3 / gross NPA), capital (CRAR) and credit cost come only from the company's own
disclosures, saved with a source in data/snapshots/banks/<ticker>.csv, exactly as for banks.
"""
from __future__ import annotations
import pandas as pd

from . import banks
from .banks import _avg

NBFC_BREAK_GROWTH = 0.60       # NBFCs grow fast; only a jump this large suggests a merger or restructuring


def derive_nbfc(df: pd.DataFrame) -> pd.DataFrame:
    d = pd.DataFrame(index=df.index)
    loans = df["net_loans"]
    nii = df["net_interest_income"]
    d["nii"] = nii
    d["nii_growth"] = nii.pct_change()
    d["loans_proxy"] = loans                                                   # on-balance-sheet loans, not total AUM
    d["loan_growth"] = loans.pct_change()
    d["yield_proxy"] = df["interest_income"] / _avg(loans)
    d["cost_of_borrowings_proxy"] = df["interest"].abs() / _avg(df["debt"])
    d["spread_proxy"] = d["yield_proxy"] - d["cost_of_borrowings_proxy"]
    d["nim_proxy"] = nii / _avg(loans)
    d["debt_to_equity"] = df["debt"] / df["equity"]
    d["equity_multiplier"] = df["total_assets"] / df["equity"]
    d["borrowings_to_liabilities"] = df["debt"] / df["total_liabilities"]
    d["borrowing_growth"] = df["debt"].pct_change()
    d["loans_to_assets"] = loans / df["total_assets"]
    d["roa"] = df["net_income"] / _avg(df["total_assets"])
    d["roe"] = df["net_income"] / _avg(df["equity"])
    d["asset_growth"] = df["total_assets"].pct_change()
    d["structural_break"] = d["asset_growth"] > NBFC_BREAK_GROWTH
    return d


RULES = {
    "nim_proxy": ("NIM proxy (NII / average loans)", True, 0.003,
                  {"up": ("good", "Loan yields may be rising faster than borrowing costs, or the mix may be moving to higher-yield products.", "Check product mix and whether any gain is one-off."),
                   "down": ("bad", "Borrowing costs may be rising faster than yields, or lower-yield products may be growing faster.", "Check the cost of borrowings, funding mix and pricing power.")}),
    "spread_proxy": ("Spread proxy (yield on loans - cost of borrowings)", True, 0.003,
                  {"up": ("good", "The gap between what the company earns and pays is widening.", "Check whether yields rose from riskier lending."),
                   "down": ("bad", "The gap between what the company earns and pays is narrowing.", "Check the repricing of borrowings against loans and the share of floating-rate funding.")}),
    "cost_of_borrowings_proxy": ("Cost of borrowings (proxy)", True, 0.003,
                  {"up": ("bad", "Funding is getting more expensive, from market rates, the funding mix or a rating change.", "Check the mix of bank loans, bonds and commercial paper, and the rating."),
                   "down": ("good", "Funding may be getting cheaper, from lower rates, a better rating or a better mix.", "Check whether it is a lagged effect of lower rates that could reverse.")}),
    "debt_to_equity": ("Debt to equity", False, 0.3,
                  {"up": ("depends", "Growth is being funded more with borrowings than equity.", "Check capital adequacy headroom and the maturity profile of borrowings."),
                   "down": ("depends", "More equity cushion per unit of debt, from retained profit or a capital raise.", "Check whether growth or returns slowed as a result.")}),
    "loan_growth": ("Loan growth", True, 0.03,
                  {"up": ("depends", "Loans are growing faster, lifting income and risk together.", "Check the quality of new lending and how it is funded."),
                   "down": ("depends", "Loan growth is slowing, from weaker demand or deliberate caution.", "Check management commentary and asset quality.")}),
    "roa": ("ROA", True, 0.003,
                  {"up": ("good", "More profit per unit of assets.", "Check for lower credit costs or one-off gains rather than better core earnings."),
                   "down": ("bad", "Profit per unit of assets is falling, from spreads, costs or credit costs.", "Check which of spread, costs or provisions moved.")}),
    "roe": ("ROE", True, 0.01,
                  {"up": ("depends", "Higher profit per unit of equity, from better earnings or more leverage.", "Check debt to equity and capital adequacy."),
                   "down": ("depends", "Equity may be growing faster than profit, or earnings may be weaker.", "Check equity growth against profit growth.")}),
}


def interpret_nbfc(d: pd.DataFrame, reported: pd.DataFrame | None, lookback: int = 3) -> list[dict]:
    return banks.interpret_bank(d, reported, lookback, rules_table=RULES, min_car=banks.RBI_MIN_CRAR_NBFC)
