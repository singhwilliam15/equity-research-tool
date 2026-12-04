"""Bank-specific view: what can be derived from the statements, what the bank reports, and how to value it.

Derived metrics are labelled proxies because Yahoo's statements do not carry deposits, provisions or
interest-earning assets. Asset quality, CASA, capital and credit cost come only from the bank's own
disclosures, saved by hand in data/snapshots/banks/<ticker>.csv with a source and date. Nothing is estimated.
"""
from __future__ import annotations
from pathlib import Path

import numpy as np
import pandas as pd

from . import interpret as _interpret

BANK_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "banks"
REPORTED_COLUMNS = ["period_end", "gnpa_pct", "nnpa_pct", "pcr_pct", "casa_pct", "cd_ratio_pct", "car_pct",
                    "cet1_pct", "nim_pct", "credit_cost_pct", "cost_to_income_pct", "roa_pct", "roe_pct",
                    "basis", "calc", "source", "source_url", "page", "quote", "as_of", "note"]
REPORTED_LABELS = {"gnpa_pct": "Gross NPA", "nnpa_pct": "Net NPA", "pcr_pct": "Provision coverage",
                   "casa_pct": "CASA ratio", "cd_ratio_pct": "Credit-to-deposit (gross advances / deposits)",
                   "car_pct": "Capital adequacy", "cet1_pct": "CET1",
                   "nim_pct": "NIM (as reported)", "credit_cost_pct": "Credit cost",
                   "cost_to_income_pct": "Cost to income", "roa_pct": "ROA (as reported)",
                   "roe_pct": "ROE (as reported)"}
BASES = ("stated in bank filing", "calculated from bank filing", "press coverage (secondary)")
RATIO_COLUMNS = [c for c in REPORTED_LABELS]
RBI_MIN_CAR = 11.5            # 9% minimum + 2.5% capital conservation buffer, before any D-SIB surcharge
BREAK_GROWTH = 0.30           # asset growth above this in a year suggests a merger or other structural break


def is_bank_like(sector: str | None, industry: str | None = None) -> bool:
    t = f"{sector or ''} {industry or ''}".lower()
    return any(k in t for k in ("bank", "financial", "insurance", "lending", "credit services"))


# banks, NBFCs and insurers are different businesses, so each gets its own view
CATEGORY_OVERRIDE = {"HDFCBANK.NS": "bank"}
NBFC_INDUSTRIES = ("credit services", "mortgage finance", "financial conglomerates", "consumer lending")
CAPITAL_MARKET_INDUSTRIES = ("asset management", "capital markets", "financial data", "exchanges")
RBI_MIN_CRAR_NBFC = 15.0       # minimum capital to risk-weighted assets for NBFCs-ICC (percent)


def classify(ticker: str, sector: str | None, industry: str | None) -> str | None:
    """'bank', 'nbfc', 'insurer', 'capital_markets', 'other_financial', or None for non-financial companies."""
    if ticker.upper() in CATEGORY_OVERRIDE:
        return CATEGORY_OVERRIDE[ticker.upper()]
    sec, ind = (sector or "").lower(), (industry or "").lower()
    if "bank" in ind:
        return "bank"
    if "insurance" in ind:
        return "insurer"
    if any(k in ind for k in NBFC_INDUSTRIES):
        return "nbfc"
    if any(k in ind for k in CAPITAL_MARKET_INDUSTRIES):
        return "capital_markets"
    if "financial" in sec or "financial" in ind:
        return "other_financial"
    return None


# --------------------------------------------------------------------- derived
def _avg(s: pd.Series) -> pd.Series:
    """Average of opening and closing balance; the first year falls back to the closing balance."""
    return ((s + s.shift(1)) / 2).fillna(s)


def derive(df: pd.DataFrame) -> pd.DataFrame:
    """Bank metrics derivable from the common-schema frame. Missing inputs give NaN, never a guess."""
    d = pd.DataFrame(index=df.index)
    nii = df["net_interest_income"]
    d["nii"] = nii
    d["nii_growth"] = nii.pct_change()
    d["non_interest_income"] = df["revenue"] - nii                 # total revenue less NII
    d["fee_share"] = d["non_interest_income"] / df["revenue"]
    earning = df["net_loans"] + df["investments"]
    d["earning_assets_proxy"] = earning
    d["nim_proxy"] = nii / _avg(earning)                           # reported NIM uses interest-earning assets
    d["yield_proxy"] = df["interest_income"] / _avg(earning)
    d["cost_of_funds_proxy"] = df["interest"].abs() / _avg(df["total_liabilities"])
    d["cost_to_income_proxy"] = df["opex"] / df["revenue"]
    d["staff_share_of_opex"] = df["staff_cost"] / df["opex"]
    d["roa"] = df["net_income"] / _avg(df["total_assets"])
    d["roe"] = df["net_income"] / _avg(df["equity"])
    d["equity_multiplier"] = df["total_assets"] / df["equity"]
    d["equity_to_assets"] = df["equity"] / df["total_assets"]
    d["loan_growth"] = df["net_loans"].pct_change()
    d["asset_growth"] = df["total_assets"].pct_change()
    d["loans_to_assets"] = df["net_loans"] / df["total_assets"]
    d["investments_to_assets"] = df["investments"] / df["total_assets"]
    d["borrowings_to_liabilities"] = df["debt"] / df["total_liabilities"]
    d["structural_break"] = d["asset_growth"] > BREAK_GROWTH
    return d


