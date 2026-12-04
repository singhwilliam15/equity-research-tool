"""Transparent valuation helpers. Inputs are always shown to the user, never hidden.

Phase 2 adds: scenario DCF (bear / base / bull / management-guided), a cost-of-equity builder,
multiples against the company's own history and peers, a reverse view (what growth the price
assumes) and the pieces for a football-field chart.
"""
from __future__ import annotations
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd


# ------------------------------------------------------------------ discount rate
def discount_rate(risk_free: float, beta: float, erp: float) -> float:
    """Cost of equity = risk-free rate + beta x equity risk premium."""
    return risk_free + beta * erp


def wacc_caption(unit: str, equity_value: float, debt_now: float, interest: float, source: str, year_prev,
                 year_last, tax_now: float, extra: str = "") -> str:
    """The sentence under the WACC inputs. The source is written in full, never cut to a fixed length."""
    def n(x):
        return "n/a" if pd.isna(x) else f"{x:,.0f}"
    years = (f"fiscal years {year_prev} and {year_last}" if year_prev is not None else f"fiscal year {year_last}")
    return (f"WACC: market value of equity = price x shares = {n(equity_value)} {unit}; debt = latest book debt "
            f"{n(debt_now)} {unit} (book value stands in for market value, which is not free). Cost of debt = interest "
            f"{n(abs(interest) if pd.notna(interest) else interest)} / average debt over the latest two years "
            f"({source}, {years}). Tax = latest effective rate {tax_now:.1%}.{extra}")


def cost_of_debt(interest: float, debt_now: float, debt_prev: float | None = None) -> float:
    """Pre-tax cost of debt = interest expense / average debt (closing debt if there is no earlier year).

    NaN if interest is missing or average debt is about zero, rather than a shaky number.
    """
    if interest is None or pd.isna(interest) or pd.isna(debt_now):
        return float("nan")
    avg = debt_now if debt_prev is None or pd.isna(debt_prev) else (debt_now + debt_prev) / 2
    if avg <= 1e-9:
        return float("nan")
    return abs(float(interest)) / float(avg)


def wacc(ke: float, kd_pre_tax: float, tax: float, equity_value: float, debt_value: float) -> dict:
    """WACC = E/(D+E) x ke + D/(D+E) x kd x (1 - tax).

    Returns {"wacc", "we", "wd", "kd_after_tax", "note"}. With no debt, or no usable cost of debt, WACC = ke,
    wd = 0 and the note says why.
    """
    kd_after = kd_pre_tax * (1 - tax) if pd.notna(kd_pre_tax) else float("nan")
    if pd.isna(kd_pre_tax) or pd.isna(debt_value) or debt_value <= 0 or pd.isna(equity_value) or equity_value + debt_value <= 0:
        why = ("no debt" if pd.notna(debt_value) and debt_value <= 0 else "cost of debt not available")
        return {"wacc": ke, "we": 1.0, "wd": 0.0, "kd_after_tax": kd_after, "note": f"WACC = cost of equity ({why})."}
    total = equity_value + debt_value
    we, wd = equity_value / total, debt_value / total
    return {"wacc": we * ke + wd * kd_after, "we": we, "wd": wd, "kd_after_tax": kd_after, "note": ""}


def beta_from_prices(stock: pd.Series, index: pd.Series, min_obs: int = 52) -> float:
    """Beta = covariance(stock, index) / variance(index), from weekly returns.

    Returns NaN with fewer than `min_obs` overlapping weeks rather than a shaky number.
    """
    def weekly(s):
        s = s.dropna().copy()
        s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
        return s.resample("W").last().pct_change()
    r = pd.concat([weekly(stock), weekly(index)], axis=1, keys=["s", "i"]).dropna()
    if len(r) < min_obs or r["i"].var() == 0:
        return float("nan")
    return float(r["s"].cov(r["i"]) / r["i"].var())


# ---------------------------------------------------------------------- multiples
def _pos(x):
    return x if pd.notna(x) and x > 0 else np.nan


def _div(a, b):
    b = _pos(b)
    return a / b if pd.notna(b) else np.nan


