"""Streamlit rendering for the Valuation tab. All numbers come from er.valuation (tested)."""
from __future__ import annotations
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import assumptions, banks, fetch as fetch_mod, erp as erp_mod, metrics, peers as peers_mod, valuation as v

MACRO_FILE = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "macro" / "valuation_inputs.json"
CASES = ["Bear", "Base", "Bull", "Management-guided"]


def _load_macro() -> dict:
    try:
        return json.loads(MACRO_FILE.read_text(encoding="utf8"))
    except Exception:
        return {}


def _pct(x):
    return "n/a" if pd.isna(x) else f"{x:.1%}"


def _num(x, d=1):
    return "n/a" if pd.isna(x) else f"{x:,.{d}f}"


def next_value(current: float, old_default: float, new_default: float) -> tuple[float, bool]:
    """What a scenario box should hold now. If the user never edited it (it still equals the default it was drawn
    with) it follows the new default; otherwise their value is kept. Returns (value, user_edited)."""
    if abs(float(current) - float(old_default)) < 1e-9:
        return float(new_default), False
    return float(current), True


SCENARIO_SUFFIXES = ("_g", "_m", "_t", "_d", "_c", "_w", "_r", "_tg")


def _pin(label, value, key, step=0.5, lo=-50.0, hi=100.0, help=None):
    """Percent input stored as a fraction. It follows its default until the user edits it, then keeps their value
    (streamlit would otherwise keep the first value drawn and ignore a changed default, e.g. after a new beta)."""
    default = round(float(value) * 100, 2)
    dkey = key + "_default"
    note = None
    if key in st.session_state:
        old = st.session_state.get(dkey, default)
        cur, edited = next_value(st.session_state[key], old, default)
        st.session_state[key] = cur
        if edited and abs(default - old) > 1e-9:
            note = f"default is now {default:g}; you entered {cur:g}"
        kwargs = {}
    else:
        kwargs = {"value": default}
    st.session_state[dkey] = default
    out = st.number_input(label, min_value=float(lo), max_value=float(hi), step=float(step), key=key, help=help, **kwargs)
    if note:
        st.caption(note)
    return out / 100


def reset_scenarios(ticker: str) -> None:
    """Forget every edited scenario box so all of them return to their defaults."""
    for case in CASES:
        for suf in SCENARIO_SUFFIXES:
            for k in (f"{ticker}_{case}{suf}", f"{ticker}_{case}{suf}_default"):
                st.session_state.pop(k, None)
    st.session_state.pop(f"{ticker}_ronic", None)
    st.session_state.pop(f"{ticker}_ronic_default", None)


BLEND_COLOR, YOURS_COLOR = "#2E7D32", "#7B3FA0"


def football_figure(rows: list[dict], price: float, blended: dict | None = None, yours: float | None = None) -> go.Figure:
    rows = list(rows)
    colors = ["#4C78A8"] * len(rows)
    if blended and blended.get("low") is not None:
        rows = [{"method": "Blended fair-value range", "low": blended["low"], "high": blended["high"],
                 "basis": "Weighted blend of the DCF, own-history and peer ranges (see 'How the range is built')"}] + rows
        colors = [BLEND_COLOR] + colors
    rows, colors = rows[::-1], colors[::-1]
    fig = go.Figure()
    fig.add_bar(y=[r["method"] for r in rows], x=[r["high"] - r["low"] for r in rows],
                base=[r["low"] for r in rows], orientation="h", marker_color=colors,
                customdata=[[r["low"], r["high"], r["basis"]] for r in rows],
                hovertemplate="%{y}<br>%{customdata[0]:,.0f} to %{customdata[1]:,.0f}<br>%{customdata[2]}<extra></extra>")
    fig.add_vline(x=price, line_dash="dash", line_color="#E45756",
                  annotation_text=f"Price {price:,.0f}", annotation_position="top")
    if yours:
        fig.add_vline(x=yours, line_dash="dashdot", line_color=YOURS_COLOR,
                      annotation_text=f"Your number {yours:,.0f}", annotation_position="bottom")
    fig.update_layout(title="Football field: value per share by method", xaxis_title="Value per share (Rs)",
                      showlegend=False, height=120 + 55 * len(rows), margin=dict(l=10, r=10, t=60, b=40))
    return fig


DISCLAIMER = ("Educational exercise built from the assumptions above. It changes when they change. Not investment advice.")
VERDICT_COLOR = {"Undervalued": "green", "Fairly valued": "gray", "Overvalued": "red"}


