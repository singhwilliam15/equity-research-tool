"""Numbers and rules behind the Overview tab. Pure functions: the Overview and the other tabs call the same code,
so the Overview never carries a separate calculation.

Status colours mean "worth a look" (amber) or "looks fine" (green) or "information only" (grey). Red is used only
for leverage above 3x net debt / EBITDA and the existing red-flag conditions. None of them is a view on the share."""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import metrics, valuation as v

EXCHANGE = {"NSI": "NSE", "NSE": "NSE", "NMS": "", "BSE": "BSE", "BOM": "BSE"}


def exchange_label(yahoo_code: str | None, ticker: str) -> str:
    """'NSE' or 'BSE' from Yahoo's exchange code (NSI, BSE...) or, without one, from the ticker's suffix."""
    code = (yahoo_code or "").upper().strip()
    if code in EXCHANGE and EXCHANGE[code]:
        return EXCHANGE[code]
    t = (ticker or "").upper()
    return "NSE" if t.endswith(".NS") else "BSE" if t.endswith(".BO") else (code or "")


# ------------------------------------------------------------------ price strip
def _on_or_before(s: pd.Series, when: pd.Timestamp) -> float:
    w = s[s.index <= when]
    return float(w.iloc[-1]) if len(w) else float("nan")


def price_strip(prices: pd.Series | None, index_prices: pd.Series | None, quote_price: float) -> dict:
    """Day change, 52-week range and position in it, and the 1-year return against the index.

    day change = last close less the previous close; position = (price - low) / (high - low) with the quote price;
    1-year return = quote price against the last close on or before one year before the last close."""
    out = {k: float("nan") for k in ("day_change", "day_change_pct", "low_52w", "high_52w", "pos_in_range",
                                      "ret_1y", "index_ret_1y", "rel_1y")}
    if prices is not None and len(prices.dropna()) >= 2:
        s = prices.dropna().copy()
        s.index = pd.DatetimeIndex(s.index).tz_localize(None)
        last_day = s.index[-1]
        out["day_change"] = float(s.iloc[-1] - s.iloc[-2])
        out["day_change_pct"] = float(s.iloc[-1] / s.iloc[-2] - 1)
        year = s[s.index > last_day - pd.Timedelta(days=365)]
        out["low_52w"], out["high_52w"] = float(year.min()), float(year.max())
        if out["high_52w"] > out["low_52w"] and quote_price:
            out["pos_in_range"] = (quote_price - out["low_52w"]) / (out["high_52w"] - out["low_52w"])
        ago = _on_or_before(s, last_day - pd.Timedelta(days=365))
        if pd.notna(ago) and ago > 0 and quote_price:
            out["ret_1y"] = quote_price / ago - 1
        if index_prices is not None and len(index_prices.dropna()) >= 2:
            ix = index_prices.dropna().copy()
            ix.index = pd.DatetimeIndex(ix.index).tz_localize(None)
            iago = _on_or_before(ix, ix.index[-1] - pd.Timedelta(days=365))
            if pd.notna(iago) and iago > 0:
                out["index_ret_1y"] = float(ix.iloc[-1] / iago - 1)
        if pd.notna(out["ret_1y"]) and pd.notna(out["index_ret_1y"]):
            out["rel_1y"] = (out["ret_1y"] - out["index_ret_1y"]) * 100            # percentage points
    return out


# ------------------------------------------------------------------ status rules
ORDER = {"red": 3, "amber": 2, "green": 1, "grey": 0}


def worst(*statuses: str) -> str:
    """The most cautious of several statuses (red, then amber, then green); grey only if all are grey."""
    real = [s for s in statuses if s != "grey"]
    return max(real, key=ORDER.get) if real else "grey"


