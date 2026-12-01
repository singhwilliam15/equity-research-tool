"""Streamlit rendering for the Bank view tab and the bank valuation. Logic lives in er.banks."""
from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from . import banks, valuation as v

TONE = {"good": "Usually good", "bad": "Usually a concern", "depends": "Depends"}


def _pct(x, d=1):
    return "n/a" if pd.isna(x) else f"{x:.{d}%}"


def render(df: pd.DataFrame, info: dict, ticker: str, unit: str, SRC: str, reported: pd.DataFrame | None) -> None:
    d = banks.derive(df)
    breaks = banks.break_years(d)
    st.caption(SRC)
    if breaks:
        st.warning(f"Assets grew by more than {banks.BREAK_GROWTH:.0%} in fiscal {', '.join(map(str, breaks))}, which "
                   "usually means a merger or another structural break (HDFC Bank merged with HDFC Ltd in July 2023). "
                   "Growth rates and average-balance ratios across that year compare different businesses, so the "
                   "trends below start after it.")
    st.info("Yahoo's statements do not carry deposits, provisions or interest-earning assets, so margin and cost "
            "figures here are labelled proxies. Asset quality, CASA, capital and credit cost are shown only where "
            "they have been saved from the bank's own disclosures, with a source and date.")

    # ------------------------------------------------------------ earnings engine
    st.subheader("1. Earnings engine")
    inc = pd.DataFrame({"Net interest income": d["nii"], "Non-interest income": d["non_interest_income"]})
    fig = go.Figure()
    for col in inc.columns:
        fig.add_bar(x=inc.index, y=inc[col], name=col)
    fig.update_layout(barmode="stack", title=f"Where revenue comes from ({unit})", xaxis=dict(type="category"))
    st.plotly_chart(fig, width="stretch")
    t = d[["nii_growth", "nim_proxy", "yield_proxy", "cost_of_funds_proxy", "fee_share", "cost_to_income_proxy"]].rename(columns={
        "nii_growth": "NII growth", "nim_proxy": "NIM proxy", "yield_proxy": "Yield proxy",
        "cost_of_funds_proxy": "Cost of funds proxy", "fee_share": "Non-interest share of revenue",
        "cost_to_income_proxy": "Cost to income (proxy)"})
    st.dataframe(t.style.format("{:.2%}", na_rep="n/a"), width="stretch")
    st.caption("NIM proxy = net interest income / average (net loans + investments). Reported NIM uses interest-earning "
               "assets, so it differs. Yield proxy = interest income / the same base. Cost of funds proxy = interest "
               "expense / average total liabilities (includes non-interest-bearing items). Cost to income proxy = "
               "Yahoo's operating-expense line / total revenue; the bank's own definition may differ. "
               "Non-interest income = total revenue less net interest income.")

    # ---------------------------------------------------------- returns and balance
    st.subheader("2. Returns and balance sheet")
    r = d[["roa", "roe", "equity_multiplier", "loan_growth", "asset_growth", "loans_to_assets",
           "investments_to_assets", "borrowings_to_liabilities"]].rename(columns={
        "roa": "ROA", "roe": "ROE", "equity_multiplier": "Assets / equity (x)", "loan_growth": "Loan growth",
        "asset_growth": "Asset growth", "loans_to_assets": "Loans / assets", "investments_to_assets": "Investments / assets",
        "borrowings_to_liabilities": "Borrowings / liabilities"})
    st.dataframe(r.style.format({c: "{:.2%}" for c in r.columns if c != "Assets / equity (x)"} |
                                {"Assets / equity (x)": "{:.2f}"}, na_rep="n/a"), width="stretch")
    fig = px.line(d[["roa", "roe"]].rename(columns={"roa": "ROA", "roe": "ROE"}), markers=True, title="ROA and ROE")
    fig.update_layout(yaxis_tickformat=".1%", xaxis=dict(type="category"), legend_title="")
    st.plotly_chart(fig, width="stretch")
    rep_roe, rep_roa = banks.latest_reported(reported, "roe_pct"), banks.latest_reported(reported, "roa_pct")
    der_roe = d["roe"].dropna().iloc[-1] if d["roe"].notna().any() else np.nan
    if pd.notna(rep_roe) and pd.notna(der_roe):
        gap = rep_roe - der_roe
        (st.warning if abs(gap) > 0.02 else st.info)(
            f"Reported ROE is {rep_roe:.1%} against {der_roe:.1%} derived here from Yahoo's statements"
            + (f"; reported ROA {rep_roa:.1%} against {d['roa'].dropna().iloc[-1]:.1%} derived" if pd.notna(rep_roa) else "")
            + ". Yahoo's net income and equity can differ from the bank's own figures (basis, consolidation, items "
              "counted as equity), so prefer the reported numbers for judgement and treat the derived trend as direction only.")
    st.caption("ROA and ROE use average balances and Yahoo's net income and equity. A bank's published ROE can differ "
               "(standalone vs consolidated, different equity definitions). ROE is roughly ROA x assets / equity.")

    # --------------------------------------------------------- reported disclosures
    st.subheader("3. Asset quality and capital, as reported by the bank")
    if reported is None or reported.empty:
        st.info("No saved disclosures for this bank. Add rows from its quarterly results to "
                f"data/snapshots/banks/{ticker}.csv (columns: {', '.join(banks.REPORTED_COLUMNS)}). Each row needs a "
                "source link and date.")
    else:
        cols = [c for c in banks.REPORTED_LABELS if reported[c].notna().any()]
        show = reported.groupby("period_end").first()[cols].rename(columns=banks.REPORTED_LABELS)   # merge rows of one period
        show.index = show.index.strftime("%b %Y")
        st.dataframe(show.style.format("{:.2f}%", na_rep="n/a"), width="stretch")
        g = reported.dropna(subset=["gnpa_pct"])
        if len(g) >= 2:
            fig = px.line(g, x="period_end", y=["gnpa_pct"] + (["nnpa_pct"] if g["nnpa_pct"].notna().any() else []),
                          markers=True, title="Gross and net NPA ratios (%)")
            fig.update_layout(legend_title="", xaxis_title="", yaxis_title="% of advances")
            st.plotly_chart(fig, width="stretch")
        missing = [lab for c, lab in banks.REPORTED_LABELS.items() if not reported[c].notna().any()]
        if missing:
            st.caption("Not recorded yet (check the bank's results press release and investor presentation, then add "
                       "a sourced row): " + ", ".join(missing) + ".")
        n_primary = int(reported["basis"].isin(["stated in bank filing", "calculated from bank filing"]).sum())
        st.caption(f"{n_primary} of {len(reported)} saved figures come from the bank's own filings (stated, or "
                   "calculated from amounts it states); the rest are secondary press coverage and are marked.")
        with st.expander("Where each figure comes from"):
            for _, row in reported.iterrows():
                vals = ", ".join(f"{lab} {row[c]:g}%" for c, lab in banks.REPORTED_LABELS.items() if pd.notna(row[c]))
                st.markdown(f"**{row['period_end']:%b %Y}: {vals}**  \n"
                            f"Basis: {row['basis']}. {row['source']} ([link]({row['source_url']})), dated {row['as_of']}"
                            + (f", PDF page {row['page']}" if pd.notna(row["page"]) else "") + ".")
                if isinstance(row["calc"], str) and row["calc"]:
                    st.caption(f"Calculation: {row['calc']}.")
                if isinstance(row["quote"], str) and row["quote"]:
                    st.caption(f"Quote: \"{row['quote'][:420]}\"")
                if isinstance(row["note"], str) and row["note"]:
                    st.caption(row["note"])

    # ----------------------------------------------------------- interpretation
    st.subheader("4. What it may mean")
    items = banks.interpret_bank(d, reported, lookback=3)
    if not items:
        st.info("Not enough data after the structural break to describe trends.")
    for it in items:
        arrow = {"up": "rose", "down": "fell", "flat": "stable / one reading"}[it["direction"]]
        with st.expander(f"{it['label']} {arrow}: {it['move']}  |  {TONE[it['tone']]}"):
            st.markdown(f"**Possible meaning:** {it['meaning']}")
            st.markdown(f"**Check:** {it['check']}")
    st.caption("Hypotheses, not verdicts. Compare with other banks before drawing any conclusion.")