BRIDGE_ITEMS = [("debt", "Total debt (includes lease liabilities)", -1), ("cash", "Cash and equivalents", 1),
                ("short_term_investments", "Short-term investments outside cash", 1),
                ("long_term_investments", "Long-term treasury investments (bonds, deposits, funds)", 1),
                ("equity_investments", "Equity-accounted investments (associates, JVs)", 1),
                ("minority_interest", "Minority interest", -1)]


def _item(row, key) -> float:
    try:
        x = row[key]
    except (KeyError, IndexError):
        return float("nan")
    return float(x) if pd.notna(x) else float("nan")


MARKET_MINORITY_FLAG = "minority_is_market"


def _is_market_minority(row) -> bool:
    try:
        return bool(row[MARKET_MINORITY_FLAG])
    except (KeyError, IndexError):
        return False


def with_market_minority(last, market_value: float):
    """A copy of the latest-year row whose minority interest is the market value of the minority stakes.

    Everything that reads the row (bridge, multiples, grids, football field) then uses it consistently, and the
    bridge labels the line "market value"."""
    row = last.copy().astype(object)
    row["minority_interest"] = float(market_value)
    row[MARKET_MINORITY_FLAG] = True
    return row


def equity_bridge(ev: float, last, minority_market: float | None = None) -> dict:
    """Equity value = EV - debt + cash + short-term investments + equity investments - minority interest.

    Missing items count as 0 and are listed in result["missing"]. Yahoo's total debt already includes lease
    liabilities, so leases are not deducted a second time. If `minority_market` (market value of the minority
    stakes, same unit) is given it replaces the book minority interest, and the row's label says "market value".
    """
    rows, total, missing = [], float(ev), []
    for key, label, sign in BRIDGE_ITEMS:
        x = _item(last, key)
        if key == "minority_interest" and minority_market is not None and pd.notna(minority_market):
            x, label = float(minority_market), "Minority interest (market value)"
        elif key == "minority_interest" and _is_market_minority(last):
            label = "Minority interest (market value)"
        elif pd.isna(x):
            missing.append(key)
            x = 0.0
        rows.append({"key": key, "item": label, "amount": sign * x})
        total += sign * x
    return {"equity_value": total, "items": rows, "missing": missing}


def _multiples_row(mcap: float, row) -> dict:
    # EV from market cap is the bridge run backwards: market cap + debt - cash - investments + minority interest
    ev = mcap - equity_bridge(0.0, row)["equity_value"]
    return {
        "market_cap": mcap, "enterprise_value": ev, "eps": np.nan,
        "pe": _div(mcap, row["net_income"]),
        "price_to_book": _div(mcap, row["equity"]),
        "price_to_sales": _div(mcap, row["revenue"]),
        "ev_ebitda": _div(ev, row["ebitda"]),
        "ev_sales": _div(ev, row["revenue"]),
        "ev_ebit": _div(ev, row["ebit"]),
    }


def multiples(price: float, shares: float, df: pd.DataFrame) -> dict:
    """Current equity and enterprise multiples on the latest fiscal year."""
    last = df.iloc[-1]
    out = _multiples_row(price * shares, last)
    out["eps"] = last["net_income"] / shares if shares else np.nan
    return out


MULTIPLE_KEYS = ["pe", "price_to_book", "price_to_sales", "ev_ebitda", "ev_sales", "ev_ebit"]
MULTIPLE_LABELS = {"pe": "P/E", "price_to_book": "P/B", "price_to_sales": "P/S",
                   "ev_ebitda": "EV/EBITDA", "ev_sales": "EV/Sales", "ev_ebit": "EV/EBIT"}


def historical_multiples(df: pd.DataFrame, prices: pd.Series, split_factor: pd.Series | None = None) -> pd.DataFrame:
    """Multiples at each fiscal year end: price then x shares outstanding that year.

    `prices` is indexed by fiscal year. `split_factor` (shares x factor) aligns old share counts with
    split-adjusted prices. Years without a price or share count are dropped, not guessed.
    """
    rows = {}
    for y in df.index:
        if y not in prices.index or pd.isna(prices[y]) or pd.isna(df.loc[y, "shares_out"]):
            continue
        f = float(split_factor.get(y, 1.0)) if split_factor is not None else 1.0
        r = _multiples_row(prices[y] * df.loc[y, "shares_out"] * f, df.loc[y])
        rows[y] = {k: r[k] for k in MULTIPLE_KEYS}
    return pd.DataFrame(rows, index=MULTIPLE_KEYS).T.sort_index() if rows else pd.DataFrame(columns=MULTIPLE_KEYS)