def tile_status(kind: str, value: float, **kw) -> str:
    """'green' | 'amber' | 'red' | 'grey' by fixed rules.

    returns_spread: ROCE less WACC in percentage points: above 5 green, otherwise amber.
    net_debt_ebitda: at or below 1x (or net cash) green, 1 to 3x amber, above 3x red.
    cfo_ni: at least 0.9 green, below 0.6 amber, between those grey.
    growth_margin: value = change in EBITDA margin (fraction); kw growth = latest revenue growth. Margin flat or up
    (not more than 0.5 point lower) with growth above 0 is green, else amber."""
    if kind == "growth_margin":
        g = kw.get("growth", float("nan"))
        if pd.isna(value) or pd.isna(g):
            return "grey"
        return "green" if value >= -0.005 and g > 0 else "amber"
    if pd.isna(value):
        return "grey"
    if kind == "returns_spread":
        return "green" if value > 5 else "amber"
    if kind == "net_debt_ebitda":
        return "green" if value < 1 else "amber" if value <= 3 else "red"
    if kind == "cfo_ni":
        return "green" if value >= 0.9 else "amber" if value < 0.6 else "grey"
    raise ValueError(f"unknown tile kind {kind}")


# ------------------------------------------------------------------ projection
def projection_table(df: pd.DataFrame, m: pd.DataFrame, base_scenario, years: int = 3) -> pd.DataFrame:
    """Last two actual years and the next `years` projected years from the Base case, as columns FY2025A ... FY2029E.

    Rows: revenue, revenue growth, EBIT margin, EBIT, free cash flow to the firm. Actual free cash flow is operating
    cash flow less capex (the statements carry no unlevered figure); projected is the DCF's FCFF."""
    sc = base_scenario
    proj = v.project(float(df["revenue"].iloc[-1]), sc).head(years)
    margins = v.margin_path(sc)[:years]
    rates = v.growth_path(sc)[:years]
    cols = {}
    for y in list(df.index[-2:]):
        i = df.index.get_loc(y)
        rev = float(df["revenue"].iloc[i])
        cols[f"FY{y}A"] = {"Revenue": rev, "Revenue growth": float(m["revenue_growth"].iloc[i]),
                           "EBIT margin": float(m["ebit_margin"].iloc[i]), "EBIT": float(df["ebit"].iloc[i]),
                           "Free cash flow to the firm": float(m["fcf"].iloc[i])}
    last_year = int(df.index[-1])
    for t in range(1, len(proj) + 1):
        rev = float(proj["revenue"].iloc[t - 1])
        cols[f"FY{last_year + t}E"] = {"Revenue": rev, "Revenue growth": rates[t - 1], "EBIT margin": margins[t - 1],
                                       "EBIT": rev * margins[t - 1], "Free cash flow to the firm": float(proj["fcff"].iloc[t - 1])}
    return pd.DataFrame(cols)


# ------------------------------------------------------------------ peers
def peer_rank(company: dict, peers: list[dict], metric: str, lower_is_better: bool) -> tuple[int, int]:
    """(rank, how many) of the company among itself and the peers with a value for `metric`. (0, 0) if it has none."""
    mine = company.get(metric)
    if mine is None or pd.isna(mine):
        return 0, 0
    others = [p[metric] for p in peers if p.get(metric) is not None and pd.notna(p.get(metric))]
    better = sum(1 for x in others if (x < mine if lower_is_better else x > mine))
    return better + 1, len(others) + 1


def ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def peer_metrics(tickers: list[str], load_company, quote_fn=None) -> list[dict]:
    """P/E, ROE and latest revenue growth for each peer that has statements and a price: [{ticker, pe, roe, growth}].
    ROE and growth are calculated the same way for every company (er.metrics)."""
    from . import peers as peers_mod
    table, _, _ = peers_mod.peer_multiples(tickers, load_company, quote_fn)
    out = []
    for t in tickers:
        try:
            r = load_company(t)
            d = r.data.dropna(how="all") if r.data is not None else None
            if d is None or d.empty:
                continue
            mm = metrics.build(d)
        except Exception:
            continue
        pe = float(table.loc[t, "pe"]) if table is not None and t in table.index and pd.notna(table.loc[t, "pe"]) else float("nan")
        out.append({"ticker": t, "pe": pe if pe > 0 else float("nan"),
                    "roe": float(mm["roe"].dropna().iloc[-1]) if mm["roe"].notna().any() else float("nan"),
                    "growth": float(mm["revenue_growth"].dropna().iloc[-1]) if mm["revenue_growth"].notna().any() else float("nan")})
    return out