def render_valuation(df: pd.DataFrame, info: dict, ticker: str, unit: str, SRC: str, ke: float, mu: dict,
                     hist: pd.DataFrame, price: float, shares: float, price_res) -> None:
    """Price to book against ROE, in place of a free-cash-flow DCF."""
    from .valuation_ui import football_figure
    d = banks.derive(df)
    last = df.iloc[-1]
    book_ps = last["equity"] / shares if shares else np.nan
    st.subheader("3. Bank valuation: price to book against ROE")
    c = st.columns(4)
    c[0].metric("Book value per share", "n/a" if pd.isna(book_ps) else f"{book_ps:,.1f}")
    c[1].metric("P/B now", "n/a" if pd.isna(mu["price_to_book"]) else f"{mu['price_to_book']:.2f}")
    c[2].metric("P/E now", "n/a" if pd.isna(mu["pe"]) else f"{mu['pe']:.1f}")
    c[3].metric("ROE (derived, latest)", _pct(d["roe"].iloc[-1]))
    st.caption("A bank's value comes mostly from the return it earns on equity. Justified P/B = (ROE - g) / (cost of "
               "equity - g): the higher the sustainable ROE relative to the cost of equity, the more book value is worth.")
    reported = banks.load_reported(ticker)
    start = banks.starting_roe_cases(d, reported)
    rep_roe = banks.latest_reported(reported, "roe_pct")
    st.caption("Base ROE starts from the bank's " + (f"reported ROE ({rep_roe:.2%})" if pd.notna(rep_roe)
                                                     else "own latest derived ROE (no reported ROE saved)") + ".")
    g = st.number_input("Long-run growth, g (%)", 0.0, 10.0, 5.0, 0.25, key=f"{ticker}_bank_g") / 100
    coe = st.number_input("Cost of equity (%)", 5.0, 25.0, round(ke * 100, 2), 0.25, key=f"{ticker}_bank_coe",
                          help="Defaults to the cost of equity built in section 1.") / 100
    cols = st.columns(3)
    roes = {case: cols[i].number_input(f"{case} sustainable ROE (%)", 0.0, 40.0, round(start[case] * 100, 2), 0.5,
                                       key=f"{ticker}_bank_roe_{case}") / 100
            for i, case in enumerate(("Bear", "Base", "Bull"))}
    st.caption("Starting ROEs come from the bank's own latest derived ROE (base) and -/+ 2 points (bear/bull). "
               "Overwrite them with the ROE you think is sustainable, for instance the bank's reported ROE.")
    if coe <= g:
        st.error("Cost of equity must be higher than long-run growth.")
        return
    rows, values = [], {}
    for case, roe in roes.items():
        pb = banks.justified_pb(roe, coe, g)
        val = banks.bank_value_per_share(roe, coe, g, last["equity"], shares)
        values[case] = val
        rows.append({"Case": case, "ROE": roe, "Justified P/B": pb, "Value per share": val,
                     "vs price": val / price - 1 if pd.notna(val) and price else np.nan})
    tbl = pd.DataFrame(rows).set_index("Case")
    st.dataframe(tbl.style.format({"ROE": "{:.1%}", "Justified P/B": "{:.2f}", "Value per share": "{:,.1f}",
                                   "vs price": "{:+.0%}"}, na_rep="n/a"), width="stretch")
    if pd.notna(mu["price_to_book"]):
        imp = banks.implied_roe(mu["price_to_book"], coe, g)
        ref = rep_roe if pd.notna(rep_roe) else d["roe"].iloc[-1]
        ref_label = "reported ROE" if pd.notna(rep_roe) else "latest derived ROE"
        st.write(f"**What the price assumes:** at P/B {mu['price_to_book']:.2f}, cost of equity {coe:.1%} and growth {g:.1%}, "
                 f"the price needs a sustainable ROE of about **{imp:.1%}**. The bank's {ref_label} is {_pct(ref)}. "
                 f"Possible meaning: the market is {'paying for returns above' if imp > ref else 'pricing in returns at or below'} "
                 "that level, or it is using a lower cost of equity than the one entered here. Check which.")
    # sensitivity: ROE (rows) x cost of equity (columns), for the base case
    coes = [coe - 0.02, coe - 0.01, coe, coe + 0.01, coe + 0.02]
    grid = pd.DataFrame({f"{x:.1%}": [banks.bank_value_per_share(r, x, g, last["equity"], shares)
                                      for r in [roes["Base"] - 0.02, roes["Base"] - 0.01, roes["Base"],
                                                roes["Base"] + 0.01, roes["Base"] + 0.02]] for x in coes},
                        index=[f"{r:.1%}" for r in [roes["Base"] - 0.02, roes["Base"] - 0.01, roes["Base"],
                                                    roes["Base"] + 0.01, roes["Base"] + 0.02]])
    st.markdown("Value per share: ROE (rows) x cost of equity (columns)")
    st.dataframe(grid.style.format("{:,.0f}", na_rep="n/a"), width="stretch")

    # football field
    frows = []

    def add(method, lo, hi, basis):
        if pd.notna(lo) and pd.notna(hi) and hi > 0:
            frows.append({"method": method, "low": float(max(min(lo, hi), 0)), "high": float(max(lo, hi)), "basis": basis})
    vals = [x for x in values.values() if pd.notna(x)]
    if vals:
        add("Justified P/B: bear to bull", min(vals), max(vals), "Lowest and highest of the three ROE cases")
    if hist is not None and len(hist):
        for kind, label in (("price_to_book", "P/B"), ("pe", "P/E")):
            lo, hi = v.spread(hist[kind]) if kind in hist.columns else (np.nan, np.nan)
            add(f"{label}: own history", v.implied_price(kind, lo, last, shares), v.implied_price(kind, hi, last, shares),
                "25th to 75th percentile of own year-end multiples (min to max if under 4 years)")
    if price_res is not None:
        add("52-week trading range", price_res.meta.get("low_52w", np.nan), price_res.meta.get("high_52w", np.nan),
            "Lowest and highest close in the last year")
    if frows:
        st.plotly_chart(football_figure(frows, price), width="stretch")
    st.caption(f"{SRC} Equity is Yahoo's reported equity for the latest year. Ranges are not targets; where bars "
               "disagree, the ROE and cost-of-equity assumptions are what to investigate. Not a recommendation.")
