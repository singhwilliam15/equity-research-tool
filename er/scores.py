"""Piotroski F-score, Altman Z, Beneish M and Sloan accruals.

Each function takes the common-schema frame and a year (default: latest) and returns a dict.
Where an input is missing the test/score is reported as unavailable, never guessed.
These are screens that raise questions, not verdicts.
"""
from __future__ import annotations
import pandas as pd

FINANCIAL_SECTORS = ("financial", "bank", "insurance")


def is_financial(sector: str | None, industry: str | None = None) -> bool:
    text = f"{sector or ''} {industry or ''}".lower()
    return any(k in text for k in FINANCIAL_SECTORS)


def _pair(df: pd.DataFrame, year: int | None):
    year = int(df.index[-1]) if year is None else int(year)
    if year not in df.index:
        raise KeyError(year)
    prev_years = [y for y in df.index if y < year]
    cur = df.loc[year]
    prev = df.loc[max(prev_years)] if prev_years else None
    return year, cur, prev


def _ok(*vals) -> bool:
    return all(v is not None and pd.notna(v) for v in vals)


def _ratio(a, b):
    return a / b if _ok(a, b) and b != 0 else None


def _cmp(x, y, op):
    return None if x is None or y is None else bool(op(x, y))


# ---------------------------------------------------------------- Piotroski
def piotroski(df: pd.DataFrame, year: int | None = None) -> dict:
    year, c, p = _pair(df, year)
    roa = _ratio(c["net_income"], c["total_assets"])
    tests: list[tuple[str, bool | None]] = [
        ("Profitability: ROA > 0", None if roa is None else roa > 0),
        ("Profitability: operating cash flow > 0", bool(c["cfo"] > 0) if _ok(c["cfo"]) else None),
    ]
    names = ["Profitability: ROA improved", "Profitability: cash flow > net income (accrual check)",
             "Leverage: debt / assets fell", "Liquidity: current ratio improved",
             "Dilution: no new shares issued", "Efficiency: gross margin improved",
             "Efficiency: asset turnover improved"]
    if p is None:
        tests += [(n, None) for n in names]
    else:
        lt = lambda r: r["long_term_debt"] if pd.notna(r["long_term_debt"]) else r["debt"]
        tests += [
            (names[0], _cmp(roa, _ratio(p["net_income"], p["total_assets"]), lambda a, b: a > b)),
            (names[1], bool(c["cfo"] > c["net_income"]) if _ok(c["cfo"], c["net_income"]) else None),
            (names[2], _cmp(_ratio(lt(c), c["total_assets"]), _ratio(lt(p), p["total_assets"]), lambda a, b: a < b)),
            (names[3], _cmp(_ratio(c["current_assets"], c["current_liabilities"]),
                            _ratio(p["current_assets"], p["current_liabilities"]), lambda a, b: a > b)),
            (names[4], bool(c["shares_out"] <= p["shares_out"] * 1.0005) if _ok(c["shares_out"], p["shares_out"]) else None),
            (names[5], _cmp(_ratio(c["gross_profit"], c["revenue"]), _ratio(p["gross_profit"], p["revenue"]), lambda a, b: a > b)),
            (names[6], _cmp(_ratio(c["revenue"], c["total_assets"]), _ratio(p["revenue"], p["total_assets"]), lambda a, b: a > b)),
        ]
    available = [t for t in tests if t[1] is not None]
    score = sum(1 for _, v in available if v)
    if len(available) < 9:
        band = f"Incomplete: only {len(available)} of 9 tests could be computed"
    else:
        band = "Strong (8-9)" if score >= 8 else "Weak (0-2)" if score <= 2 else "Middle (3-7)"
    return {"year": year, "score": score, "available": len(available), "band": band, "tests": tests}