# ------------------------------------------------------------------ strengths and checks
def strengths_and_checks(tiles: list[dict], flags: list[str], k: int = 3) -> tuple[list[str], list[str]]:
    """At most k strengths (green tiles that carry a strength sentence, in tile order) and k things to check:
    the existing red flags first, then red tiles, then amber tiles."""
    strengths = [t["strength"] for t in tiles if t.get("status") == "green" and t.get("strength")][:k]
    checks = list(flags)
    for status in ("red", "amber"):
        checks += [t["check"] for t in tiles if t.get("status") == status and t.get("check")]
    return strengths, checks[:k]


# ------------------------------------------------------------------ tile builders
def _pc(x, d=1):
    return "n/a" if x is None or pd.isna(x) else f"{x:.{d}%}"


def _tile(tab: str, title: str, numbers: list[tuple[str, str]], status: str, line: str,
          strength: str | None = None, check: str | None = None) -> dict:
    return {"tab": tab, "title": title, "numbers": numbers, "status": status, "line": line,
            "strength": strength, "check": check}


def growth_tile(df, m, lender_cagr: float | None = None, margin_label: str = "EBITDA margin") -> dict:
    g = metrics.cagr(df["revenue"]) if lender_cagr is None else lender_cagr
    y = m["revenue_growth"].dropna()
    latest = float(y.iloc[-1]) if len(y) else float("nan")
    em = m["ebitda_margin"].dropna()
    delta = float(em.iloc[-1] - em.iloc[0]) if len(em) >= 2 else float("nan")
    nums = [("Revenue CAGR", _pc(g)), ("Latest-year growth", _pc(latest))]
    if len(em) >= 2:
        nums.append((margin_label, f"{em.iloc[0]:.1%} to {em.iloc[-1]:.1%}"))
    st_ = tile_status("growth_margin", delta, growth=latest)
    word = "up" if delta > 0.005 else "down" if delta < -0.005 else "about flat"
    line = f"Revenue {'growing' if pd.notna(latest) and latest > 0 else 'not growing'}; margin {word} over the period."
    return _tile("Growth and margins", "Growth and margins", nums, st_, line,
                 strength=f"Revenue growth {_pc(latest)} a year with the {margin_label.lower()} {word} (Growth and margins)" if st_ == "green" else None,
                 check=f"Growth {_pc(latest)} with the {margin_label.lower()} {word}: find out what moved it (Growth and margins)" if st_ == "amber" else None)


def returns_tile(m, wacc: float | None) -> dict:
    roe, roce = (m[c].dropna() for c in ("roe", "roce"))
    roe_v = float(roe.iloc[-1]) if len(roe) else float("nan")
    roce_v = float(roce.iloc[-1]) if len(roce) else float("nan")
    spread = (roce_v - wacc) * 100 if wacc is not None and pd.notna(roce_v) else float("nan")
    nums = [("ROE", _pc(roe_v)), ("ROCE", _pc(roce_v)),
            ("ROCE less WACC", "n/a" if pd.isna(spread) else f"{spread:+.1f} points")]
    st_ = tile_status("returns_spread", spread)
    line = ("ROCE is above the cost of capital." if st_ == "green" else
            "Earns below its cost of capital." if pd.notna(spread) and spread < 0 else
            "ROCE is only slightly above the cost of capital." if pd.notna(spread) else "WACC not available, so no spread.")
    return _tile("Returns", "Returns", nums, st_, line,
                 strength=f"ROCE {_pc(roce_v)} against WACC {_pc(wacc)} (Returns)" if st_ == "green" else None,
                 check=(f"ROCE {_pc(roce_v)} against WACC {_pc(wacc)}: earns below its cost of capital (Returns)" if spread < 0
                        else f"ROCE {_pc(roce_v)} is close to WACC {_pc(wacc)} (Returns)") if st_ == "amber" else None)


