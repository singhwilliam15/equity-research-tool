"""Streamlit rendering for the Macro link and reconciliation tab. Logic lives in er.reconcile."""
from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import macro, metrics, reconcile, valuation as v
from .macro_ui import fmt_value, status_text

EFFECT = {"+": "Helps when it rises", "-": "Hurts when it rises", "mixed": "Depends"}


def _factor_table(rows: list[dict], board: dict) -> pd.DataFrame:
    out = []
    for r in rows:
        rd = board.get(r["factor"])
        ind = macro.BY_KEY[r["factor"]]
        have = rd is not None and rd.status != "missing"
        out.append({
            "Factor": ind.name, "If it rises": EFFECT[r["effect"]], "Why": r["why"],
            "Latest": fmt_value(rd.latest, ind.unit) if have else "no data yet",
            "Period": rd.latest_date.strftime("%b %Y") if have and rd.latest_date is not None else "n/a",
            "Direction": rd.direction if have else "n/a",
            "Status": status_text(rd) if rd is not None else "n/a"})
    return pd.DataFrame(out).set_index("Factor")


def _bottom_up(ticker: str, df: pd.DataFrame, m: pd.DataFrame, discount: float) -> dict:
    """Per case: stage-1 growth and the average growth over the whole forecast (fade included).
    Uses the Valuation tab's inputs if the user has set them, else the starting rules."""
    from dataclasses import replace
    start = v.starting_scenarios(df, m, discount, 0.04)
    years = int(st.session_state.get(f"{ticker}_years", 10))
    fade = int(st.session_state.get(f"{ticker}_fade", min(5, years)))
    out = {}
    for case in ("Bear", "Base", "Bull"):
        shown = st.session_state.get(f"{ticker}_{case}_g")          # stored as a percent by the Valuation tab
        tg = st.session_state.get(f"{ticker}_{case}_tg")
        sc = replace(start[case], growth=(float(shown) / 100) if shown is not None else start[case].growth,
                     terminal_growth=(float(tg) / 100) if tg is not None else start[case].terminal_growth,
                     years=years, fade_years=fade)
        out[case] = {"stage1": sc.growth, "average": v.average_growth(sc), "terminal": sc.terminal_growth,
                     "years": years, "fade": fade}
    return out