def summary_blend(box, ticker: str, price: float, values: dict, rows: list[dict], yours: float | None, band: float,
                  needs_target: bool = False, out: dict | None = None) -> dict | None:
    """Fill the summary box at the top of the tab: blended range, verdict, optional rating. Returns the blend."""
    methods = v.methods_from_football(values, rows)
    with box:
        with st.expander("How the range is built"):
            st.caption("Each method gives a low, central and high value per share. The blend is their weighted average; "
                       "a method that is missing is left out and the weights of the others are scaled to add up to 100%.")
            wc = st.columns(3)
            weights = {k: wc[i].number_input(f"{v.METHOD_LABELS[k]} weight (%)", 0.0, 100.0, 100 * v.DEFAULT_BLEND_WEIGHTS[k],
                                             5.0, key=f"{ticker}_blend_{k}") / 100 for i, k in enumerate(v.DEFAULT_BLEND_WEIGHTS)}
            tbl = pd.DataFrame({v.METHOD_LABELS[k]: methods[k] for k in methods}).T.rename(
                columns={"low": "Low", "mid": "Central", "high": "High"}) if methods else pd.DataFrame()
            if len(tbl):
                st.dataframe(tbl.style.format("{:,.0f}"), width="stretch")
            miss = [v.METHOD_LABELS[k] for k in v.DEFAULT_BLEND_WEIGHTS if k not in methods]
            if miss:
                st.caption("Not available for this company, so left out: " + ", ".join(miss) + ".")
            st.caption("DCF: low = Bear, central = Base, high = Bull. Multiples: the P/E and EV/EBITDA ranges are averaged; "
                       "central = the middle of the averaged range.")
        blend = v.blended_fair_value(methods, weights)
        if out is not None:
            out["needs_target"] = needs_target
        if needs_target:
            st.info("Set a target margin first. This company is still scaling, so a verdict built on today's margin would "
                    "mislead; enter a target EBIT margin in section 3 (Scenario DCF).")
            return None
        if blend["mid"] is None:
            st.info("Not enough methods have data to build a fair-value range.")
            return None
        verdict = v.valuation_verdict(price, blend["low"], blend["mid"], blend["high"])
        if out is not None:
            out.update(blend=blend, verdict=verdict)
        line = (f"**{verdict['label']}** against this analysis: fair-value range Rs {blend['low']:,.0f} to Rs {blend['high']:,.0f}, "
                f"central value Rs {blend['mid']:,.0f} ({verdict['upside_to_mid']:+.1%} from Rs {price:,.0f}).")
        st.markdown(f"### :{VERDICT_COLOR[verdict['label']]}[{line}]")
        st.caption(DISCLAIMER)
        if st.checkbox("Show a research-note style rating", value=False, key=f"{ticker}_show_rating"):
            t1, t2 = st.columns(2)
            buy = t1.number_input("Buy at upside of at least (%)", 0.0, 100.0, 15.0, 1.0, key=f"{ticker}_buy_at") / 100
            sell = t2.number_input("Sell at downside of at least (%)", 0.0, 100.0, 15.0, 1.0, key=f"{ticker}_sell_at") / 100
            rating = v.rating_for(verdict["upside_to_mid"], buy, sell)
            if out is not None:
                out["rating"] = rating
            st.markdown(f"**Rating on this analysis: {rating}** (central value {verdict['upside_to_mid']:+.1%} from the price; "
                        f"Buy at +{buy:.0%} or more, Sell at -{sell:.0%} or less, otherwise Hold).")
            st.caption(DISCLAIMER)
    return blend