def implied_price(kind: str, multiple: float, last, shares: float) -> float:
    """Share price implied by applying a multiple to the latest-year figures."""
    if not shares or pd.isna(multiple):
        return float("nan")
    if kind == "pe":
        return multiple * last["net_income"] / shares
    if kind == "price_to_book":
        return multiple * last["equity"] / shares
    if kind == "price_to_sales":
        return multiple * last["revenue"] / shares
    base = {"ev_ebitda": "ebitda", "ev_sales": "revenue", "ev_ebit": "ebit"}[kind]
    return equity_bridge(multiple * last[base], last)["equity_value"] / shares


def spread(series: pd.Series) -> tuple[float, float]:
    """Interquartile range with 4+ points, otherwise min to max. NaN if fewer than 2 points."""
    s = series.dropna()
    if len(s) < 2:
        return float("nan"), float("nan")
    if len(s) >= 4:
        return float(s.quantile(0.25)), float(s.quantile(0.75))
    return float(s.min()), float(s.max())


# --------------------------------------------------------------- simple DCF (kept)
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


# ------------------------------------------------------------------ scenario DCF
@dataclass(frozen=True)
class Scenario:
    """One set of drivers. Percentages are fractions (0.10 = 10%)."""
    name: str
    growth: float          # revenue growth per year in stage 1
    ebit_margin: float
    tax: float
    dep_pct: float         # depreciation as a fraction of revenue
    capex_pct: float       # capex as a fraction of revenue
    nwc_pct: float         # extra working capital per unit of extra revenue
    discount: float
    terminal_growth: float
    years: int = 10
    fade_years: int = 0    # last N years of stage 1: growth falls in a straight line to terminal growth (0 = no fade)
    ronic: float | None = None   # return on new invested capital in perpetuity; None = old terminal formula
    target_margin: float | None = None   # EBIT margin a scaling company is heading to; None = today's margin stays flat
    margin_years: int = 0                # years to move in a straight line from `ebit_margin` to the target (0 = no move)


def growth_path(sc: "Scenario") -> list[float]:
    """Revenue growth for years 1..years. Flat at `growth` until the last `fade_years`, then a straight line
    down to `terminal_growth`, reaching it exactly in the final year."""
    f = min(max(int(sc.fade_years), 0), sc.years)
    flat = sc.years - f
    out = []
    for t in range(1, sc.years + 1):
        if f == 0 or t <= flat:
            out.append(sc.growth)
        else:
            out.append(sc.growth + (sc.terminal_growth - sc.growth) * (t - flat) / f)
    return out


def margin_path(sc: "Scenario") -> list[float]:
    """EBIT margin for years 1..years. With a target and margin_years > 0 it moves in a straight line from the starting
    margin to the target by year `margin_years`, then stays flat. Otherwise it stays at the starting margin."""
    n = int(sc.margin_years)
    if sc.target_margin is None or n <= 0:
        return [sc.ebit_margin] * sc.years
    return [sc.ebit_margin + (sc.target_margin - sc.ebit_margin) * min(t, n) / n for t in range(1, sc.years + 1)]


def average_growth(sc: "Scenario") -> float:
    """Compound average yearly growth over the whole stage 1, fade included: (product of (1 + rate))^(1/years) - 1."""
    prod = 1.0
    for r in growth_path(sc):
        prod *= 1 + r
    return prod ** (1 / sc.years) - 1


# India's corporate tax rate under the new regime (section 115BAA): 22% base x 1.10 surcharge x 1.04 cess = 25.168%,
# shown as 25.17%. The Income Tax Department's pages (https://www.incometaxindia.gov.in/domestic-company and
# https://www.incometaxindia.gov.in/w/tax-rates) list the three components, but they returned 403 to a script on
# 2026-12-04, so the page text has NOT been opened by us: William to confirm (docs/DATA_WILLIAM_MUST_ENTER.md).
INDIA_TAX_RATE = 0.2517
TAX_NORMAL_RANGE = (0.15, 0.35)


def normalised_tax(effective: float, pretax: float) -> float:
    """The tax rate to project: the latest effective rate if it is between 15% and 35% and pre-tax profit is positive,
    otherwise India's 25.17%. A small profit base makes the effective rate meaningless."""
    return tax_choice(effective, pretax)[0]