def break_years(d: pd.DataFrame) -> list[int]:
    return [int(y) for y in d.index[d["structural_break"].fillna(False)]]


# -------------------------------------------------------------------- reported
def load_reported(ticker: str, directory: Path | None = None, inputs_dir: Path | None = None) -> pd.DataFrame | None:
    """Saved disclosures (stated or from press) plus ratios calculated from the bank's own amounts."""
    from . import bankdocs
    p = Path(directory or BANK_DIR) / f"{ticker.upper()}.csv"
    frames = []
    if p.exists():
        r = pd.read_csv(p)
        for c in REPORTED_COLUMNS:
            if c not in r.columns:
                r[c] = np.nan
        if len(r):
            frames.append(r[REPORTED_COLUMNS])
    calc = bankdocs.calculated_rows(bankdocs.load_inputs(ticker, inputs_dir), REPORTED_COLUMNS)
    if len(calc):
        frames.append(calc)
    if not frames:
        return None
    out = pd.concat(frames, ignore_index=True)
    out["period_end"] = pd.to_datetime(out["period_end"])
    return out.sort_values("period_end", kind="stable").reset_index(drop=True)


def _in_quote(quote: str, value: float) -> bool:
    q = str(quote).replace(",", "")
    return any(t in q for t in {f"{value:g}", f"{value:.1f}", f"{value:.2f}"})


def validate_reported(r: pd.DataFrame) -> list[str]:
    """Problems that would make saved disclosures untrustworthy; empty list means fine."""
    p = []
    for c in REPORTED_COLUMNS:
        if c not in r.columns:
            p.append(f"missing column {c}")
    if p:
        return p
    for i, row in r.iterrows():
        if pd.isna(row["source"]) or not str(row["source_url"]).startswith("http"):
            p.append(f"row {i}: needs a source and a link")
        if pd.isna(row["as_of"]):
            p.append(f"row {i}: needs an as_of date")
        if row["basis"] not in BASES:
            p.append(f"row {i}: basis must be one of {BASES}")
        for c in REPORTED_LABELS:
            v = row[c]
            if pd.isna(v):
                continue
            if not (0 <= float(v) <= (200 if c == "cd_ratio_pct" else 100)):
                p.append(f"row {i}: {c}={v} is not a plausible percentage")
            if row["basis"] == "stated in bank filing":
                if pd.isna(row["page"]) or pd.isna(row["quote"]):
                    p.append(f"row {i}: a stated figure needs its page and quote")
                elif not _in_quote(row["quote"], float(v)):
                    p.append(f"row {i}: {c}={v} does not appear in its quote")
            if row["basis"] == "calculated from bank filing" and (pd.isna(row["calc"]) or not str(row["calc"]).strip()):
                p.append(f"row {i}: a calculated figure needs its calculation")
        if pd.notna(row["nnpa_pct"]) and pd.notna(row["gnpa_pct"]) and row["nnpa_pct"] > row["gnpa_pct"]:
            p.append(f"row {i}: net NPA is above gross NPA (labels may be swapped)")
    return p


def implied_coverage(gnpa: float, nnpa: float) -> float:
    """Rough provision coverage implied by the two ratios: (GNPA - NNPA) / GNPA. An approximation, because
    the ratios have different denominators (gross vs net advances) and technical write-offs are not captured."""
    if pd.isna(gnpa) or pd.isna(nnpa) or gnpa <= 0:
        return float("nan")
    return float((gnpa - nnpa) / gnpa)


