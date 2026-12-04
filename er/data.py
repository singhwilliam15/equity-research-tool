"""Data loading: live (yfinance) or uploaded CSV/Excel. Both return the common schema."""
from __future__ import annotations
import pandas as pd
import numpy as np
from .schema import COLUMNS

# yfinance row names, first match wins
_MAP = {
    "revenue": ["Total Revenue", "Operating Revenue"],
    "ebitda": ["EBITDA", "Normalized EBITDA"],
    "ebit": ["EBIT", "Operating Income"],
    "net_income": ["Net Income", "Net Income Common Stockholders"],
    "interest": ["Interest Expense", "Interest Expense Non Operating"],
    "equity": ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"],
    "debt": ["Total Debt"],
    "total_assets": ["Total Assets"],
    "current_liabilities": ["Current Liabilities", "Total Current Liabilities"],
    "cash": ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"],
    "cfo": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "capex": ["Capital Expenditure"],
    "cogs": ["Cost Of Revenue", "Reconciled Cost Of Revenue"],
    "gross_profit": ["Gross Profit"],
    "sga": ["Selling General And Administration"],
    "depreciation": ["Depreciation And Amortization", "Depreciation Amortization Depletion",
                     "Reconciled Depreciation"],
    "pretax_income": ["Pretax Income"],
    "tax": ["Tax Provision"],
    "receivables": ["Accounts Receivable", "Receivables"],
    "inventory": ["Inventory"],
    "payables": ["Accounts Payable", "Payables"],
    "current_assets": ["Current Assets", "Total Current Assets"],
    "ppe": ["Net PPE"],
    "total_liabilities": ["Total Liabilities Net Minority Interest"],
    "retained_earnings": ["Retained Earnings"],
    "long_term_debt": ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"],
    "debt_repayment": ["Repayment Of Debt"],
    "shares_out": ["Ordinary Shares Number", "Share Issued"],
    "dividends_paid": ["Cash Dividends Paid", "Common Stock Dividend Paid"],
    "buybacks": ["Repurchase Of Capital Stock", "Common Stock Payments"],
    "debt_issued": ["Issuance Of Debt", "Long Term Debt Issuance"],
    # bank lines (blank for most non-financial companies)
    "interest_income": ["Interest Income"],
    "net_interest_income": ["Net Interest Income"],
    "net_loans": ["Net Loan", "Loans Receivable"],
    "investments": ["Investments And Advances", "Available For Sale Securities"],
    "staff_cost": ["Salaries And Wages"],
    "opex": ["General And Administrative Expense", "Operating Expense"],
    # equity bridge (row names checked against Yahoo balance sheets for Reliance and TCS)
    "minority_interest": ["Minority Interest"],
    "short_term_investments": ["Other Short Term Investments", "Short Term Investments"],
    "equity_investments": ["Long Term Equity Investment", "Investments In Other Ventures Under Equity Method"],
    # Yahoo's non-current "Investmentin Financial Assets" (held-to-maturity + available-for-sale securities). Checked on
    # ETERNAL, SWIGGY and the nine other showcase companies (2026-12-04): it is separate from "Long Term Equity
    # Investment" (equity-method stakes) and from "Other Short Term Investments", so nothing is counted twice.
    "long_term_investments": ["Investmentin Financial Assets"],
}
# which statement each line comes from
_STMT = {c: "income" for c in ["revenue", "ebitda", "ebit", "net_income", "interest", "cogs",
                               "gross_profit", "sga", "pretax_income", "tax", "interest_income",
                               "net_interest_income", "staff_cost", "opex"]}
_STMT.update({c: "balance" for c in ["net_loans", "investments", "minority_interest",
                                     "short_term_investments", "equity_investments", "long_term_investments"]})
_STMT.update({c: "balance" for c in ["equity", "debt", "total_assets", "current_liabilities", "cash",
                                     "receivables", "inventory", "payables", "current_assets", "ppe",
                                     "total_liabilities", "retained_earnings", "long_term_debt",
                                     "shares_out"]})
_STMT.update({c: "cash" for c in ["cfo", "capex", "depreciation", "debt_repayment",
                                  "dividends_paid", "buybacks", "debt_issued"]})


def _pick(frame: pd.DataFrame, names: list[str]) -> pd.Series:
    for n in names:
        if n in frame.index:
            return frame.loc[n]
    return pd.Series(dtype=float)


def from_yfinance_frames(income: pd.DataFrame, balance: pd.DataFrame, cash: pd.DataFrame) -> pd.DataFrame:
    """Turn the three yfinance statements into the common schema (testable without network)."""
    frames = {"income": income, "balance": balance, "cash": cash}
    ends = {}
    for col_ in income.columns:                       # fiscal year -> the date that period ended (kept for checks and FX)
        ends[pd.Timestamp(col_).year] = pd.Timestamp(col_).date().isoformat()
    out = {}
    for col in COLUMNS:
        s = _pick(frames[_STMT[col]], _MAP[col])
        s.index = [pd.Timestamp(i).year for i in s.index]
        out[col] = s
    df = pd.DataFrame(out).reindex(columns=COLUMNS).sort_index()
    df = df[~df.index.duplicated(keep="last")].astype(float)
    if "Cash And Cash Equivalents" not in balance.index:
        # cash then came from Yahoo's combined "cash and short-term investments" row, which already holds them
        df["short_term_investments"] = np.nan
    # yfinance often returns a blank or partial oldest year: keep only years with a P&L or balance sheet
    df = df.dropna(subset=["revenue", "total_assets"], how="all")
    df.attrs["period_ends"] = {int(y): ends[int(y)] for y in df.index if int(y) in ends}
    return df


def fetch_live(ticker: str):
    """Returns (schema frame, info dict). Raises RuntimeError with a plain message on failure."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    try:
        income, balance, cash = t.financials, t.balance_sheet, t.cashflow
        info = t.info or {}
    except Exception as e:  # network, rate limit, bad ticker
        raise RuntimeError(f"Could not fetch {ticker}: {e}") from e
    if income is None or income.empty:
        raise RuntimeError(f"No financial statements returned for {ticker}. "
                           "Use the NSE form 'MARUTI.NS' or upload a file instead.")
    return from_yfinance_frames(income, balance, cash), info


def load_upload(file) -> pd.DataFrame:
    """CSV or Excel with a 'year' column and any of the schema columns."""
    name = getattr(file, "name", "").lower()
    raw = pd.read_excel(file) if name.endswith((".xlsx", ".xls")) else pd.read_csv(file)
    raw.columns = [str(c).strip().lower().replace(" ", "_") for c in raw.columns]
    if "year" not in raw.columns:
        raise ValueError("The file needs a 'year' column, one row per fiscal year.")
    raw = raw.set_index("year").sort_index()
    for c in COLUMNS:
        if c not in raw.columns:
            raw[c] = np.nan
    return raw[COLUMNS].apply(pd.to_numeric, errors="coerce")


def merge_preferring_upload(live: pd.DataFrame | None, upload: pd.DataFrame | None) -> pd.DataFrame:
    """Uploaded values win where both exist, so you can extend yfinance's ~4 years back to 10."""
    if live is None:
        return upload
    if upload is None:
        return live
    return upload.combine_first(live).sort_index()