def cash_tile(df, m) -> dict:
    nd = metrics.net_debt_with_treasury(df)
    eb = df["ebitda"].dropna()
    ratio = nd / float(eb.iloc[-1]) if len(eb) and eb.iloc[-1] > 0 else float("nan")
    net_cash = pd.notna(nd) and nd <= 0
    c = m["cfo_to_net_income"].dropna()
    cn = float(c.iloc[-1]) if len(c) else float("nan")
    fcf = m["fcf"].dropna()
    s1 = "green" if net_cash else tile_status("net_debt_ebitda", ratio)
    s2 = tile_status("cfo_ni", cn)
    st_ = worst(s1, s2)
    nums = [("Net debt / EBITDA", "net cash" if net_cash else ("n/a" if pd.isna(ratio) else f"{ratio:.1f}x")),
            ("Cash from operations / net income", "n/a" if pd.isna(cn) else f"{cn:.1f}x"),
            ("Free cash flow", "n/a" if not len(fcf) else f"{fcf.iloc[-1]:,.0f}")]
    line = ("Net cash and earnings backed by cash." if net_cash and s2 == "green" else
            "Leverage is high." if s1 == "red" else "Cash conversion is weak." if s2 == "amber" else
            "Moderate leverage." if s1 == "amber" else "Leverage and cash conversion look fine.")
    return _tile("Cash and leverage", "Cash and leverage", nums, st_, line,
                 strength=("Net cash and cash flow " + f"{cn:.1f}x net income (Cash and leverage)") if st_ == "green" and net_cash else
                 (f"Net debt {ratio:.1f}x EBITDA with cash flow {cn:.1f}x net income (Cash and leverage)" if st_ == "green" else None),
                 check=(f"Net debt {ratio:.1f}x EBITDA (Cash and leverage)" if s1 in ("amber", "red") and pd.notna(ratio)
                        else f"Cash from operations only {cn:.1f}x net income (Cash and leverage)") if st_ in ("amber", "red") else None)


def scores_tile(sc: dict, lender: bool, utility: bool) -> dict:
    p, z, b = sc["piotroski"], sc["altman"], sc["beneish"]
    nums = [("Piotroski", "not meaningful for lenders" if lender else (f"{p['score']} / {p['available']}" if p["available"] else "n/a")),
            ("Altman Z", "not meaningful" if lender else ("n/a" if pd.isna(z["z"]) else f"{z['z']:.1f} ({z['zone'].split(' (')[0]})")),
            ("Beneish M", "n/a" if pd.isna(b["m"]) else f"{b['m']:.2f}")]
    statuses = []
    if not lender and p["available"]:
        statuses.append("green" if p["score"] >= 7 else "amber" if p["score"] <= 3 else "grey")
    if not lender and pd.notna(z["z"]):
        statuses.append("green" if z["z"] > 2.99 else "amber" if z["z"] >= 1.81 else "red")
    if pd.notna(b["m"]):
        statuses.append("amber" if b["m"] > -1.78 else "green")
    st_ = worst(*statuses) if statuses else "grey"
    notes = []
    if z.get("market_note"):
        notes.append("Altman Z is mostly driven by market value.")
    if utility:
        notes.append("Read with care for regulated utilities: high leverage is part of the regulated model.")
    line = " ".join(notes) or ("Screens only; none proves anything." if statuses else "Not enough data for the scores.")
    bad = [n for n, s in (("Beneish M above -1.78", pd.notna(b["m"]) and b["m"] > -1.78),
                          ("Altman Z below 2.99", not lender and pd.notna(z["z"]) and z["z"] < 2.99)) if s]
    return _tile("Scores", "Scores", nums, st_, line,
                 strength="Scores show no warning (Scores)" if st_ == "green" else None,
                 check=(f"{' and '.join(bad)} (Scores)" if bad else "Piotroski is low (Scores)") if st_ in ("amber", "red") else None)


