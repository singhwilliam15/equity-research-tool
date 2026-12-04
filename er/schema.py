"""Common data shape used everywhere in the app.

One row per fiscal year, index = year (int). All money columns in the same unit
(Rs crore for Indian companies, millions otherwise). Missing values are allowed;
anything that needs a missing value returns NaN and is never estimated.
"""
CORE = [
    "revenue", "ebitda", "ebit", "net_income", "interest",
    "equity", "debt", "total_assets", "current_liabilities", "cash",
    "cfo", "capex",
]
EXTRA = [
    "cogs", "gross_profit", "sga", "depreciation", "pretax_income", "tax",
    "receivables", "inventory", "payables", "current_assets", "ppe",
    "total_liabilities", "retained_earnings", "long_term_debt",
    "debt_repayment", "shares_out", "dividends_paid", "buybacks", "debt_issued",
    "interest_income", "net_interest_income", "net_loans", "investments", "staff_cost", "opex",
    "minority_interest", "short_term_investments", "equity_investments", "long_term_investments",
]
COLUMNS = CORE + EXTRA
# shares_out is a count (crore for INR frames, millions otherwise), not money
LABELS = {
    "revenue": "Revenue", "ebitda": "EBITDA", "ebit": "EBIT (operating profit after depreciation)",
    "net_income": "Net income", "interest": "Interest expense",
    "equity": "Shareholders' equity", "debt": "Total debt", "total_assets": "Total assets",
    "current_liabilities": "Current liabilities", "cash": "Cash and equivalents",
    "cfo": "Cash flow from operations", "capex": "Capital expenditure",
    "cogs": "Cost of revenue", "gross_profit": "Gross profit", "sga": "SG&A expense",
    "depreciation": "Depreciation and amortisation", "pretax_income": "Pre-tax income",
    "tax": "Tax provision", "receivables": "Receivables", "inventory": "Inventory",
    "payables": "Payables", "current_assets": "Current assets", "ppe": "Net PP&E",
    "total_liabilities": "Total liabilities", "retained_earnings": "Retained earnings",
    "long_term_debt": "Long-term debt", "debt_repayment": "Debt repaid (cash flow)",
    "shares_out": "Shares outstanding", "dividends_paid": "Dividends paid (cash flow)",
    "buybacks": "Share buybacks (cash flow)", "debt_issued": "Debt raised (cash flow)",
    "interest_income": "Interest income (banks)", "net_interest_income": "Net interest income (banks)",
    "net_loans": "Net loans (banks)", "investments": "Investments (banks)",
    "staff_cost": "Staff cost", "opex": "Operating expense (G&A line)",
    "minority_interest": "Minority interest", "short_term_investments": "Short-term investments (outside cash)",
    "equity_investments": "Equity-accounted investments (associates, JVs)",
    "long_term_investments": "Long-term treasury investments (bonds, deposits, funds)",
}