def tax_choice(effective: float, pretax: float) -> tuple[float, str]:
    """(rate, reason) behind normalised_tax, so the screen can say which rate it used and why."""
    if pd.isna(effective) or pd.isna(pretax) or pretax <= 0:
        return INDIA_TAX_RATE, "pre-tax profit is not positive, so the effective rate means nothing"
    if not (TAX_NORMAL_RANGE[0] <= effective <= TAX_NORMAL_RANGE[1]):
        return INDIA_TAX_RATE, (f"the latest effective rate of {effective:.1%} is outside {TAX_NORMAL_RANGE[0]:.0%} to "
                                f"{TAX_NORMAL_RANGE[1]:.0%}, which a small profit base can cause")
    return float(effective), "the latest effective rate is within the normal range"


def project(base_revenue: float, sc: Scenario) -> pd.DataFrame:
    """Revenue and free cash flow to the firm: NOPAT + depreciation - capex - change in working capital."""
    rates = growth_path(sc)
    if sc.fade_years <= 0:
        rev = [base_revenue * (1 + sc.growth) ** t for t in range(0, sc.years + 1)]
    else:
        rev = [base_revenue]
        for r in rates:
            rev.append(rev[-1] * (1 + r))
    margins = margin_path(sc)
    rows = []
    for t in range(1, sc.years + 1):
        nopat = rev[t] * margins[t - 1] * (1 - sc.tax)
        fcff = nopat + rev[t] * sc.dep_pct - rev[t] * sc.capex_pct - sc.nwc_pct * (rev[t] - rev[t - 1])
        rows.append({"year": t, "revenue": rev[t], "nopat": nopat, "fcff": fcff,
                     "discount_factor": 1 / (1 + sc.discount) ** t})
    return pd.DataFrame(rows).set_index("year")


def terminal_value_ronic(nopat_n: float, g: float, discount: float, ronic: float) -> tuple[float, float, float]:
    """Terminal value when reinvestment is tied to growth: growth g needs reinvestment g / ronic of NOPAT.

    NOPAT_{n+1} = NOPAT_n x (1 + g); terminal FCFF = NOPAT_{n+1} x (1 - g / ronic); TV = FCFF / (discount - g).
    Returns (terminal value, terminal FCFF, reinvestment rate g / ronic). ronic <= 0 is an error.
    """
    if ronic <= 0:
        raise ValueError("Return on new capital must be above zero.")
    if discount <= g:
        raise ValueError("Discount rate must be higher than terminal growth.")
    reinvest = g / ronic
    fcff = nopat_n * (1 + g) * (1 - reinvest)
    return fcff / (discount - g), fcff, reinvest


def scenario_value(base_revenue: float, sc: Scenario, net_debt: float, shares: float, bridge=None) -> dict:
    """DCF value. With `bridge` (the latest-year row) equity = the full EV bridge; otherwise EV - net_debt."""
    if sc.discount <= sc.terminal_growth:
        raise ValueError("Discount rate must be higher than terminal growth.")
    p = project(base_revenue, sc)
    pv_explicit = float((p["fcff"] * p["discount_factor"]).sum())
    if sc.ronic is None:
        terminal = p["fcff"].iloc[-1] * (1 + sc.terminal_growth) / (sc.discount - sc.terminal_growth)
        reinvest = float("nan")
    else:
        terminal, _, reinvest = terminal_value_ronic(p["nopat"].iloc[-1], sc.terminal_growth, sc.discount, sc.ronic)
    pv_terminal = float(terminal * p["discount_factor"].iloc[-1])
    ev = pv_explicit + pv_terminal
    return {"ev": ev, "pv_explicit": pv_explicit, "pv_terminal": pv_terminal,
            "terminal_share": pv_terminal / ev if ev else float("nan"), "terminal_reinvestment": reinvest,
            "per_share": ((ev - net_debt) if bridge is None else equity_bridge(ev, bridge)["equity_value"]) / shares,
            "flows": p}