def quality_flags(items: list[dict], shareholding: pd.DataFrame | None) -> list[str]:
    """Fixed rules: a promoter pledge above 0%, or an auditor item that mentions an emphasis of matter or a qualified
    opinion (and not 'no qualification' / 'unqualified')."""
    out = []
    if shareholding is not None and len(shareholding):
        pl = shareholding.iloc[-1].get("pledged_pct_of_promoter")
        if pd.notna(pl) and pl > 0:
            out.append(f"{pl:.1f}% of promoter shares pledged")
    for i in items:
        if i.get("type") == "auditor_remark":
            t = (i.get("summary", "") + " " + i.get("quote", "")).lower()
            if "emphasis of matter" in t or (("qualified opinion" in t or "qualification" in t) and "no qualif" not in t
                                             and "unqualified" not in t):
                out.append(f"Auditor remark FY{i.get('fy')}")
    return out


def quality_tile(df, items, shareholding) -> dict:
    from . import quality
    a = quality.capital_allocation(df, 3)
    s = a.get("shares") or {}
    nums = ([("Of operating cash, 3 years: capex", _pc(s["Capex"], 0)), ("dividends", _pc(s["Dividends"], 0)),
             ("buybacks", _pc(s["Buybacks"], 0))] if s else [("Capital allocation", "n/a")])
    flags = quality_flags(items, shareholding)
    nothing_saved = not items and (shareholding is None or not len(shareholding))
    nums.append(("Quality items flagged", str(len(flags))))
    st_ = "grey" if nothing_saved else "amber" if flags else "green"
    return _tile("Quality and management", "Quality and management", nums, st_,
                 "No quality items or shareholding saved for this company yet." if nothing_saved else
                 ("Flagged: " + "; ".join(flags) + ".") if flags else "No pledge or auditor emphasis flagged on the saved items.",
                 strength="No pledge or auditor emphasis flagged (Quality and management)" if st_ == "green" else None,
                 check=f"{len(flags)} quality item(s) flagged: {'; '.join(flags)} (Quality and management)" if flags else None)


def macro_tile(rec: dict | None) -> dict:
    if not rec:
        return _tile("Macro link and reconciliation", "Macro link", [("Sector map", "none selected")], "grey",
                     "No sector map selected: pick the nearest on the Macro link tab.")
    nums = [("Sector map", rec["sector"]), ("Base-case average growth", _pc(rec["avg"])),
            ("Top-down range", f"{rec['low']:.1%} to {rec['high']:.1%}"), ("Position", rec["position"])]
    st_ = "green" if rec["position"] == "inside" else "amber"
    return _tile("Macro link and reconciliation", "Macro link", nums, st_,
                 f"Base-case growth sits {rec['position']} the top-down range." if rec["position"] == "inside" else
                 f"Base-case growth sits {rec['position']} the top-down range: a hypothesis to test, not a verdict.",
                 strength=None,
                 check=f"Base-case growth {_pc(rec['avg'])} is {rec['position']} the top-down range {rec['low']:.1%} to {rec['high']:.1%} (Macro link)" if st_ == "amber" else None)


def peers_tile(company: dict, peers: list[dict]) -> dict:
    if not peers:
        return _tile("Peers", "Peers", [("Peers", "none set")], "grey", "No peers set.")
    nums = []
    for key, label, low in (("pe", "P/E", True), ("roe", "ROE", False), ("growth", "Revenue growth", False)):
        r, n = peer_rank(company, peers, key, low)
        nums.append((label, f"{ordinal(r)} {'lowest' if low else 'highest'} of {n}" if n else "n/a"))
    return _tile("Peers", "Peers", nums, "grey", f"Against {len(peers)} default peer(s); information only, not a verdict.")


def valuation_tile(out: dict | None) -> dict:
    if not out or not out.get("values"):
        return _tile("Valuation", "Valuation detail", [("DCF", "not built for this company")], "grey",
                     "See the Valuation tab for how this company is valued.")
    vals = out["values"]
    nums = [(c, f"Rs {vals[c]:,.0f}") for c in ("Bear", "Base", "Bull") if c in vals and pd.notna(vals[c])]
    lv = out.get("lever")
    if lv is not None and len(lv.dropna(subset=["swing"])):
        nums.append(("Biggest lever", str(lv.dropna(subset=["swing"]).index[0])))
    g = out.get("implied_growth")
    nums.append(("Growth the price implies", _pc(g) if g is not None else "n/a"))
    return _tile("Valuation", "Valuation detail", nums, "grey", "Value per share by case; information only.")