# ---------------------------------------------------------------- interpretation
RULES = {
    "nim_proxy": ("NIM proxy (NII / average loans + investments)", True, 0.002,
                  {"up": ("good", "Lending yields may be rising faster than funding costs, or the mix may be shifting to higher-yield loans.", "Check deposit repricing, the share of floating-rate loans and any one-off interest income."),
                   "down": ("bad", "Funding costs may be rising faster than yields, or low-yield assets (such as merged books or investments) may be diluting the margin.", "Check deposit costs, CASA trend, loan mix and the effect of any merger.")}),
    "cost_to_income_proxy": ("Cost to income (proxy)", True, 0.02,
                  {"up": ("bad", "Costs may be growing faster than income, for instance from branch expansion, technology spend or integration.", "Check staff and technology costs against loan and deposit growth."),
                   "down": ("good", "Operating leverage may be improving, with income growing faster than costs.", "Check it is not a one-off gain in other income or deferred spending.")}),
    "fee_share": ("Share of non-interest income in revenue", True, 0.02,
                  {"up": ("depends", "Fee and treasury income may be growing faster than interest income.", "Check whether the rise comes from steady fees or volatile treasury and one-off gains."),
                   "down": ("depends", "Interest income may be dominating, or fee growth is slowing.", "Check the fee and treasury lines separately.")}),
    "roa": ("ROA", True, 0.002,
                  {"up": ("good", "More profit may be earned per unit of assets.", "Check for lower provisions or one-off gains rather than better core earnings."),
                   "down": ("bad", "Profit per unit of assets may be falling, from margin pressure, costs or credit costs.", "Check which of margin, costs or provisions moved.")}),
    "roe": ("ROE", True, 0.01,
                  {"up": ("depends", "Higher profit per unit of equity, from better earnings or more leverage.", "Check the equity multiplier and capital adequacy."),
                   "down": ("depends", "Equity may be growing faster than profit (for example after a merger or capital raise) or earnings may be weaker.", "Check equity growth against profit growth.")}),
    "equity_multiplier": ("Equity multiplier (assets / equity)", False, 0.5,
                  {"up": ("depends", "The balance sheet is more leveraged relative to equity.", "Check capital adequacy and the quality of the added assets."),
                   "down": ("depends", "More equity cushion per unit of assets, or slower asset growth.", "Check whether returns on equity fell as a result.")}),
    "loan_growth": ("Loan growth", True, 0.03,
                  {"up": ("depends", "Loans are growing faster, which lifts income but also risk.", "Check whether growth is in secured, well-rated segments and whether deposits are keeping pace."),
                   "down": ("depends", "Loan growth is slowing, from weaker demand or deliberate caution.", "Check deposit growth, liquidity and guidance.")}),
}


def interpret_bank(d: pd.DataFrame, reported: pd.DataFrame | None, lookback: int = 3, rules_table: dict | None = None,
                   min_car: float = RBI_MIN_CAR) -> list[dict]:
    """Rule-based, hedged readings of derived trends and (where saved) the lender's reported disclosures.

    `rules_table` and `min_car` let the same function serve NBFCs (their own rules and 15% minimum capital)."""
    out = []
    breaks = break_years(d)
    if breaks:       # ratios across a merger compare different businesses, so trends start after the break year
        d = d[d.index > max(breaks)]
    for key, (label, is_pct, tol, rules) in (rules_table or RULES).items():
        if key not in d.columns:
            continue
        s = d[key].copy()
        t = _interpret.trend(s, lookback, tol)
        if t is None:
            continue
        fmt = (lambda x: f"{x:.2%}") if is_pct else (lambda x: f"{x:,.2f}")
        move = f"{fmt(t['start'])} to {fmt(t['end'])} over {t['years']} yr"
        if t["direction"] == "flat":
            out.append({"metric": key, "label": label, "direction": "flat", "tone": "depends", "move": move,
                        "meaning": "No clear change over the period.", "check": "Compare with peer banks."})
        else:
            tone, meaning, check = rules[t["direction"]]
            out.append({"metric": key, "label": label, "direction": t["direction"], "tone": tone, "move": move,
                        "meaning": meaning, "check": check})
    if reported is not None and len(reported):
        # figures for one period may sit on different rows (different documents): merge them by period
        reported = reported.groupby("period_end", as_index=False).first()
        g = reported.dropna(subset=["gnpa_pct"])
        if len(g) >= 2:
            first, last = g.iloc[0], g.iloc[-1]
            direction = "down" if last["gnpa_pct"] < first["gnpa_pct"] - 0.02 else "up" if last["gnpa_pct"] > first["gnpa_pct"] + 0.02 else "flat"
            move = f"{first['gnpa_pct']:.2f}% ({first['period_end']:%b %Y}) to {last['gnpa_pct']:.2f}% ({last['period_end']:%b %Y})"
            text = {"down": ("good", "Recognised bad loans are falling as a share of loans. It may reflect better underwriting and recoveries, but also write-offs or asset sales.", "Check slippages, write-offs, restructured loans and the provision coverage ratio."),
                    "up": ("bad", "Recognised bad loans are rising as a share of loans.", "Check which segments slipped, provision coverage and management commentary."),
                    "flat": ("depends", "Asset quality ratios are broadly unchanged.", "Check slippages and write-offs, which can hide movement.")}[direction]
            out.append({"metric": "gnpa", "label": "Gross NPA ratio (reported)", "direction": direction, "tone": text[0],
                        "move": move, "meaning": text[1], "check": text[2]})
        both = reported.dropna(subset=["gnpa_pct", "nnpa_pct"])          # latest period that has both ratios
        cov = implied_coverage(both.iloc[-1]["gnpa_pct"], both.iloc[-1]["nnpa_pct"]) if len(both) else float("nan")
        lastrow = both.iloc[-1] if len(both) else None
        if pd.notna(cov):
            out.append({"metric": "coverage", "label": "Implied provision coverage", "direction": "flat", "tone": "depends",
                        "move": f"{cov:.0%} at {lastrow['period_end']:%b %Y}",
                        "meaning": "Share of gross NPAs already provided for, approximated from the GNPA and NNPA ratios.",
                        "check": "Compare with the bank's reported provision coverage ratio, which also counts technical write-offs."})
        car = reported.dropna(subset=["car_pct"])
        if len(car):
            c = car.iloc[-1]
            above = c["car_pct"] - min_car
            out.append({"metric": "car", "label": "Capital adequacy (reported)", "direction": "flat",
                        "tone": "good" if above >= 3 else "depends",
                        "move": f"{c['car_pct']:.2f}% at {c['period_end']:%b %Y}",
                        "meaning": f"{above:+.1f} points against the {min_car}% regulatory minimum used here. A bigger cushion allows faster growth or absorbs losses.",
                        "check": "Check CET1 specifically, and any additional buffer for domestically systemic banks."})
    return out