def render(ticker: str, name: str, df: pd.DataFrame, m: pd.DataFrame, info: dict, board: dict, price_res,
           load_series, SRC: str) -> dict | None:
    sm = reconcile.load_sector_map()
    guess = reconcile.sector_for(ticker, info.get("sector"), info.get("industry"))
    sectors = list(sm)
    sector = st.selectbox("Sector map to use", sectors, index=sectors.index(guess) if guess in sectors else None,
                          key=f"{ticker}_rec_sector", placeholder="Pick the nearest sector map",
                          help="Chosen from the company's sector label. Change it if the company straddles sectors.")
    if sector is None:
        st.info("No sector map selected: pick the nearest. Nothing below is shown until one is picked.")
        return None
    smap = sm[sector]
    st.caption("Sector maps are curated hypotheses (data/sector_map.json), not data. Latest readings come from the "
               "Global and India tabs and keep their dates and sources.")

    # ----------------------------------------------------------- the map
    st.subheader("1. What moves this sector")
    st.markdown("**Revenue drivers**")
    st.dataframe(_factor_table(smap["revenue"], board), width="stretch")
    st.markdown("**Cost drivers**")
    st.dataframe(_factor_table(smap["cost"], board), width="stretch")

    # ------------------------------------------------------ correlation hint
    st.subheader("2. Has the stock moved with these factors? (a hint, not proof)")
    daily = price_res.meta.get("daily") if price_res is not None and price_res.data is not None else None
    if daily is None:
        st.info("Price history is not available right now, so the historical link is left out rather than estimated.")
    else:
        keys = list(dict.fromkeys(r["factor"] for r in smap["revenue"] + smap["cost"]))
        factors, skipped = {}, []
        for k in keys:
            rd = board.get(k)
            if rd is not None and rd.series is not None and len(rd.series) >= 40 and macro.BY_KEY[k].freq != "annual":
                factors[k] = (rd.series, k in reconcile.RATE_KEYS)
            else:
                skipped.append(macro.BY_KEY[k].name)
        mkt = board["in_nifty"].series if board.get("in_nifty") is not None else None
        ct = reconcile.factor_correlations(daily, factors, market_daily=mkt) if factors else pd.DataFrame()
        if not ct.empty:
            show = ct.rename(index={k: macro.BY_KEY[k].name for k in ct.index}).rename(columns={
                "n": "Months", "corr": "Correlation", "corr_beyond_market": "Beyond the market",
                "noise_band": "Noise band (+/-)", "reading": "Reading"})
            st.dataframe(show.style.format({"Correlation": "{:+.2f}", "Beyond the market": "{:+.2f}",
                                            "Noise band (+/-)": "{:.2f}"}, na_rep="n/a"), width="stretch")
        st.caption("Correlation of the stock's monthly returns with each factor's monthly change over up to five years. "
                   "'Beyond the market' removes the stock's own link to the Nifty 50 first. A correlation smaller than "
                   "the noise band (2 / square root of months) cannot be told apart from chance. Correlation is not "
                   "causation and the past may not repeat. "
                   + (f"Left out for lack of free long monthly history: {', '.join(skipped)}." if skipped else ""))

    # ----------------------------------------------------------- top-down
    st.subheader("3. Top-down growth range")
    real, cpi = load_series("worldbank", "NY.GDP.MKTP.KD.ZG", "IND"), load_series("worldbank", "FP.CPI.TOTL.ZG", "IND")
    nom = reconcile.nominal_gdp_growth(real, cpi) if real is not None and cpi is not None else pd.Series(dtype=float)
    mix_note, mix_rows = None, None
    try:
        from . import erp as _erp
        mix_entry = _erp.load_mixes().get(ticker.upper())
        mix_shares = _erp.shares_from_amounts(mix_entry["amounts"]) if mix_entry else None
    except Exception:
        mix_shares = None
    if mix_shares and len(nom) >= 3:
        growth = {}
        for r_, code in reconcile.REGION_CODE.items():
            if r_ == "india":
                growth[r_] = float(nom.tail(3).mean()) / 100
                continue
            try:
                a_, b_ = load_series("worldbank", "NY.GDP.MKTP.KD.ZG", code), load_series("worldbank", "FP.CPI.TOTL.ZG", code)
                n_ = reconcile.nominal_gdp_growth(a_, b_) if a_ is not None and b_ is not None else pd.Series(dtype=float)
                growth[r_] = float(n_.tail(3).mean()) / 100 if len(n_) >= 3 else None
            except Exception:
                growth[r_] = None
        wg = reconcile.weighted_nominal_growth(mix_shares, growth)
        if wg["value"] is not None:
            mix_rows, mix_note = wg["rows"], f"weighted by where {name} earns its revenue ({mix_entry['fy']})"
            d_base = wg["value"]
    if mix_rows is None and len(nom) >= 3:
        d_base = float(nom.tail(3).mean()) / 100
        mix_note = "India's nominal GDP only: no revenue mix is on file for this company, so it is not weighted by region"
    if mix_rows is not None:
        with st.expander("How the top-down growth is weighted by region"):
            st.dataframe(pd.DataFrame([{"Region": reconcile.REGION_LABEL[r["region"]], "Revenue share": r["share"],
                                        "Nominal GDP growth (3-yr avg)": r["growth"], "Note": r["note"]}
                                       for r in mix_rows]).style.format({"Revenue share": "{:.1%}",
                                       "Nominal GDP growth (3-yr avg)": "{:.1%}"}), width="stretch")
            st.caption("Revenue shares come from the annual-report geographic split (data/erp/revenue_mix.json). Growth "
                       "per region = World Bank real GDP growth + consumer inflation, averaged over the last three years.")
    if len(nom) >= 3:
        st.caption(f"Base growth: {mix_note}. " if mix_note else "")
        st.caption(f"Nominal GDP growth proxy (World Bank real GDP growth + consumer inflation): "
                   + ", ".join(f"{y}: {x:.1f}%" for y, x in nom.tail(5).items())
                   + ". It is an approximation of nominal growth, not the official GDP deflator.")
    else:
        d_base = 0.10
        st.caption("World Bank GDP or inflation could not be loaded, so 10% is shown as an assumption. Edit it.")
    c = st.columns(4)
    g_lo = c[0].number_input("Nominal GDP growth, low (%)", -5.0, 25.0, round((d_base - 0.02) * 100, 1), 0.5,
                             key=f"{ticker}_gdp_lo") / 100
    g_base = c[1].number_input("Base (%)", -5.0, 25.0, round(d_base * 100, 1), 0.5, key=f"{ticker}_gdp_base") / 100
    g_hi = c[2].number_input("High (%)", -5.0, 25.0, round((d_base + 0.02) * 100, 1), 0.5, key=f"{ticker}_gdp_hi") / 100
    gap = c[3].number_input("Sector gap to GDP (points)", -15.0, 15.0, 0.0, 0.5, key=f"{ticker}_gap",
                            help="How much faster (+) or slower (-) the sector tends to grow than nominal GDP. "
                                 "Start at 0 and set it from sector evidence.") / 100
    hist_cagr = metrics.cagr(df["revenue"])
    if pd.notna(hist_cagr) and len(nom):
        yrs = [y for y in df.index if y in nom.index]
        ref = float(nom.loc[yrs].mean()) / 100 if yrs else float("nan")
        if pd.notna(ref):
            st.caption(f"For reference only: the company's own revenue CAGR is {hist_cagr:.1%} against nominal GDP "
                       f"growth averaging {ref:.1%} over the same years, a gap of {(hist_cagr - ref) * 100:+.1f} points. "
                       "That is one company's history, not the sector's gap.")
    rng = reconcile.top_down_range(g_lo, g_base, g_hi, gap)

    # ---------------------------------------------------------- bottom-up
    st.subheader("4. Bottom-up base case against the range")
    discount = st.session_state.get(f"{ticker}_Base_r")
    bu = _bottom_up(ticker, df, m, (float(discount) / 100) if discount else 0.12)
    from_val = f"{ticker}_Base_g" in st.session_state
    c = st.columns(4)
    c[0].metric("Top-down low", f"{rng['low']:.1%}")
    c[1].metric("Top-down high", f"{rng['high']:.1%}")
    b = bu["Base"]
    c[2].metric("Bottom-up base: average growth", f"{b['average']:.1%}",
                help=f"Stage-1 rate {b['stage1']:.1%} for {b['years'] - b['fade']} years, then a straight-line fade to "
                     f"{b['terminal']:.1%} over {b['fade']} years. This is the compound average over all {b['years']} years.")
    c[3].metric("Position (on the average)", reconcile.position(b["average"], rng["low"], rng["high"])["label"].capitalize())
    st.caption(f"Base case stage-1 rate: {b['stage1']:.1%}. Average over {b['years']} years including the fade: {b['average']:.1%}. "
               "The comparison with the range uses the average, because the fade pulls later years down.")
    fig = go.Figure()
    fig.add_shape(type="rect", x0=rng["low"] * 100, x1=rng["high"] * 100, y0=0, y1=1, fillcolor="#4C78A8",
                  opacity=0.25, line_width=0)
    fig.add_vline(x=rng["base"] * 100, line_dash="dot", line_color="#4C78A8")
    for case, color in (("Bear", "#E45756"), ("Base", "#54A24B"), ("Bull", "#F58518")):
        fig.add_scatter(x=[bu[case]["average"] * 100], y=[0.5], mode="markers+text", text=[case], textposition="top center",
                        marker=dict(size=14, color=color), showlegend=False)
    fig.update_layout(title="Sector growth range (shaded) and the company's bear / base / bull average growth",
                      xaxis_title="Revenue growth a year (%)", yaxis=dict(visible=False, range=[0, 1]), height=240,
                      margin=dict(l=10, r=10, t=50, b=40))
    st.plotly_chart(fig, width="stretch")
    st.markdown(reconcile.reconciliation_note(name, sector, b["average"], rng, smap, stage1=b["stage1"]))
    result = {"sector": sector, "avg": b["average"], "stage1": b["stage1"], "low": rng["low"], "high": rng["high"],
              "position": reconcile.position(b["average"], rng["low"], rng["high"])["label"]}
    st.caption(SRC + (" Bottom-up growth is taken from your Valuation-tab inputs." if from_val else
                      " Bottom-up growth uses the starting rules (open the Valuation tab to set your own).")
               + " The DCF growth rate applies to the first stage of the forecast, so this is a rough comparison. "
                 "This tab states where an estimate sits against a range and what might justify it. "
                 "It is not a buy or sell call.")
    return result