# ------------------------------------------------------------------ lender tiles
def _rep(reported, col):
    from . import banks
    return banks.latest_reported(reported, col)


def lender_tiles(df: pd.DataFrame, reported, category: str, mu: dict, ke: float | None, cagr_after_break: float) -> list[dict]:
    """Tiles for a bank or NBFC, from the same reported disclosures and derived figures as the lender tab."""
    from . import banks, nbfc
    d = banks.derive(df) if category == "bank" else nbfc.derive_nbfc(df)
    tab = "Bank view" if category == "bank" else "NBFC view"
    gn, nn, car, casa, nim_r, roa_r, roe_r = (_rep(reported, c) for c in
                                               ("gnpa_pct", "nnpa_pct", "car_pct", "casa_pct", "nim_pct", "roa_pct", "roe_pct"))
    nim_d = float(d["nim_proxy"].dropna().iloc[-1]) if "nim_proxy" in d and d["nim_proxy"].notna().any() else float("nan")
    roa_d = float(d["roa"].dropna().iloc[-1]) if d["roa"].notna().any() else float("nan")
    roe_d = float(d["roe"].dropna().iloc[-1]) if d["roe"].notna().any() else float("nan")
    roe_use = roe_r if pd.notna(roe_r) else roe_d
    pb = mu.get("price_to_book", float("nan"))
    growth = growth_tile(df, pd.DataFrame({"revenue_growth": df["revenue"].pct_change(), "ebitda_margin": df["net_income"] / df["revenue"]}),
                         lender_cagr=cagr_after_break, margin_label="Net margin")
    spread = (roe_use - ke) * 100 if ke is not None and pd.notna(roe_use) else float("nan")
    returns_status = "grey" if pd.isna(spread) else ("green" if spread > 0 else "amber")
    rr = banks.reported_return(reported, "roe_pct")
    returns_numbers = [("ROA", _pc(roa_r if pd.notna(roa_r) else roa_d, 2) + (" (reported)" if pd.notna(roa_r) else " (derived)")),
                       ("ROE", _pc(roe_use) + (" (reported)" if pd.notna(roe_r) else " (derived)"))]
    if rr:
        returns_numbers.append(("ROE, calculated from Yahoo; differs from reported", _pc(roe_d)))
    returns_numbers.append(("Price / book", "n/m" if pd.isna(pb) or pb <= 0 else f"{pb:.2f}x"))
    src_line = (f" Reported ROE: {rr['source']}, page {rr['page']}." if rr else "")
    return [
        growth,
        _tile(tab, "Asset quality", [("Gross NPA", "n/a" if pd.isna(gn) else f"{gn:.2%}"),
                                     ("Net NPA", "n/a" if pd.isna(nn) else f"{nn:.2%}")], "grey",
              "Reported by the company; not recorded yet." if pd.isna(gn) else "As reported by the company."),
        _tile(tab, "Capital and funding", [("Capital adequacy", "n/a" if pd.isna(car) else f"{car:.2%}")]
              + ([("CASA ratio", "n/a" if pd.isna(casa) else f"{casa:.1%}")] if category == "bank" else []), "grey",
              "As reported by the company."),
        _tile(tab, "Margin", [("NIM (reported)" if pd.notna(nim_r) else "NIM (proxy)", _pc(nim_r if pd.notna(nim_r) else nim_d, 2))], "grey",
              "Reported where saved, otherwise a proxy from Yahoo's statements."),
        _tile(tab, "Returns and valuation",
              returns_numbers, returns_status,
              ("ROE is above the cost of equity." if returns_status == "green" else
               "ROE is below the cost of equity." if returns_status == "amber" else "Cost of equity not available.") + src_line,
              strength=f"ROE {_pc(roe_use)} against cost of equity {_pc(ke)} (Valuation)" if returns_status == "green" else None,
              check=f"ROE {_pc(roe_use)} below cost of equity {_pc(ke)} (Valuation)" if returns_status == "amber" else None),
    ]