def scenario_grid(base_revenue: float, sc: Scenario, net_debt: float, shares: float,
                  rates: list[float], terminal_growths: list[float], bridge=None) -> pd.DataFrame:
    """Value per share: rows = discount rate, columns = terminal growth. Invalid pairs are NaN."""
    out = {}
    for g in terminal_growths:
        col = []
        for r in rates:
            try:
                col.append(scenario_value(base_revenue, replace(sc, discount=r, terminal_growth=g),
                                          net_debt, shares, bridge)["per_share"])
            except ValueError:
                col.append(float("nan"))
        out[f"g {g:.1%}"] = col
    return pd.DataFrame(out, index=[f"{r:.1%}" for r in rates])


def implied_growth(target_price: float, base_revenue: float, sc: Scenario, net_debt: float,
                   shares: float, lo: float = -0.20, hi: float = 0.60, bridge=None) -> float:
    """Reverse view: the stage-1 revenue growth that makes the DCF equal the price (other drivers fixed).

    Returns NaN if no growth in [lo, hi] reaches the price.
    """
    def f(g):
        return scenario_value(base_revenue, replace(sc, growth=g), net_debt, shares, bridge)["per_share"] - target_price
    try:
        flo, fhi = f(lo), f(hi)
    except ValueError:
        return float("nan")
    if flo * fhi > 0:
        return float("nan")
    for _ in range(80):
        mid = (lo + hi) / 2
        fm = f(mid)
        if flo * fm <= 0:
            hi = mid
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def implied_discount_rate(target_price, base_revenue, sc, net_debt, shares, lo=0.04, hi=0.30, bridge=None) -> float:
    """The discount rate at which the DCF equals the price, all other drivers fixed (bisection, like implied_growth).

    Must stay above terminal growth. NaN if no rate in [max(lo, g + 0.001), hi] reaches the price."""
    lo = max(lo, sc.terminal_growth + 0.001)

    def f(r):
        return scenario_value(base_revenue, replace(sc, discount=r), net_debt, shares, bridge)["per_share"] - target_price
    try:
        flo, fhi = f(lo), f(hi)
    except ValueError:
        return float("nan")
    if lo >= hi or flo * fhi > 0:
        return float("nan")
    for _ in range(80):
        mid = (lo + hi) / 2
        fm = f(mid)
        if flo * fm <= 0:
            hi = mid
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


SANITY_GAP = 0.50


def needs_sanity_box(value: float, price: float, gap: float = SANITY_GAP) -> bool:
    """True when the base-case value is more than `gap` (50%) above or below the price."""
    if pd.isna(value) or pd.isna(price) or price <= 0:
        return False
    return abs(value / price - 1) > gap


def growth_cannot_help_note(sc: Scenario) -> str:
    """Why no growth rate may reach the price: the working capital a rupee of extra revenue ties up against the
    after-tax profit it earns (using the working-capital ratio already net of gold metal loans)."""
    profit = sc.ebit_margin * (1 - sc.tax)
    note = (f"each extra rupee of revenue needs {sc.nwc_pct * 100:.0f} paise of working capital against "
            f"{profit * 100:.0f} paise of after-tax profit")
    if sc.nwc_pct > profit:
        return note + ", so faster growth lowers value"
    return note + ", so growth alone does not close the gap at this margin, capex and discount rate"


def lever_table(base_revenue, sc, net_debt, shares, bridge=None, growth_shift=0.03, margin_shift=0.02,
                discount_shift=0.01, tg_shift=0.005) -> pd.DataFrame:
    """Value per share when ONE driver moves down and up, others at base.

    Rows: revenue growth, EBIT margin, discount rate, terminal growth. Columns: low value, high value,
    swing (high - low) and the base value, sorted by swing, largest first. A move that is not valid
    (discount rate at or below terminal growth) leaves NaN in that row."""
    def val(**chg):
        try:
            return scenario_value(base_revenue, replace(sc, **chg), net_debt, shares, bridge)["per_share"]
        except ValueError:
            return float("nan")
    base = val()
    moves = {
        "Revenue growth": (val(growth=sc.growth - growth_shift), val(growth=sc.growth + growth_shift)),
        "EBIT margin": (val(ebit_margin=max(sc.ebit_margin - margin_shift, 0.0)), val(ebit_margin=sc.ebit_margin + margin_shift)),
        "Discount rate": (val(discount=sc.discount + discount_shift), val(discount=sc.discount - discount_shift)),
        "Terminal growth": (val(terminal_growth=max(sc.terminal_growth - tg_shift, 0.0)), val(terminal_growth=sc.terminal_growth + tg_shift)),
    }
    rows = []
    for name, (a, b) in moves.items():
        lo, hi = (min(a, b), max(a, b)) if pd.notna(a) and pd.notna(b) else (a, b)
        rows.append({"driver": name, "low": lo, "high": hi, "swing": hi - lo, "base": base})
    return pd.DataFrame(rows).set_index("driver").sort_values("swing", ascending=False, na_position="last")