def render(df: pd.DataFrame, m: pd.DataFrame, info: dict, ticker: str, unit: str, source: str, SRC: str,
           default_price: float, default_shares: float, price_res, load_company, rf_reading=None,
           df_raw: pd.DataFrame | None = None, gold_text: str = "", quote=None, quote_fn=None,
           shares_source: str = "") -> None:
    OUT: dict = {}                       # what the Overview tab reads, so it shows exactly what this tab shows
    st.session_state["_val_outcome"] = OUT
    macro = _load_macro()
    if rf_reading is not None and rf_reading.status != "missing" and pd.notna(rf_reading.latest):
        # live (or saved) India 10-year yield from the macro board beats the hand-dated file
        macro["india_10y_gsec_yield"] = {
            "value": rf_reading.latest / 100,
            "as_of": rf_reading.latest_date.strftime("%Y-%m-%d"),
            "source": rf_reading.source + f" ({rf_reading.status})",
            "reading_note": rf_reading.note}
    box = st.container()              # the summary: filled in two steps, inputs now, verdict once the methods have run
    with box:
        st.subheader("Valuation summary")
        st.markdown(f"Price in Rs, shares in crore, statements in {unit}. Price and shares are prefilled from "
                    f"{source} where available. Every assumption below is editable and is a starting point, "
                    "not a forecast.")
        c1, c2, c3 = st.columns(3)
        # the key carries the fetched price, so a refreshed price replaces the old one in the box (it stays editable)
        price = c1.number_input("Current market price (Rs)", min_value=0.0, value=default_price, format="%.2f",
                                key=f"{ticker}_price_{default_price:.2f}")
        shares = c2.number_input("Shares outstanding (crore)" if unit == "Rs crore" else "Shares outstanding", min_value=0.0,
                                 value=default_shares, format="%.4f", key=f"{ticker}_shares_{default_shares:.4f}")
        c3.metric(f"Market cap ({unit})", f"{price * shares:,.0f}", help="Price x shares outstanding")
        if quote is not None and quote.price:
            c1.caption(fetch_mod.price_caption(quote))
        elif quote is not None:
            st.info("Live price not available right now: type the latest price from NSE (nseindia.com) to continue.")
        if shares_source:
            c2.caption(f"Shares from {shares_source}.")
        if quote is not None and hasattr(quote, "clear"):
            if c1.button("Refresh price", key=f"{ticker}_refresh",
                         help="Fetch the latest traded price again. Statements are not re-fetched."):
                quote.clear()
                st.rerun()
        y1, y2 = st.columns([2, 1])
        yours = y1.number_input("Your fair value per share (Rs), optional", min_value=0.0, value=None, format="%.2f",
                                key=f"{ticker}_your_fv", help="Leave empty to skip. Compared with the market price below.")
        band = y2.number_input("Fairly valued band (+/- %)", 0.0, 50.0, 10.0, 1.0, key=f"{ticker}_your_band") / 100
        if yours and price > 0:
            yv = v.your_number_verdict(price, yours, band)
            st.markdown(f"**{yv['label']}**: Rs {yours:,.0f} is {yv['upside']:+.1%} from the market price of Rs {price:,.0f} "
                        f"(within +/-{band:.0%} counts as about fair).")
    OUT.update(ticker=ticker, price=price, shares=shares, yours=yours, band=band)
    if not (price > 0 and shares > 0):
        st.info("Enter a price and share count to see multiples, the DCF and the football field.")
        return
    cat = banks.classify(ticker, info.get("sector"), info.get("industry"))
    is_bank = cat in ("bank", "nbfc")                       # lenders: valued on price to book against ROE
    is_insurer = cat == "insurer"
    if is_bank:
        st.info(f"This looks like a {'bank' if cat == 'bank' else 'non-bank lender (NBFC)'}. A free-cash-flow DCF is "
                "not meaningful for lenders, because debt is their raw material, so this tab values it on price to "
                "book against ROE instead.")
    elif is_insurer:
        st.info("This looks like an insurer. A cash-flow DCF does not suit insurers, and the usual measures (embedded "
                "value, value of new business, solvency) are not in free statements, so this tab shows multiples only.")
    elif cat in ("capital_markets", "other_financial"):
        st.info("This is a financial company that is not a bank, NBFC or insurer. A cash-flow DCF may still be a poor "
                "fit; read the multiples first.")
    ca0 = assumptions.for_company(ticker)
    if ca0["segment_notes"]:
        st.info(ca0["segment_notes"])
    if gold_text:
        st.caption(gold_text)
    if df_raw is None:
        df_raw = df                                     # `df` is already adjusted by the app; raw is for the cost of debt only
    last = df.iloc[-1]
    mm = ca0["minority_interest_market"]
    if mm:
        last = v.with_market_minority(last, mm["value"])
        st.caption(f"Minority interest is taken at market value, {mm['value']:,.0f} {unit} (as of {mm['as_of']}, {mm['source']}), "
                   "not the book figure, in the multiples, the equity bridge and every value per share below.")
    net_debt = (last["debt"] if pd.notna(last["debt"]) else 0.0) - (last["cash"] if pd.notna(last["cash"]) else 0.0)
    base_rev = last["revenue"]
    if pd.isna(base_rev) or base_rev <= 0:
        st.warning("Latest-year revenue is missing, so the scenario DCF cannot run.")
        return

    # ------------------------------------------------------------ discount rate
    st.subheader("1. Discount rate")
    rfm = macro.get("india_10y_gsec_yield", {})
    ca = assumptions.for_company(ticker)                      # per-company beta / ERP from data/company_assumptions.json
    beta_calc = price_res.meta.get("beta", np.nan) if price_res is not None else np.nan
    beta_info = float(beta_calc) if pd.notna(beta_calc) else None
    beta_default = ca["beta_override"] if ca["beta_override"] is not None else (beta_info if beta_info else 1.0)
    rf_gross = float(rfm.get("value", 0.07))
    try:
        erp_table = erp_mod.load_table()
        rf_used, spread = (erp_mod.adjusted_risk_free(rf_gross, erp_table)
                           if assumptions.risk_free_policy()["adjust_for_default_spread"] else (rf_gross, 0.0))
    except (FileNotFoundError, KeyError):
        erp_table, rf_used, spread = None, rf_gross, 0.0
    a, b, c, d = st.columns(4)
    # the risk-free rate is one figure for every company, so it is shown but locked
    rf = a.number_input("Risk-free (%), same for all companies", 0.0, 20.0, rf_used * 100, 0.05,
                        key=f"{ticker}_rf", disabled=True) / 100
    beta = b.number_input("Beta (this company)", 0.0, 3.0, float(beta_default), 0.05, key=f"{ticker}_beta")
    erp = c.number_input("Equity risk premium (%) (this company)", 0.0, 15.0, ca["erp"] * 100, 0.25,
                         key=f"{ticker}_erp") / 100
    ke = v.discount_rate(rf, beta, erp)
    OUT.update(ke=ke, beta=beta)
    d.metric("Cost of equity", _pct(ke), help="Risk-free + beta x equity risk premium")
    beta_basis = ("Beta: set in the company assumptions file" if ca["beta_override"] is not None else
                  (price_res.meta.get("beta_note", "Beta:").rstrip(".") + f"; result {_num(beta_info, 2)}, Blume-adjusted "
                   f"{_num(assumptions.adjusted_beta(beta_info), 2)}") if beta_info else
                  "Beta could not be calculated, so 1.0 is a placeholder: set one for this company")
    rf_text = (f"India 10-year yield {rf_gross:.2%} as of {rfm.get('as_of', 'n/a')} ({rfm.get('source', 'n/a')})"
               + (f". {rfm['reading_note']}" if rfm.get("reading_note") else "")
               + (f", less India's sovereign default spread {spread:.2%} (so it is not counted twice with the country "
                  f"risk premium in the ERP) = {rf_used:.2%}" if spread else ""))
    st.caption(f"Risk-free: {rf_text}. The same figure for every company. {beta_basis}. Yahoo's own beta field is "
               f"not used because it is often measured against a US index. ERP: {ca['erp_basis']}"
               + (f" ({ca['erp_source']})" if ca["erp_source"] else "")
               + ("." if is_bank or is_insurer else
                  ". Free cash flow to the firm is discounted at WACC below, not at the cost of equity alone, because "
                  "the cash flow belongs to lenders as well as shareholders; using the cost of equity would undervalue "
                  "companies with debt."))
    disc = ke                                           # lenders keep the cost of equity (P/B against ROE view)
    wacc_out = None
    if not (is_bank or is_insurer):
        tax_now = v.normalised_tax((df["tax"] / df["pretax_income"]).iloc[-1], df["pretax_income"].iloc[-1])
        debt_now = last["debt"] if pd.notna(last["debt"]) else 0.0
        # interest includes the interest on gold loans, so the cost of debt divides by total borrowings (unadjusted)
        raw_now = df_raw["debt"].iloc[-1]
        raw_prev = df_raw["debt"].iloc[-2] if len(df_raw) > 1 else None
        kd_raw = v.cost_of_debt(last["interest"], raw_now, raw_prev)
        kd_lo, kd_hi = rf, rf + 0.06
        kd_default = float(min(max(kd_raw, kd_lo), kd_hi)) if pd.notna(kd_raw) else float("nan")
        w1, w2, w3, w4 = st.columns(4)
        kd_in = w1.number_input("Pre-tax cost of debt (%)", 0.0, 30.0, 0.0 if pd.isna(kd_default) else kd_default * 100,
                                0.25, key=f"{ticker}_kd", help="Interest expense / average debt, shown and editable") / 100
        kd_used = kd_in if pd.notna(kd_default) or kd_in > 0 else float("nan")
        wacc_out = v.wacc(ke, kd_used, tax_now, price * shares, debt_now)
        w2.metric("After-tax cost of debt", _pct(wacc_out["kd_after_tax"]))
        w3.metric("Weights: equity / debt", f"{wacc_out['we']:.0%} / {wacc_out['wd']:.0%}")
        w4.metric("WACC (discount rate)", _pct(wacc_out["wacc"]), help="E/(D+E) x cost of equity + D/(D+E) x after-tax cost of debt")
        disc = wacc_out["wacc"]
        OUT["wacc"] = disc
        clamp_txt = ""
        if pd.notna(kd_raw) and abs(kd_default - kd_raw) > 1e-12:
            clamp_txt = (f" The raw cost of debt was {kd_raw:.2%}; it is held between the risk-free rate and the risk-free "
                         f"rate + 6 points ({kd_lo:.2%} to {kd_hi:.2%}), so the default is {kd_default:.2%}.")
        extra = (clamp_txt + (" " + wacc_out["note"] if wacc_out["note"] else "")
                 + " The Bear, Base and Bull cases all start from this WACC; lenders are not valued this way.")
        st.caption(v.wacc_caption(unit, price * shares, debt_now,
                                  last["interest"], source, df.index[-2] if len(df) > 1 else None, df.index[-1], tax_now, extra))
    if ca["mix"] is not None:
        with st.expander("How this company's equity risk premium is built"):
            parts = pd.DataFrame(ca["mix"]["parts"]).rename(columns={"label": "Region", "share": "Revenue share",
                                                                      "total_erp": "Total ERP", "crp": "Country risk premium"})
            st.dataframe(parts[["Region", "Revenue share", "Total ERP", "Country risk premium"]].set_index("Region")
                         .style.format({"Revenue share": "{:.2%}", "Total ERP": "{:.2%}", "Country risk premium": "{:.2%}"}),
                         width="stretch")
            st.markdown(f"Blended ERP = sum of (revenue share x total ERP) = **{ca['mix']['erp']:.2%}**, of which the "
                        f"mature-market premium is {ca['mix']['mature']:.2%}. {ca['rationale']}")
            st.caption(f"Revenue mix: {ca['erp_source']}. {ca['mix']['note']} The ERP field above starts from this "
                       "value and you can overwrite it.")
    elif ca["erp_basis"] == "market default":
        st.info("The equity risk premium here is the market default, not specific to this company. To calculate one, add "
                f"{ticker}'s revenue by region from its annual report to data/erp/revenue_mix.json (see "
                "scripts/write_revenue_mix.py), or set one by hand in data/company_assumptions.json with a rationale.")

    # --------------------------------------------------------------- multiples
    st.subheader("2. Multiples: now, own history, peers")
    mu = v.multiples(price, shares, df)
    OUT.update(mu=mu, is_lender=bool(is_bank or is_insurer))
    prices = price_res.meta["fy"] if price_res is not None and price_res.data is not None else None
    hist = (v.historical_multiples(df, prices, price_res.meta.get("split_factor"))
            if prices is not None else pd.DataFrame(columns=v.MULTIPLE_KEYS))
    pe_default = peers_mod.load(ticker, industry=info.get("industry"))
    peers_txt = st.text_input("Peer tickers for multiples (comma separated)", peers_mod.default_text(ticker, industry=info.get("industry")),
                              key=f"{ticker}_peers",
                              help="Example: WIPRO.NS, TECHM.NS. Peers' multiples use their latest statements and price. "
                                   "Defaults come from data/peers.json; edit freely.")
    if pe_default["peers"]:
        with st.expander("Why these peers"):
            for x in pe_default["peers"]:
                st.write(f"- **{x['ticker']}**: {x['reason']}")
            st.caption(("Peers from industry list. " if pe_default["source"] == "industry list" else "")
                       + (pe_default["note"] + " " if pe_default["note"] else "") + "A starting list chosen by Claude "
                       "and not checked by the owner; every ticker was tested for statements on 2026-12-03.")
    peers_df, peer_warns, peer_notes = peers_mod.peer_multiples(
        [x.strip().upper() for x in peers_txt.split(",") if x.strip()], load_company, quote_fn)
    for w_ in peer_warns:
        st.warning(w_)
    if peer_notes:
        st.caption("Peers from saved snapshots, with the price on that date: " + "; ".join(peer_notes) + ".")
    tbl = {}
    for k in v.MULTIPLE_KEYS:
        row = {"Now": mu[k]}
        if k in hist.columns and hist[k].notna().any():
            row.update({"Own median": hist[k].median(), "Own low": hist[k].min(), "Own high": hist[k].max(),
                        "Years": int(hist[k].notna().sum())})
        if peers_df is not None:
            row["Peer median"] = peers_df[k].median()
        tbl[v.MULTIPLE_LABELS[k]] = row
    st.dataframe(pd.DataFrame(tbl).T.style.format("{:,.2f}", na_rep="n/a"), width="stretch")
    pr_src = price_res.source if price_res is not None else "none"
    st.caption(f"{SRC} Prices: {pr_src}, as of {price_res.as_of if price_res is not None else 'n/a'}; "
               "historical multiples use the price at each fiscal year end (split-adjusted) and that year's "
               "share count. Only years with both are shown. "
               + (price_res.meta.get("note", "") if price_res is not None else ""))
    if is_insurer:
        st.write(f"EPS {_num(mu['eps'], 2)} | Market cap {_num(mu['market_cap'], 0)} {unit}")
        st.caption("No intrinsic-value model is built for insurers. Compare P/B and P/E with the insurer's own history "
                   "and peers, and read its embedded value and solvency disclosures.")
        return
    if is_bank:
        st.write(f"EPS {_num(mu['eps'], 2)} | Market cap {_num(mu['market_cap'], 0)} {unit}")
        from . import banks_ui
        banks_ui.render_valuation(df, info, ticker, unit, SRC, ke, mu, hist, price, shares, price_res,
                                  label="Bank" if cat == "bank" else "NBFC")
        return
    fy_cap = metrics.fcf_yield(m["fcf"].iloc[-1], mu["market_cap"])
    st.write(f"EPS {_num(mu['eps'], 2)} | FCF yield {_pct(fy_cap)} | Market cap {_num(mu['market_cap'], 0)} {unit}")

    # ------------------------------------------------------------ scenario DCF
    st.subheader("3. Scenario DCF: bear, base, bull and management-guided")
    defaults = v.starting_scenarios(df, m, disc, 0.04)
    n_rev = int(df["revenue"].notna().sum())
    st.caption("Starting points come from fixed rules on the company's own history (see the Data tab): base = "
               "historical revenue CAGR (held between 0% and 20%) and latest EBIT margin; bear and bull = base growth "
               "minus or plus a spread of half the base growth (at least 3 points), with a margin 2 points lower or higher. "
               "The discount rate and terminal growth are the same in every case, so a case differs only in the business; "
               "see the lever table below for what each driver does alone. Overwrite them with your view."
               + (f" Short history ({n_rev} years): base growth is pulled toward long-run growth. Load a 10-year history "
                  "(see the README, data/history) to rely on the company's own record." if n_rev < 7 else ""))
    if st.button("Reset all scenarios to defaults", key=f"{ticker}_reset"):
        reset_scenarios(ticker)
        st.rerun()
    years = st.slider("Stage 1 length (years)", 3, 15, 10, key=f"{ticker}_years")
    fade = st.slider("Fade to terminal growth over the last N years", 0, years, min(5, years), key=f"{ticker}_fade",
                     help="Growth stays at the stage-1 rate, then falls in a straight line to terminal growth by the last "
                          "year, instead of dropping off a cliff. Applied to every case.")
    scaling = metrics.is_scaling_company(df, m)
    peer_list = [x.strip().upper() for x in peers_txt.split(",") if x.strip() and x.strip().upper() != ticker.upper()]
    tgt_default, tgt_peers = (None, [])
    if scaling:
        hist_g_now = metrics.cagr(df["revenue"])
        latest_margin = m["ebit_margin"].dropna().iloc[-1] if m["ebit_margin"].notna().any() else float("nan")
        st.warning(f"This company is still scaling (EBIT margin {_pct(latest_margin)}, revenue growth {_pct(hist_g_now)} a year). "
                   "Valuing it on today's margin will look very low. Set a target margin and how long it takes to get there.")
        tgt_default, tgt_peers = peers_mod.target_margin_from_peers(peers_mod.peer_ebit_margins(peer_list, load_company))
        if tgt_default is not None:
            st.caption(f"Default target EBIT margin {_pct(tgt_default)}: the median of the latest EBIT margins of "
                       f"{', '.join(tgt_peers)} (peers with a positive margin). Bear is 2 points lower and Bull 2 points higher.")
        else:
            st.info("No peer with a positive EBIT margin is available, so no target margin is filled in. Enter one for each "
                    "case, or the summary at the top will not give a verdict.")
    hist_cagr_all = metrics.cagr(df["revenue"])
    if pd.notna(hist_cagr_all) and hist_cagr_all > 0.20:
        st.caption(f"Growth: history is {hist_cagr_all:.1%} a year; the default is capped at 20%. Set your own.")
    eff_now = (df["tax"] / df["pretax_income"]).iloc[-1]
    tax_used, tax_why = v.tax_choice(eff_now, df["pretax_income"].iloc[-1])
    st.caption(f"Tax rate in the cases: {tax_used:.2%}, because {tax_why}. India's new-regime corporate rate is 25.17% "
               "(22% + 10% surcharge + 4% cess).")
    cols = st.columns(4)
    scs = {}
    for col, case in zip(cols, CASES):
        d0 = defaults[case]
        with col:
            st.markdown(f"**{case}**")
            k = f"{ticker}_{case}"
            tm = my = None
            if scaling:
                td = None if tgt_default is None else round(100 * (tgt_default + {"Bear": -0.02, "Bull": 0.02}.get(case, 0.0)), 2)
                td = None if td is None else max(td, 0.0)
                tm_in = st.number_input("Target EBIT margin (%)", min_value=-20.0, max_value=80.0, value=td, step=0.5,
                                        key=f"{k}_tm_{td}", help="The margin the company is assumed to reach, in a straight "
                                        "line from today's margin, then held.")
                tm = None if tm_in is None else tm_in / 100
                my = int(st.number_input("Years to reach it", min_value=1, max_value=15, value=5, step=1, key=f"{k}_my"))
            scs[case] = v.Scenario(
                case,
                growth=_pin("Revenue growth (%)", d0.growth, k + "_g", 0.5, -20, 40),
                ebit_margin=_pin("EBIT margin (%)", d0.ebit_margin, k + "_m", 0.5, -20, 80),
                tax=_pin("Tax rate (%)", d0.tax, k + "_t", 0.5, 0, 45),
                dep_pct=_pin("Depreciation (% rev)", d0.dep_pct, k + "_d", 0.25, 0, 30),
                capex_pct=_pin("Capex (% rev)", d0.capex_pct, k + "_c", 0.25, 0, 40),
                nwc_pct=_pin("Working capital (% of extra rev)", d0.nwc_pct, k + "_w", 1.0, -20, 80),
                discount=_pin("Discount rate (%)", d0.discount, k + "_r", 0.25, 1, 30),
                terminal_growth=_pin("Terminal growth (%)", d0.terminal_growth, k + "_tg", 0.25, 0, 8),
                years=years, fade_years=fade, target_margin=tm, margin_years=(my or 0) if tm is not None else 0)
    roic_last = m["roic"].dropna().iloc[-1] if "roic" in m and m["roic"].notna().any() else float("nan")
    ronic_default = float(min(max(roic_last, disc), 0.30)) if pd.notna(roic_last) else float(disc)
    ronic = _pin("Return on new capital in perpetuity (%)", ronic_default, f"{ticker}_ronic", 0.5, 1, 60,
                 help="Shared by all cases. Terminal reinvestment = terminal growth / this return.")
    st.caption("Terminal value ties reinvestment to growth: reinvestment rate = terminal growth / return on new capital. "
               "Setting it equal to the discount rate means growth adds no value, the usual conservative check. "
               f"Default: latest ROIC ({_pct(roic_last)}), held between the discount rate and 30%.")
    scs = {k: replace(sc_, ronic=ronic) for k, sc_ in scs.items()}
    OUT.update(scs=scs, base_rev=base_rev, scaling=scaling)
    guide_src = st.text_input("Source for the management-guided case (link, document, date, quote)", "",
                              key=f"{ticker}_guide_src",
                              help="Paste where the guidance came from. The guidance tracker (Phase 4) will fill this automatically.")
    if not guide_src.strip():
        st.caption("Management-guided case: no source entered yet. It starts as a copy of the base case. "
                   "Enter the company's stated growth, margin and capex above and cite where they said it.")

    results, values = {}, {}
    for case, sc in scs.items():
        try:
            out = v.scenario_value(base_rev, sc, net_debt, shares, last)
            results[case] = out
            values[case] = out["per_share"]
        except ValueError as e:
            st.error(f"{case}: {e}")
    OUT.update(values=values, results=results)
    if results:
        summ = pd.DataFrame({case: {"Value per share (Rs)": r["per_share"],
                                    "vs price": r["per_share"] / price - 1,
                                    "Enterprise value": r["ev"],
                                    "Terminal value share of EV": r["terminal_share"],
                                    "Terminal reinvestment rate": r["terminal_reinvestment"]}
                             for case, r in results.items()})
        st.dataframe(summ.style.format({c: "{:,.1f}" for c in summ.columns}, na_rep="n/a")
                     .format("{:+.0%}", subset=pd.IndexSlice["vs price", :])
                     .format("{:.0%}", subset=pd.IndexSlice["Terminal value share of EV", :])
                     .format("{:.1%}", subset=pd.IndexSlice["Terminal reinvestment rate", :], na_rep="n/a"), width="stretch")
        if "Base" in results and v.needs_sanity_box(results["Base"]["per_share"], price):
            sanity_box(results["Base"]["per_share"], price, base_rev, scs["Base"], net_debt, shares, last, mu, hist, years)
        if "Base" in results:
            st.markdown("**Which assumption matters most** (Base case, one lever at a time)")
            lv = v.lever_table(base_rev, scs["Base"], net_debt, shares, last)
            OUT["lever"] = lv
            st.plotly_chart(tornado_figure(lv, results["Base"]["per_share"], price), width="stretch")
            st.caption("Each driver moves alone: revenue growth by 3 points, EBIT margin by 2 points, discount rate by 1 point "
                       "(a higher rate gives the low end) and terminal growth by 0.5 point (not below 0%). All other "
                       "inputs stay at the base case. A long bar means the value is sensitive to that assumption, so it is "
                       "the one to examine first. Not a forecast.")
        high_tv = [c for c, r in results.items() if r["terminal_share"] > 0.75]
        if high_tv:
            st.warning("More than 75% of the value sits in the terminal value for: " + ", ".join(high_tv) +
                       ". Small changes in discount rate or terminal growth will swing these a lot.")
        st.caption(f"Base year revenue {_num(base_rev, 0)} {unit}, net debt {_num(net_debt, 0)} {unit} "
                   f"(latest year, {source}). Free cash flow = NOPAT + depreciation - capex - change in working capital.")
        if "Base" in results:
            br = v.equity_bridge(results["Base"]["ev"], last)
            labels = {k: lab for k, lab, _ in v.BRIDGE_ITEMS}
            btab = pd.DataFrame([{"Step": "Enterprise value (Base case DCF)", f"Amount ({unit})": results["Base"]["ev"]}]
                                + [{"Step": ("less: " if r["amount"] < 0 else "plus: ") + r["item"], f"Amount ({unit})": r["amount"]}
                                   for r in br["items"]]
                                + [{"Step": "= Equity value", f"Amount ({unit})": br["equity_value"]}]).set_index("Step")
            st.markdown("From enterprise value to equity value (Base case)")
            st.dataframe(btab.style.format("{:,.0f}"), width="stretch")
            miss = [labels[k] for k in br["missing"]]
            st.caption("Check against the annual report's investments note: Yahoo's split between treasury and strategic "
                       "investments can be rough.")
            st.caption(f"Balance-sheet items from {source}, fiscal year {df.index[-1]}. Total debt from Yahoo already "
                       "includes lease liabilities, so leases are not deducted again. Long-term treasury investments are Yahoo's "
                       "'Investmentin Financial Assets' row (held-to-maturity and available-for-sale securities). "
                       + (f"Not available, counted as 0: {', '.join(miss)}." if miss else "All bridge items were available."))
        pick = st.selectbox("Sensitivity grid for", list(results), index=1, key=f"{ticker}_pick")
        sc = scs[pick]
        rates = [sc.discount + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
        tgs = [max(sc.terminal_growth - 0.01, 0), sc.terminal_growth, sc.terminal_growth + 0.01]
        grid = v.scenario_grid(base_rev, sc, net_debt, shares, rates, tgs, last)
        st.markdown("Value per share: discount rate (rows) x terminal growth (columns)")
        st.dataframe(grid.style.format("{:,.1f}", na_rep="n/a"), width="stretch")
        with st.expander("Projected cash flows for " + pick):
            fl = results[pick]["flows"][["revenue", "nopat", "fcff"]]
            st.dataframe(fl.style.format("{:,.0f}"), width="stretch")

    # ------------------------------------------------------------- reverse view
    st.subheader("4. What does the price assume?")
    if "Base" in scs:
        g_imp = v.implied_growth(price, base_rev, scs["Base"], net_debt, shares, bridge=last)
        OUT["implied_growth"] = None if pd.isna(g_imp) else float(g_imp)
        hist_g = metrics.cagr(df["revenue"])
        if pd.isna(g_imp):
            st.write("No revenue growth between -20% and 60% a year reaches the current price with the base-case "
                     "margin, capex and discount rate. Either those drivers or the price need a closer look.")
        else:
            st.write(f"With the base-case margin ({_pct(scs['Base'].ebit_margin)}), capex and discount rate "
                     f"({_pct(scs['Base'].discount)}), the price of {price:,.2f} needs stage-1 revenue growth (before the fade) of about "
                     f"**{_pct(g_imp)} a year for {years} years**. History: {_pct(hist_g)} a year over "
                     f"{len(df)} years of data. Possible meaning: the market expects "
                     f"{'faster' if g_imp > (hist_g if pd.notna(hist_g) else 0) else 'slower'} growth than the past, "
                     "or a different margin or discount rate than assumed here. Check which.")

    # ---------------------------------------------------------------- football
    st.subheader("5. Football field")
    rows = v.football_rows(
        values, grid_for_guided(scs, base_rev, net_debt, shares, guide_src, last), last, shares,
        hist if len(hist) else None, peers_df,
        price_res.meta.get("low_52w", np.nan) if price_res is not None else np.nan,
        price_res.meta.get("high_52w", np.nan) if price_res is not None else np.nan)
    blend = summary_blend(box, ticker, price, values, rows, yours, band, needs_target=scaling and scs['Base'].target_margin is None, out=OUT) if rows else None
    if rows:
        st.plotly_chart(football_figure(rows, price, blend, yours), width="stretch")
        st.caption(f"{SRC} Prices: {pr_src}. Each bar is a range, not a target. Hover for how each range is built. "
                   "Where bars disagree, the assumptions behind them are what to investigate. "
                   "The blended bar and the verdict at the top follow these ranges. Analysis for study only, not investment advice.")
    else:
        st.info("Not enough data to draw the football field.")


def tornado_figure(lv: pd.DataFrame, base: float, price: float) -> go.Figure:
    """Horizontal bars from each lever's low value to its high value, with a line at the base value."""
    lv = lv.dropna(subset=["low", "high"])[::-1]                        # largest swing on top
    fig = go.Figure()
    fig.add_bar(y=list(lv.index), x=(lv["high"] - lv["low"]).tolist(), base=lv["low"].tolist(), orientation="h",
                marker_color="#4C78A8", customdata=lv[["low", "high"]].values,
                hovertemplate="%{y}<br>%{customdata[0]:,.0f} to %{customdata[1]:,.0f}<extra></extra>")
    fig.add_vline(x=base, line_color="#222222", annotation_text=f"Base {base:,.0f}", annotation_position="top")
    fig.add_vline(x=price, line_dash="dash", line_color="#E45756", annotation_text=f"Price {price:,.0f}",
                  annotation_position="bottom")
    fig.update_layout(title="Value per share when one driver moves, others at base", xaxis_title="Value per share (Rs)",
                      showlegend=False, height=120 + 50 * max(len(lv), 1), margin=dict(l=10, r=10, t=60, b=40))
    return fig


def sanity_box(value, price, base_rev, sc, net_debt, shares, last, mu, hist, years) -> None:
    """Shown when the base case is far from the price: what the price implies, in four plain checks."""
    gap = value / price - 1
    with st.container(border=True):
        st.markdown(f"**The base case is {abs(gap):.0%} {'above' if gap > 0 else 'below'} the price: what does the price imply?**")
        pe_own = hist["pe"].median() if "pe" in hist.columns and hist["pe"].notna().any() else float("nan")
        implied = (f"{mu['pe']:,.1f}x on the latest earnings" if pd.notna(mu["pe"])
                   else "not available (no positive latest earnings)")
        own = (f"the company's own median P/E over its history is {pe_own:,.1f}x" if pd.notna(pe_own)
               else "own-history P/E not available (no year-end prices)")
        st.write(f"- **P/E the price implies:** {implied}; {own}.")
        g_imp = v.implied_growth(price, base_rev, sc, net_debt, shares, bridge=last)
        if pd.notna(g_imp):
            st.write(f"- **Growth the price needs:** about {_pct(g_imp)} a year for {years} years (before the fade), "
                     f"against {_pct(sc.growth)} in the base case, with the other base-case drivers unchanged.")
        else:
            st.write("- **Growth the price needs:** no revenue growth between -20% and 60% reaches the price: "
                     + v.growth_cannot_help_note(sc) + ".")
        r_imp = v.implied_discount_rate(price, base_rev, sc, net_debt, shares, bridge=last)
        if pd.notna(r_imp):
            st.write(f"- **Discount rate the price implies:** about {_pct(r_imp)}, against {_pct(sc.discount)} in the base case, "
                     "with every other driver unchanged.")
        else:
            st.write("- **Discount rate the price implies:** no rate between 4% and 30% reaches the price with the other "
                     "base-case drivers unchanged.")
        st.write("Possible meaning: the market expects higher growth, higher margins or a longer period of high returns "
                 "than this base case, or uses a lower discount rate. Check which assumption is furthest from what the "
                 "market implies. This is not a sign that the stock is mispriced.")


def grid_for_guided(scs, base_rev, net_debt, shares, guide_src, last=None):
    """Management-guided bar only appears once a source is cited; no source, no bar."""
    if not (guide_src or "").strip() or "Management-guided" not in scs:
        return None
    sc = scs["Management-guided"]
    rates = [sc.discount + d for d in (-0.01, 0, 0.01)]
    tgs = [max(sc.terminal_growth - 0.005, 0), sc.terminal_growth, sc.terminal_growth + 0.005]
    return v.scenario_grid(base_rev, sc, net_debt, shares, rates, tgs, last)
