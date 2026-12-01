"""Rule-based interpretation of ratio trends. No LLM, no verdicts.

Every output is a hypothesis: what the move may mean, what to check, and whether it is
usually good, bad, or depends. The wording is deliberately "possible meaning" / "check".
"""
from __future__ import annotations
import pandas as pd

# metric -> (label, is_pct, tolerance for "flat", rules by direction)
# rule = (tone, possible meaning, what to check); tone is good / bad / depends
RULES = {
    "revenue_growth": ("Revenue growth", True, 0.03, {
        "up": ("good", "Demand, price or new capacity may be adding to sales.", "Split the rise into volume, price and mix; check whether peers grew as fast."),
        "down": ("bad", "Demand may be weakening, or the base is high.", "Check volume vs price, order book, and whether the whole sector slowed."),
    }),
    "ebitda_margin": ("EBITDA margin", True, 0.01, {
        "up": ("good", "Pricing power, operating leverage or cheaper inputs may be helping.", "Check if input costs fell temporarily or a one-off gain is included."),
        "down": ("bad", "Input costs, discounting or a worse mix may be squeezing profit.", "Check raw material costs, employee and other expenses against revenue."),
    }),
    "net_margin": ("Net margin", True, 0.01, {
        "up": ("good", "More of each rupee of sales may be reaching shareholders.", "Check for exceptional items, lower tax or one-off other income."),
        "down": ("bad", "Costs, interest or tax may be taking a bigger share.", "Compare with the EBITDA margin trend to see where the leak is."),
    }),
    "roe": ("ROE", True, 0.02, {
        "up": ("depends", "Higher profit per unit of equity: either better operations or more leverage.", "Read the DuPont split: margin, asset turnover, equity multiplier."),
        "down": ("depends", "Lower profit per unit of equity, or equity growing faster than profit.", "Check for retained cash lying idle, a share issue, or margin pressure."),
    }),
    "roce": ("ROCE", True, 0.02, {
        "up": ("good", "Capital may be earning more, from better margins or faster turns.", "Check whether capital employed shrank (asset sales, write-offs) rather than profit rising."),
        "down": ("bad", "New capital may not have started earning yet, or margins fell.", "Check capital work in progress and recent expansion; compare to cost of capital."),
    }),
    "roic": ("ROIC", True, 0.02, {
        "up": ("good", "Operating returns on invested capital may be improving.", "Check the tax rate used and whether cash balances changed invested capital."),
        "down": ("bad", "Returns on the money put into the business may be slipping.", "Check recent acquisitions, expansion and margin trend."),
    }),
    "debt_to_equity": ("Debt to equity", False, 0.1, {
        "up": ("depends", "More borrowing, or equity shrinking after losses or buybacks.", "Check what the debt funded (capex, acquisition, working capital) and the cost of debt."),
        "down": ("depends", "Repayment out of cash flow would be healthy; equity raised after stress would not.", "Check the cash flow statement: repayment vs share issue."),
    }),
    "net_debt_to_ebitda": ("Net debt / EBITDA", False, 0.25, {
        "up": ("bad", "Debt may be growing faster than earnings.", "Check the debt maturity profile and covenants."),
        "down": ("good", "Earnings may be covering debt more comfortably.", "Check whether it came from debt repayment or only from a one-off profit jump."),
    }),
    "interest_cover": ("Interest cover", False, 0.5, {
        "up": ("good", "Earnings may cover interest more comfortably.", "Check whether interest fell because debt fell or only because rates reset."),
        "down": ("bad", "Interest may be eating a bigger share of operating profit.", "Check floating-rate exposure and refinancing dates."),
    }),
    "cfo_to_net_income": ("CFO / net income", False, 0.1, {
        "up": ("good", "Profit may be turning into cash more fully.", "Check whether a working-capital release is one-time."),
        "down": ("bad", "Profit may be getting stuck in receivables or inventory.", "Check debtor and inventory days; read the cash flow notes."),
    }),
    "fcf_margin": ("FCF margin", True, 0.01, {
        "up": ("good", "More cash may be left after reinvestment.", "Check whether capex was cut temporarily."),
        "down": ("depends", "Heavy capex for growth, or weaker operating cash.", "Check capex vs depreciation and the growth it is meant to fund."),
    }),
    "debtor_days": ("Debtor days", False, 3, {
        "up": ("bad", "Customers may be paying slower, or sales may be pushed with easy credit.", "Check ageing of receivables, bad-debt provisions and revenue timing near year end."),
        "down": ("good", "Collections may be faster.", "Check whether receivables were sold or factored."),
    }),
    "inventory_days": ("Inventory days", False, 3, {
        "up": ("bad", "Stock may be building up unsold, or ahead of expected demand.", "Check for obsolete stock and whether margins are being held with discounts."),
        "down": ("good", "Stock may be turning faster.", "Check that supply shortages are not forcing the drop."),
    }),
    "payable_days": ("Payable days", False, 3, {
        "up": ("depends", "Stronger bargaining power, or the firm is stretching suppliers to fund itself.", "Check supplier concentration and whether cash is tight elsewhere."),
        "down": ("depends", "Suppliers may be paid faster, by choice or by demand.", "Check if suppliers tightened terms because of credit concerns."),
    }),
    "cash_conversion_cycle": ("Cash conversion cycle", False, 3, {
        "up": ("bad", "More cash may be tied up in working capital.", "See which of debtor, inventory and payable days drove it."),
        "down": ("good", "Less cash may be tied up in operations.", "Check it is not only from stretching payables."),
    }),
    "capex_to_depreciation": ("Capex / depreciation", False, 0.2, {
        "up": ("depends", "Spending more than assets wear out suggests expansion.", "Check stated capex plans and the returns promised on them."),
        "down": ("depends", "Spending less than depreciation may mean harvesting, or a pause after expansion.", "Check whether the asset base is ageing."),
    }),
    "asset_turnover": ("Asset turnover", False, 0.05, {
        "up": ("good", "Assets may be working harder for each rupee of sales.", "Check whether assets were written down or sold."),
        "down": ("bad", "New assets may not have started producing sales yet.", "Check capital work in progress and capacity utilisation."),
    }),
}