def football_rows(scenario_values: dict, guided_grid: pd.DataFrame | None, last, shares: float,
                  hist_multiples: pd.DataFrame | None, peer_multiples: pd.DataFrame | None,
                  low_52w: float = float("nan"), high_52w: float = float("nan")) -> list[dict]:
    """Value range per method for the football field. Methods with no usable data are left out."""
    rows = []

    def add(method, lo, hi, basis):
        if pd.notna(lo) and pd.notna(hi) and hi > 0:
            rows.append({"method": method, "low": float(max(min(lo, hi), 0)), "high": float(max(lo, hi)),
                         "basis": basis})

    dcf = [v for k, v in scenario_values.items() if k in ("Bear", "Base", "Bull") and pd.notna(v)]
    if dcf:
        add("DCF: bear to bull", min(dcf), max(dcf), "Lowest and highest of the three scenario values")
    if guided_grid is not None and guided_grid.notna().any().any():
        add("DCF: management-guided", float(np.nanmin(guided_grid.values)), float(np.nanmax(guided_grid.values)),
            "Range across the discount-rate x terminal-growth grid")
    for kind, label in [("pe", "P/E"), ("ev_ebitda", "EV/EBITDA"), ("price_to_book", "P/B")]:
        if hist_multiples is not None and kind in hist_multiples.columns:
            lo, hi = spread(hist_multiples[kind])
            add(f"{label}: own history", implied_price(kind, lo, last, shares),
                implied_price(kind, hi, last, shares), "25th to 75th percentile of own year-end multiples "
                                                       "(min to max if under 4 years)")
    for kind, label in [("pe", "P/E"), ("ev_ebitda", "EV/EBITDA")]:
        if peer_multiples is not None and kind in peer_multiples.columns:
            lo, hi = spread(peer_multiples[kind])
            add(f"{label}: peers", implied_price(kind, lo, last, shares),
                implied_price(kind, hi, last, shares), "Range of peers' current multiples applied to this company")
    add("52-week trading range", low_52w, high_52w, "Lowest and highest close in the last year")
    return rows


def starting_scenarios(df: pd.DataFrame, m: pd.DataFrame, discount: float, terminal_growth: float) -> dict:
    """Bear / base / bull starting points derived from the company's own history by fixed rules.

    These are prompts for the analyst to overwrite, not forecasts. Rules:
      base  = historical revenue CAGR clamped to 0-20% when there are 7 or more years of revenue; with fewer years
              the CAGR is averaged with the terminal growth rate first (a short history is pulled toward long-run
              growth), then clamped the same way. Latest EBIT margin, 3-yr average capex and depreciation.
      spread = max(0.5 x |base growth|, 3 points)
      bear  = base growth - spread (floor -5%), margin 2 points lower
      bull  = base growth + spread (cap 30%), margin 2 points higher
    Bear and bull change the business only. Discount rate and terminal growth stay at the base values in every case;
    the discount rate has its own sensitivity grid and the lever table shows what each driver does alone.
    Items the history cannot supply (working capital) start at 0 and are shown as such.
    """
    from .metrics import cagr
    g = cagr(df["revenue"])
    n_years = int(df["revenue"].notna().sum())
    if pd.isna(g):
        g = 0.08
    else:
        if n_years < 7:
            g = (g + terminal_growth) / 2
        g = min(max(g, 0.0), 0.20)
    spread = max(0.5 * abs(g), 0.03)
    rev = df["revenue"]
    margin = m["ebit_margin"].dropna().iloc[-1] if m["ebit_margin"].notna().any() else 0.10
    eff = (df["tax"] / df["pretax_income"]).iloc[-1] if len(df) else float("nan")
    tax = normalised_tax(eff, df["pretax_income"].iloc[-1] if len(df) else float("nan"))
    capex = (df["capex"].abs() / rev).tail(3).mean()
    dep = (df["depreciation"] / rev).tail(3).mean()
    nwc = (m["nwc"] / rev).dropna()
    capex = 0.05 if pd.isna(capex) else float(capex)
    dep = capex * 0.8 if pd.isna(dep) else float(dep)
    nwc_pct = float(nwc.iloc[-1]) if len(nwc) else 0.0
    base = Scenario("Base", round(g, 4), float(margin), float(tax), dep, capex, nwc_pct, discount, terminal_growth)
    bear = replace(base, name="Bear", growth=round(max(g - spread, -0.05), 4), ebit_margin=max(margin - 0.02, 0.0))
    bull = replace(base, name="Bull", growth=round(min(g + spread, 0.30), 4), ebit_margin=margin + 0.02)
    guided = replace(base, name="Management-guided")
    return {"Bear": bear, "Base": base, "Bull": bull, "Management-guided": guided}