# ------------------------------------------------------------------- valuation
def justified_pb(roe: float, coe: float, g: float) -> float:
    """Justified price to book = (ROE - g) / (cost of equity - g). NaN unless coe > g."""
    if coe <= g:
        return float("nan")
    return (roe - g) / (coe - g)


def implied_roe(pb: float, coe: float, g: float) -> float:
    """The ROE a given P/B needs to be justified: ROE = P/B x (coe - g) + g."""
    return pb * (coe - g) + g


def bank_value_per_share(roe: float, coe: float, g: float, equity: float, shares: float) -> float:
    pb = justified_pb(roe, coe, g)
    return pb * equity / shares if pd.notna(pb) and shares else float("nan")


def latest_reported(reported: pd.DataFrame | None, column: str) -> float:
    """Latest saved value of a reported percentage column, as a fraction (NaN if none saved)."""
    if reported is None or column not in reported.columns:
        return float("nan")
    v = reported.dropna(subset=[column])
    return float(v.iloc[-1][column]) / 100 if len(v) else float("nan")


def starting_roe_cases(derived: pd.DataFrame, reported: pd.DataFrame | None = None) -> dict:
    """Bear / base / bull ROE: base = the bank's latest REPORTED ROE if saved, else its latest derived ROE;
    bear/bull = -/+ 2 points. A starting rule for the analyst to overwrite, not a forecast."""
    base = latest_reported(reported, "roe_pct")
    if pd.isna(base):
        r = derived["roe"].dropna()
        base = float(r.iloc[-1]) if len(r) else 0.12
    return {"Bear": max(base - 0.02, 0.0), "Base": base, "Bull": base + 0.02}


def reported_return(reported: pd.DataFrame | None, column: str) -> dict | None:
    """Latest reported ROE or ROA (column 'roe_pct' / 'roa_pct') with where it came from, or None if none is saved.
    Returns {'value' (fraction), 'period_end', 'source', 'page'}."""
    if reported is None or column not in reported.columns:
        return None
    v = reported.dropna(subset=[column])
    if not len(v):
        return None
    row = v.iloc[-1]
    page = row.get("page")
    return {"value": float(row[column]) / 100, "period_end": pd.Timestamp(row["period_end"]).date().isoformat(),
            "source": str(row.get("source", "") or ""), "page": None if pd.isna(page) else page}


def cagr_after_breaks(series: pd.Series, d: pd.DataFrame) -> tuple[float, list[int]]:
    """Compound growth that starts after the last structural-break year (asset growth above BREAK_GROWTH).
    The break year's own jump is excluded: the window starts at the break year's value. Returns (cagr, break years)."""
    from .metrics import cagr
    brk = break_years(d)
    s = series.dropna()
    if brk:
        s = s[s.index >= max(brk)]
    return cagr(s), brk