def trend(series: pd.Series, lookback: int = 3, tol: float = 0.0) -> dict | None:
    """Compare the latest value with the value `lookback` years earlier (or the earliest available)."""
    s = series.dropna()
    if len(s) < 2:
        return None
    start = s.iloc[max(len(s) - 1 - lookback, 0)]
    end = s.iloc[-1]
    change = end - start
    direction = "flat" if abs(change) <= tol else ("up" if change > 0 else "down")
    return {"start": float(start), "end": float(end), "change": float(change), "direction": direction,
            "years": int(s.index[-1] - s.index[max(len(s) - 1 - lookback, 0)])}


def interpret(m: pd.DataFrame, lookback: int = 3) -> list[dict]:
    """One entry per ratio that has a usable trend. Flat trends are listed as 'no clear change'."""
    out = []
    for key, (label, is_pct, tol, rules) in RULES.items():
        if key not in m.columns:
            continue
        t = trend(m[key], lookback, tol)
        if t is None:
            continue
        fmt = (lambda v: f"{v:.1%}") if is_pct else (lambda v: f"{v:,.2f}")
        move = f"{fmt(t['start'])} to {fmt(t['end'])} over {t['years']} yr"
        if t["direction"] == "flat":
            out.append({"metric": key, "label": label, "direction": "flat", "tone": "depends",
                        "move": move, "meaning": "No clear change over the period.",
                        "check": "Compare with peers: flat can still be good or bad relative to the sector."})
        else:
            tone, meaning, check = rules[t["direction"]]
            out.append({"metric": key, "label": label, "direction": t["direction"], "tone": tone,
                        "move": move, "meaning": meaning, "check": check})
    return out