# ------------------------------------------------------------------ blended fair-value range and verdict
DEFAULT_BLEND_WEIGHTS = {"dcf": 0.50, "own_history": 0.25, "peers": 0.25}
METHOD_LABELS = {"dcf": "DCF (bear, base, bull)", "own_history": "Own-history multiples", "peers": "Peer multiples"}


def blended_fair_value(methods: dict, weights: dict) -> dict:
    """Weighted low / mid / high per share across the methods that exist.

    methods = {"dcf": {"low", "mid", "high"}, ...}; a method may be missing or None. Weights are renormalised
    over the methods present (and weighted above zero). Returns {"low","mid","high","weights_used","methods_used"};
    low/mid/high are None when no method is usable."""
    present = {k: m for k, m in methods.items()
               if m and all(m.get(x) is not None and pd.notna(m.get(x)) for x in ("low", "mid", "high"))
               and float(weights.get(k, 0) or 0) > 0}
    total = sum(float(weights[k]) for k in present)
    if not present or total <= 0:
        return {"low": None, "mid": None, "high": None, "weights_used": {}, "methods_used": []}
    used = {k: float(weights[k]) / total for k in present}
    out = {x: sum(used[k] * float(present[k][x]) for k in present) for x in ("low", "mid", "high")}
    out.update({"weights_used": used, "methods_used": list(present)})
    return out


def methods_from_football(values: dict, rows: list[dict]) -> dict:
    """The three methods the blend uses, built from the scenario values and the football-field rows.

    dcf: low = Bear, mid = Base, high = Bull. own_history / peers: the P/E and EV/EBITDA rows are averaged
    (low with low, high with high); mid = midpoint of the averaged range. A method with no rows is left out."""
    out: dict = {}
    if all(values.get(k) is not None and pd.notna(values.get(k)) for k in ("Bear", "Base", "Bull")):
        out["dcf"] = {"low": float(values["Bear"]), "mid": float(values["Base"]), "high": float(values["Bull"])}
    for key, suffix in (("own_history", ": own history"), ("peers", ": peers")):
        sel = [r for r in rows if r["method"] in ("P/E" + suffix, "EV/EBITDA" + suffix)]
        if sel:
            lo, hi = float(np.mean([r["low"] for r in sel])), float(np.mean([r["high"] for r in sel]))
            out[key] = {"low": lo, "mid": (lo + hi) / 2, "high": hi}
    return out


def valuation_verdict(price: float, low: float, mid: float, high: float) -> dict:
    """Where the price sits against the blended range: Undervalued below it, Overvalued above it, else Fairly valued."""
    label = "Undervalued" if price < low else "Overvalued" if price > high else "Fairly valued"
    position = (price - low) / (high - low) if high > low else float("nan")
    return {"label": label, "upside_to_mid": mid / price - 1, "position": position}


def rating_for(upside: float, buy_at: float = 0.15, sell_at: float = 0.15) -> str:
    """Research-note style rating from the upside to the central value: Buy at +buy_at or more, Sell at -sell_at or less."""
    return "Buy" if upside >= buy_at else "Sell" if upside <= -sell_at else "Hold"


def your_number_verdict(price: float, fair_value: float, band: float = 0.10) -> dict:
    """The user's own fair value against the price: upside, and a verdict outside a +/- band."""
    up = fair_value / price - 1
    label = ("Undervalued on your number" if up > band else "Overvalued on your number" if up < -band
             else "About fairly valued on your number")
    return {"upside": up, "label": label}
