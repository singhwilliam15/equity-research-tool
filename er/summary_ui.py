"""Streamlit rendering for the Overview tab: a one-page summary of every other tab. Numbers come from er.summary and
from the objects the other tabs build (the Valuation tab leaves its outcome in st.session_state), never from a
separate calculation."""
from __future__ import annotations
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import banks, fetch, metrics, overview as overview_mod, peers as peers_mod, scores, summary, valuation as v
from .valuation_ui import DISCLAIMER, VERDICT_COLOR

DOT = {"green": ":green[●]", "amber": ":orange[●]", "red": ":red[●]", "grey": ":gray[●]"}
MEANING = {"green": "looks fine", "amber": "worth a look", "red": "worth a close look", "grey": "information only"}


def two_sentences(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return " ".join(parts[:2])


def _fmt_money(x, d=0):
    return "n/a" if x is None or pd.isna(x) else f"{x:,.{d}f}"


def _price_strip(ctx) -> None:
    price_res, board, Q = ctx["price_res"], ctx["board"], ctx["Q"]
    price = ctx["price"]
    daily = price_res.meta.get("daily") if price_res is not None and price_res.data is not None else None
    nifty = board["in_nifty"].series if board.get("in_nifty") is not None else None
    ps = summary.price_strip(daily, nifty, price)
    c = st.columns(5)
    c[0].metric("Price (Rs)", f"{price:,.2f}" if price else "n/a")
    c[1].metric("Day change", "n/a" if pd.isna(ps["day_change"]) else f"{ps['day_change']:+,.2f}",
                None if pd.isna(ps["day_change_pct"]) else f"{ps['day_change_pct']:+.2%}")
    lo, hi = ps["low_52w"], ps["high_52w"]
    if pd.isna(lo) and price_res is not None and price_res.meta.get("low_52w") is not None:
        lo, hi = price_res.meta.get("low_52w", float("nan")), price_res.meta.get("high_52w", float("nan"))
    c[2].metric("52-week range", "n/a" if pd.isna(lo) else f"{lo:,.0f} to {hi:,.0f}",
                None if pd.isna(ps["pos_in_range"]) else f"{ps['pos_in_range']:.0%} of the way up", delta_color="off")
    c[3].metric("1-year return vs Nifty 50", "n/a" if pd.isna(ps["ret_1y"]) else f"{ps['ret_1y']:+.1%}",
                None if pd.isna(ps["rel_1y"]) else f"{ps['rel_1y']:+.1f} points vs Nifty {ps['index_ret_1y']:+.1%}")
    c[4].metric(f"Market cap ({ctx['unit']})", f"{price * ctx['shares']:,.0f}" if price and ctx["shares"] else "n/a")
    cap = fetch.price_caption(Q) if Q is not None and Q.price else ""
    st.caption((cap + " " if cap else "") + ("Price history is not available right now, so day change, 52-week range and "
                                              "the return against the Nifty are left out." if daily is None else
                                              "Day change = last close against the previous close. Returns exclude dividends."))


def _verdict_strip(ctx) -> None:
    out = ctx["outcome"] or {}
    st.markdown("**Valuation verdict**")
    if not out or "price" not in out:
        st.info("The Valuation tab could not be built for this company, so there is no verdict.")
    elif out.get("is_lender"):
        st.info("Banks, NBFCs and insurers are valued on price to book against ROE (or on multiples only), not a "
                "blended DCF range, so there is no blended verdict. See the Valuation tab.")
    elif out.get("needs_target"):
        st.info("Set a target margin on the Valuation tab to see a verdict.")
    elif out.get("blend") is None:
        st.info("Not enough methods have data to build a fair-value range. See the Valuation tab.")
    else:
        b, vd = out["blend"], out["verdict"]
        st.markdown(f"### :{VERDICT_COLOR[vd['label']]}[**{vd['label']}**: fair-value range Rs {b['low']:,.0f} to Rs {b['high']:,.0f}, "
                    f"central value Rs {b['mid']:,.0f} ({vd['upside_to_mid']:+.1%} from Rs {out['price']:,.0f})]")
        if out.get("yours"):
            yv = v.your_number_verdict(out["price"], out["yours"], out["band"])
            st.write(f"**{yv['label']}**: your Rs {out['yours']:,.0f} is {yv['upside']:+.1%} from the market price.")
        if out.get("rating"):
            st.write(f"**Rating on this analysis: {out['rating']}**")
    st.caption("From the Valuation tab assumptions; educational, not investment advice.")


def _tile(col, t) -> None:
    with col.container(border=True):
        st.markdown(f"{DOT[t['status']]} **{t['title']}**")
        for label, value in t["numbers"]:
            st.markdown(f"{label}: **{value}**")
        st.caption(f"{t['line']} ({MEANING[t['status']]})")
        st.caption(f"More in the {t['tab']} tab")


def _projection(ctx) -> None:
    out = ctx["outcome"] or {}
    st.markdown("**Actuals and the Base-case projection**")
    if ctx["lender"] or not out.get("scs") or "Base" not in out["scs"]:
        st.caption("No cash-flow projection is built for this company (lenders and insurers are not valued on a DCF).")
        return
    base = out["scs"]["Base"]
    tbl = summary.projection_table(ctx["df"], ctx["m"], base, 3)
    fmt = {"Revenue": "{:,.0f}", "Revenue growth": "{:.1%}", "EBIT margin": "{:.1%}", "EBIT": "{:,.0f}",
           "Free cash flow to the firm": "{:,.0f}"}
    shown = tbl.apply(lambda row: row.map(lambda x, f=fmt[row.name]: "n/a" if pd.isna(x) else f.format(x)), axis=1)
    st.dataframe(shown, width="stretch")
    st.caption("E = estimate from the Base case on the Valuation tab; change it there. Actual free cash flow is cash from "
               "operations less capex; projected is free cash flow to the firm from the DCF. " + ctx["unit"] + ".")
    n_act = 2
    cols = list(tbl.columns)
    fig = go.Figure()
    fig.add_bar(x=cols[:n_act], y=tbl.loc["Revenue"].iloc[:n_act], name="Revenue (actual)", marker_color="#4C78A8")
    fig.add_bar(x=cols[n_act:], y=tbl.loc["Revenue"].iloc[n_act:], name="Revenue (estimate)", marker_color="#A9C1DC",
                marker_pattern_shape="/")
    fig.add_scatter(x=cols, y=tbl.loc["EBIT margin"], name="EBIT margin", yaxis="y2", mode="lines+markers",
                    line=dict(color="#E45756"))
    fig.update_layout(height=300, margin=dict(l=10, r=10, t=30, b=30), yaxis2=dict(overlaying="y", side="right", tickformat=".0%"),
                      legend=dict(orientation="h"), title="Revenue and EBIT margin: actual and Base-case estimate")
    st.plotly_chart(fig, width="stretch")


def build_tiles(ctx) -> list[dict]:
    out = ctx["outcome"] or {}
    df, m = ctx["df"], ctx["m"]
    sc = scores.all_scores(df, market_cap=ctx["mcap"], sector=ctx["sector"])
    utility = (ctx["info"].get("sector") or "").strip().lower() == "utilities"
    company = {"pe": (out["mu"]["pe"] if out.get("mu") and pd.notna(out["mu"]["pe"]) and out["mu"]["pe"] > 0 else float("nan")),
               "roe": float(m["roe"].dropna().iloc[-1]) if m["roe"].notna().any() else float("nan"),
               "growth": float(m["revenue_growth"].dropna().iloc[-1]) if m["revenue_growth"].notna().any() else float("nan")}
    peer_list = [p for p in ctx["peer_tickers"] if p.upper() != (ctx["ticker"] or "").upper()]
    peers = summary.peer_metrics(peer_list, ctx["load_company"], ctx["quote_fn"]) if peer_list else []
    quality = summary.quality_tile(df, ctx["items"], ctx["shareholding"])
    macro_t = summary.macro_tile(ctx["rec"])
    peers_t = summary.peers_tile(company, peers)
    if ctx["lender"]:
        d_cagr = banks.cagr_after_breaks(df["revenue"], banks.derive(df))[0]
        lt = summary.lender_tiles(df, ctx["reported"], ctx["category"], out.get("mu") or {}, out.get("ke"), d_cagr)
        return lt + [quality, macro_t, peers_t][:3]
    return [summary.growth_tile(df, m), summary.returns_tile(m, out.get("wacc")), summary.cash_tile(df, m),
            summary.scores_tile(sc, False, utility), quality, macro_t, peers_t, summary.valuation_tile(out)]


def render(ctx: dict) -> None:
    info, df, m, name = ctx["info"], ctx["df"], ctx["m"], ctx["name"]
    # ------------------------------------------------------------------ header
    st.subheader(name)
    where = " ".join(x for x in (ctx["ticker"], summary.exchange_label(info.get("exchange"), ctx["ticker"] or "")) if x)
    st.caption(" | ".join(x for x in (where, info.get("sector"), info.get("industry")) if x))
    desc = info.get("longBusinessSummary")
    if desc:
        st.write(two_sentences(desc))
        with st.expander("Full company description (Yahoo Finance)", expanded=False):
            st.write(desc)
    else:
        st.caption("No company description in the saved data; it appears when live data loads.")
    st.caption(ctx["SRC"])
    if ctx["category"] in ("bank", "nbfc"):
        st.warning(f"This looks like a {'bank' if ctx['category'] == 'bank' else 'non-bank lender (NBFC)'}. The industrial ratios "
                   f"(ROCE, Altman Z, working-capital days) are not meaningful for it. Use the {ctx['lender_tab']} tab and "
                   "the price-to-book valuation instead.")
    elif ctx["category"] == "insurer":
        st.warning("This looks like an insurer. The industrial ratios here are not meaningful for it, and bank "
                   "measures do not apply either. See the Insurer note tab for what to use instead.")
    elif ctx["category"] in ("capital_markets", "other_financial"):
        st.warning("This is a financial company that is neither a bank, an NBFC nor an insurer. Industrial ratios "
                   "such as ROCE and working-capital days may not mean much for it; read them with care.")
    if ctx["segment_notes"]:
        st.info(ctx["segment_notes"])
    # ------------------------------------------------------------ price + verdict
    _price_strip(ctx)
    _verdict_strip(ctx)
    # --------------------------------------------------------------------- tiles
    st.markdown("**What the analysis says, tab by tab**")
    tiles = build_tiles(ctx)
    for row in (tiles[:4], tiles[4:8]):
        cols = st.columns(4)
        for col, t in zip(cols, row):
            _tile(col, t)
    st.caption("Dots: green = looks fine, amber = worth a look, red = worth a close look, grey = information only. "
               "They are screens that raise questions, not verdicts on the share.")
    # ---------------------------------------------------------------- projection
    _projection(ctx)
    # ------------------------------------------------------ strengths and checks
    flags = [] if ctx["lender"] else metrics.red_flags(df, m)
    strengths, checks = summary.strengths_and_checks(tiles, flags, 3)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Strengths**")
        for s_ in strengths or ["Nothing stands out as a clear strength from the tiles above."]:
            st.write("- " + s_)
    with c2:
        st.markdown("**Things to check**")
        for s_ in checks or ["No automatic flags fired. That is not a clean bill of health: read the filings."]:
            st.write("- " + s_)
    st.caption("Each item is a hypothesis with its number and the tab it comes from, picked by fixed rules from the tiles.")
    # --------------------------------------------------------------- year by year
    with st.expander("Year by year", expanded=False):
        ht = overview_mod.history_table(df, m, ctx["lender"])
        fmt = {r: ("{:.1%}" if r in overview_mod.PERCENT_ROWS else "{:.2f}" if r == "Debt to equity" else "{:,.0f}") for r in ht.index}
        st.dataframe(ht.apply(lambda row: row.map(lambda x, f=fmt[row.name]: "n/a" if pd.isna(x) else f.format(x)), axis=1),
                     width="stretch")
        st.caption(f"{ctx['unit']}. {len(df)} fiscal years of data. Growth and margin figures are calculated the same way on every tab.")