# ------------------------------------------------------------------ Altman
def altman_z(df: pd.DataFrame, year: int | None = None, market_cap: float | None = None,
             sector: str | None = None) -> dict:
    """Original 1968 Altman Z for listed manufacturers.

    X4 uses market cap if given, otherwise book equity (stated in `x4_basis`).
    """
    year, c, _ = _pair(df, year)
    out = {"year": year, "z": float("nan"), "zone": "Not available", "components": {},
           "x4_basis": "market cap" if market_cap else "book equity", "warning": "", "market_note": ""}
    if is_financial(sector):
        out["warning"] = ("Altman Z was built for manufacturers. It is not meaningful for banks, NBFCs "
                          "or insurers, because their balance sheets are mostly financial liabilities. "
                          "Use the bank-specific view instead.")
    ta = c["total_assets"]
    equity_value = market_cap if market_cap else c["equity"]
    if (not _ok(ta, c["current_assets"], c["current_liabilities"], c["retained_earnings"], c["ebit"],
                equity_value, c["total_liabilities"], c["revenue"])
            or ta <= 0 or c["total_liabilities"] <= 0):
        return out
    x = {"X1 working capital / assets": (c["current_assets"] - c["current_liabilities"]) / ta,
         "X2 retained earnings / assets": c["retained_earnings"] / ta,
         "X3 EBIT / assets": c["ebit"] / ta,
         "X4 equity value / liabilities": equity_value / c["total_liabilities"],
         "X5 sales / assets": c["revenue"] / ta}
    z = float(sum(w * v for w, v in zip([1.2, 1.4, 3.3, 0.6, 1.0], x.values())))
    zone = ("Distress zone (below 1.81)" if z < 1.81 else
            "Grey zone (1.81 to 2.99)" if z <= 2.99 else "Safe zone (above 2.99)")
    out.update(z=z, zone=zone, components=x)
    if market_cap and z > 0 and 0.6 * x["X4 equity value / liabilities"] > z / 2:
        out["market_note"] = ("Mostly driven by market value; it says little about operating strength for platform companies.")
    return out


# ----------------------------------------------------------------- Beneish
BENEISH_THRESHOLD = -1.78  # Beneish 1999; scores above this deserve a closer look
_BENEISH_INPUTS = ["receivables", "revenue", "gross_profit", "current_assets", "ppe", "total_assets",
                   "depreciation", "sga", "current_liabilities", "long_term_debt"]


def beneish_m(df: pd.DataFrame, year: int | None = None) -> dict:
    year, c, p = _pair(df, year)
    out = {"year": year, "m": float("nan"), "flag": "Not available", "indices": {}, "missing": []}
    if p is None:
        out["missing"] = ["a prior year"]
        return out
    missing = [k for k in _BENEISH_INPUTS if not _ok(c[k], p[k])]
    missing += [k for k in ("net_income", "cfo") if not _ok(c[k])]
    if missing:
        out["missing"] = missing
        return out
    gm = lambda r: r["gross_profit"] / r["revenue"]
    aq = lambda r: 1 - (r["current_assets"] + r["ppe"]) / r["total_assets"]
    dep = lambda r: r["depreciation"] / (r["depreciation"] + r["ppe"])
    lv = lambda r: (r["current_liabilities"] + r["long_term_debt"]) / r["total_assets"]
    idx = {
        "DSRI": (c["receivables"] / c["revenue"]) / (p["receivables"] / p["revenue"]),
        "GMI": gm(p) / gm(c),
        "AQI": aq(c) / aq(p),
        "SGI": c["revenue"] / p["revenue"],
        "DEPI": dep(p) / dep(c),
        "SGAI": (c["sga"] / c["revenue"]) / (p["sga"] / p["revenue"]),
        "LVGI": lv(c) / lv(p),
        "TATA": (c["net_income"] - c["cfo"]) / c["total_assets"],
    }
    m = (-4.84 + 0.920 * idx["DSRI"] + 0.528 * idx["GMI"] + 0.404 * idx["AQI"] + 0.892 * idx["SGI"]
         + 0.115 * idx["DEPI"] - 0.172 * idx["SGAI"] + 4.679 * idx["TATA"] - 0.327 * idx["LVGI"])
    flag = ("Above the -1.78 line: possible earnings-manipulation pattern, check the accounts"
            if m > BENEISH_THRESHOLD else "Below the -1.78 line: pattern not flagged")
    out.update(m=float(m), flag=flag, indices={k: float(v) for k, v in idx.items()})
    return out


# ------------------------------------------------------------------- Sloan
def sloan_accruals(df: pd.DataFrame, year: int | None = None) -> dict:
    """(Net income - CFO) / average total assets. High positive = profit not backed by cash."""
    year, c, p = _pair(df, year)
    out = {"year": year, "ratio": float("nan"), "reading": "Not available"}
    if not _ok(c["net_income"], c["cfo"], c["total_assets"]):
        return out
    avg_ta = (c["total_assets"] + p["total_assets"]) / 2 if p is not None and _ok(p["total_assets"]) else c["total_assets"]
    r = float((c["net_income"] - c["cfo"]) / avg_ta)
    reading = ("High (above +10%): profit is running ahead of cash, check why" if r > 0.10 else
               "Low (below -10%): cash is running ahead of profit, check for conservative accounting or one-off cash"
               if r < -0.10 else "Normal range (-10% to +10%)")
    out.update(ratio=r, reading=reading)
    return out


def all_scores(df: pd.DataFrame, market_cap: float | None = None, sector: str | None = None) -> dict:
    return {"piotroski": piotroski(df), "altman": altman_z(df, market_cap=market_cap, sector=sector),
            "beneish": beneish_m(df), "sloan": sloan_accruals(df)}
