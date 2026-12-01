import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from er import data, fetch, interpret, metrics, scores, valuation
from er.schema import COLUMNS, LABELS

st.set_page_config(page_title="Equity Research Screener", layout="wide")
st.title("Equity Research Screener")
st.caption("Any listed company: growth, margins, returns, cash, leverage, quality scores, valuation and peers. "
           "No upload or login needed. Live data comes from Yahoo Finance; if it fails the app shows the "
           "saved snapshot and says so. Upload a file only to correct data or go back further than ~4 years.")


@st.cache_data(show_spinner="Fetching financials...", ttl=3600)
def company(ticker: str):
    return fetch.fetch_company(ticker)


def pct(x):
    return "n/a" if pd.isna(x) else f"{x:.1%}"


def num(x, d=1):
    return "n/a" if pd.isna(x) else f"{x:,.{d}f}"


TONE = {"good": "Usually good", "bad": "Usually a concern", "depends": "Depends"}

# ---------------- sidebar: data ----------------
with st.sidebar:
    st.header("Data")
    mode = st.radio("Source", ["Live ticker", "Upload file", "Both (upload wins)"], index=0)
    ticker, res, up_df = "", None, None
    if mode != "Upload file":
        ticker = st.text_input("Ticker (NSE form, e.g. TCS.NS)", "TCS.NS").strip().upper()
        if ticker:
            res = company(ticker)
    if mode != "Live ticker":
        f = st.file_uploader("Optional: CSV or Excel, one row per year", type=["csv", "xlsx", "xls"])
        if f is not None:
            try:
                up_df = data.load_upload(f)
            except Exception as e:
                st.error(f"Could not read the file: {e}")
        template = pd.DataFrame(columns=["year"] + COLUMNS).to_csv(index=False)
        st.download_button("Download blank template", template, "template.csv", "text/csv")
    st.caption("Money is in Rs crore for Indian companies (millions otherwise). Uploads must use the same unit.")

live_df = res.data if res is not None else None
info = res.meta["info"] if res is not None else {}
unit = (res.meta["unit"] if res is not None and res.meta["unit"] else "Rs crore")
source = res.source if res is not None else "uploaded file"
as_of = res.as_of if res is not None else "n/a"

if res is not None and res.meta.get("note"):
    (st.warning if res.is_fallback else st.error)(res.meta["note"])

df = data.merge_preferring_upload(live_df, up_df)
if df is None or df.dropna(how="all").empty:
    st.info("Enter a ticker (for example TCS.NS, LT.NS, TITAN.NS) or upload a file to start. "
            "A sample file is in sample_data/.")
    st.stop()
df = df.dropna(how="all")
if up_df is not None:
    source = f"{source} + uploaded file (upload wins)" if live_df is not None else "uploaded file"
m = metrics.build(df)
name = info.get("longName") or ticker or "Uploaded company"
sector = info.get("sector")
SRC = f"Source: {source}, as of {as_of}. Units: {unit}. Fiscal years {int(df.index[0])} to {int(df.index[-1])}."
if res is not None and res.is_fallback:
    SRC += " (SAVED SNAPSHOT, not live.)"

default_price = float(info.get("currentPrice") or info.get("regularMarketPrice") or 0.0)
divisor = res.meta.get("divisor", 1e7) if res is not None else 1e7
if info.get("sharesOutstanding"):
    default_shares = float(info["sharesOutstanding"]) / divisor
elif pd.notna(df["shares_out"].iloc[-1]):
    default_shares = float(df["shares_out"].iloc[-1])
else:
    default_shares = 0.0
mcap_est = default_price * default_shares if default_price > 0 and default_shares > 0 else None

tabs = st.tabs(["Overview", "Growth and margins", "Returns", "Cash and leverage", "Scores",
                "What it may mean", "Valuation", "Peers", "Data"])

# ---------------- overview ----------------
with tabs[0]:
    st.subheader(name)
    st.caption(SRC)
    n_years = len(df)
    c = st.columns(5)
    c[0].metric("Revenue CAGR", pct(metrics.cagr(df["revenue"])), help=f"Over {n_years} years of data")
    c[1].metric("Net income CAGR", pct(metrics.cagr(df["net_income"])))
    c[2].metric("EBITDA margin (latest)", pct(m["ebitda_margin"].iloc[-1]))
    c[3].metric("ROE (latest)", pct(m["roe"].iloc[-1]))
    c[4].metric("ROCE (latest)", pct(m["roce"].iloc[-1]))
    if scores.is_financial(sector):
        st.warning("This looks like a bank, NBFC or insurer. The industrial ratios here (ROCE, Altman Z, "
                   "working-capital days) are not meaningful for it. A bank-specific view (NIM, GNPA, CASA, "
                   "capital adequacy) is planned and not built yet.")
    st.markdown("**Things to check**")
    flags = metrics.red_flags(df, m)
    if flags:
        for f_ in flags:
            st.write("- " + f_)
    else:
        st.write("No automatic flags fired. That is not a clean bill of health: read the filings.")
    if n_years < 5:
        st.warning(f"Only {n_years} years of data. Upload a longer history to see a full cycle.")

# ---------------- growth and margins ----------------
with tabs[1]:
    a, b = st.columns(2)
    fig = go.Figure()
    fig.add_bar(x=df.index, y=df["revenue"], name="Revenue")
    fig.add_bar(x=df.index, y=df["net_income"], name="Net income")
    fig.update_layout(barmode="group", title=f"Revenue and net income ({unit})", xaxis=dict(type="category"))
    a.plotly_chart(fig, width="stretch")
    g = m[["ebitda_margin", "ebit_margin", "net_margin"]].rename(columns={
        "ebitda_margin": "EBITDA margin", "ebit_margin": "EBIT margin", "net_margin": "Net margin"})
    fig2 = px.line(g, markers=True, title="Margins")
    fig2.update_layout(yaxis_tickformat=".0%", xaxis=dict(type="category"), legend_title="")
    b.plotly_chart(fig2, width="stretch")
    fig3 = px.bar(m["revenue_growth"], title="Revenue growth, year on year")
    fig3.update_layout(yaxis_tickformat=".0%", showlegend=False, xaxis=dict(type="category"))
    st.plotly_chart(fig3, width="stretch")
    st.caption(SRC + " Ask for each swing: was it volume, price, mix or cost?")

# ---------------- returns ----------------
with tabs[2]:
    a, b = st.columns(2)
    r = m[["roe", "roce", "roic"]].rename(columns={"roe": "ROE", "roce": "ROCE", "roic": "ROIC"})
    fig = px.line(r, markers=True, title="ROE, ROCE and ROIC")
    fig.update_layout(yaxis_tickformat=".0%", xaxis=dict(type="category"), legend_title="")
    a.plotly_chart(fig, width="stretch")
    d = m[["net_margin", "asset_turnover", "equity_multiplier", "roe"]].rename(columns={
        "net_margin": "Net margin", "asset_turnover": "Asset turnover (x)",
        "equity_multiplier": "Equity multiplier (x)", "roe": "ROE"})
    b.markdown("**DuPont: ROE = net margin x asset turnover x equity multiplier** (closing equity)")
    b.dataframe(d.style.format({"Net margin": "{:.1%}", "Asset turnover (x)": "{:.2f}",
                                "Equity multiplier (x)": "{:.2f}", "ROE": "{:.1%}"}), width="stretch")
    inc = m[["incremental_roce", "reinvestment_rate", "capex_to_depreciation", "tax_rate"]].rename(columns={
        "incremental_roce": "Incremental ROCE", "reinvestment_rate": "Reinvestment rate",
        "capex_to_depreciation": "Capex / depreciation (x)", "tax_rate": "Tax rate used for ROIC"})
    st.markdown("**Is new capital earning its keep?**")
    st.dataframe(inc.style.format({"Incremental ROCE": "{:.1%}", "Reinvestment rate": "{:.1%}",
                                   "Capex / depreciation (x)": "{:.2f}", "Tax rate used for ROIC": "{:.1%}"}),
                 width="stretch")
    st.caption(SRC + " ROIC = EBIT x (1 - tax) / (equity + debt - cash). Tax is tax paid / pre-tax income "
               f"where sensible, otherwise the statutory {metrics.STATUTORY_TAX:.2%}. "
               "If ROE rises only because the equity multiplier rises, the firm is using more debt.")

# ---------------- cash and leverage ----------------
with tabs[3]:
    a, b = st.columns(2)
    fig = go.Figure()
    fig.add_bar(x=df.index, y=df["cfo"], name="Cash from operations")
    fig.add_bar(x=df.index, y=m["fcf"], name="Free cash flow")
    fig.add_scatter(x=df.index, y=df["net_income"], name="Net income", mode="lines+markers")
    fig.update_layout(barmode="group", title=f"Cash against profit ({unit})", xaxis=dict(type="category"))
    a.plotly_chart(fig, width="stretch")
    lev = m[["debt_to_equity", "net_debt_to_ebitda", "interest_cover", "dscr"]].rename(columns={
        "debt_to_equity": "Debt to equity (x)", "net_debt_to_ebitda": "Net debt / EBITDA (x)",
        "interest_cover": "Interest cover (x)", "dscr": "DSCR, approx (x)"})
    b.markdown("**Leverage**")
    b.dataframe(lev.style.format("{:.2f}"), width="stretch")
    cq = m[["cfo_to_ebitda", "cfo_to_net_income", "fcf_margin"]].rename(columns={
        "cfo_to_ebitda": "CFO / EBITDA", "cfo_to_net_income": "CFO / net income", "fcf_margin": "FCF margin"})
    wc = m[["debtor_days", "inventory_days", "payable_days", "cash_conversion_cycle"]].rename(columns={
        "debtor_days": "Debtor days", "inventory_days": "Inventory days",
        "payable_days": "Payable days", "cash_conversion_cycle": "Cash conversion cycle (days)"})
    a2, b2 = st.columns(2)
    a2.markdown("**Cash quality**")
    a2.dataframe(cq.style.format({"CFO / EBITDA": "{:.0%}", "CFO / net income": "{:.0%}", "FCF margin": "{:.1%}"}),
                 width="stretch")
    b2.markdown("**Working capital** (year-end balances)")
    b2.dataframe(wc.style.format("{:.0f}"), width="stretch")
    st.caption(SRC + " DSCR here = EBITDA / (interest + debt actually repaid in the year), an approximation "
               "because scheduled repayments are not freely available. A healthy business turns most "
               "profit into cash over a full cycle; a widening gap needs an explanation.")

# ---------------- scores ----------------
with tabs[4]:
    sc = scores.all_scores(df, market_cap=mcap_est, sector=sector)
    st.caption(SRC + " These are screens that raise questions. None of them proves anything.")
    p_, z_, b_, s_ = sc["piotroski"], sc["altman"], sc["beneish"], sc["sloan"]
    c = st.columns(4)
    c[0].metric("Piotroski F-score", f"{p_['score']} / 9" if p_["available"] == 9 else f"{p_['score']} of {p_['available']} tests",
                help="9 pass/fail tests of profitability, leverage and efficiency. 8-9 strong, 0-2 weak.")
    c[1].metric("Altman Z", num(z_["z"], 2), z_["zone"] if not np.isnan(z_["z"]) else None, delta_color="off")
    c[2].metric("Beneish M", num(b_["m"], 2), help="Above -1.78 may indicate earnings manipulation.")
    c[3].metric("Sloan accruals", pct(s_["ratio"]))
    st.markdown(f"**Piotroski** ({p_['band']}), fiscal {p_['year']}")
    st.dataframe(pd.DataFrame([{"Test": n, "Result": "n/a (data missing)" if v is None else ("Pass" if v else "Fail")}
                               for n, v in p_["tests"]]).set_index("Test"), width="stretch")
    st.markdown("**Altman Z** (original manufacturer model)")
    if z_["warning"]:
        st.warning(z_["warning"])
    if z_["components"]:
        st.write(f"Equity value in X4 uses {z_['x4_basis']}. Zone: {z_['zone']}.")
        st.dataframe(pd.Series(z_["components"], name="Value").to_frame().style.format("{:.3f}"), width="stretch")
    else:
        st.write("Not available: needs current assets, retained earnings and total liabilities.")
    st.markdown("**Beneish M-score**")
    if b_["indices"]:
        st.write(b_["flag"])
        st.dataframe(pd.Series(b_["indices"], name="Index").to_frame().style.format("{:.3f}"), width="stretch")
    else:
        st.write("Not available. Missing: " + ", ".join(b_["missing"]) if b_["missing"] else "Not available.")
    st.markdown("**Sloan accruals**")
    st.write(s_["reading"] + ". Formula: (net income - CFO) / average total assets.")

# ---------------- interpretation ----------------
with tabs[5]:
    st.caption(SRC + " Rule-based hypotheses, not verdicts: each line says what the trend may mean "
               "and what to check next.")
    look = st.slider("Compare latest year with N years earlier", 1, 5, 3)
    items = interpret.interpret(m, look)
    if not items:
        st.info("Not enough data for trends.")
    for it in items:
        arrow = {"up": "rose", "down": "fell", "flat": "was flat"}[it["direction"]]
        with st.expander(f"{it['label']} {arrow}: {it['move']}  |  {TONE[it['tone']]}"):
            st.markdown(f"**Possible meaning:** {it['meaning']}")
            st.markdown(f"**Check:** {it['check']}")

# ---------------- valuation ----------------
with tabs[6]:
    st.markdown(f"Price in Rs, shares in crore, statements in {unit}. Price and shares are prefilled from "
                f"{source} where available.")
    c1, c2 = st.columns(2)
    price = c1.number_input("Share price", min_value=0.0, value=default_price, format="%.2f")
    shares = c2.number_input("Shares outstanding", min_value=0.0, value=default_shares, format="%.4f")
    if price > 0 and shares > 0:
        mu = valuation.multiples(price, shares, df)
        c = st.columns(5)
        c[0].metric("PE (latest year)", num(mu["pe"]))
        c[1].metric("EV / EBITDA", num(mu["ev_ebitda"]))
        c[2].metric("Price to book", num(mu["price_to_book"], 2))
        c[3].metric("EPS", num(mu["eps"], 2))
        c[4].metric("FCF yield", pct(metrics.fcf_yield(m["fcf"].iloc[-1], mu["market_cap"])))
        st.markdown("**Simple two-stage DCF** (free cash flow, your assumptions)")
        last = df.iloc[-1]
        base_default = float(m["fcf"].iloc[-1]) if pd.notna(m["fcf"].iloc[-1]) else 0.0
        c = st.columns(5)
        base = c[0].number_input("Base free cash flow", value=base_default)
        gr = c[1].slider("Growth, stage 1 (%)", 0.0, 30.0, 10.0, 0.5) / 100
        yrs = c[2].slider("Stage 1 years", 3, 15, 8)
        tg = c[3].slider("Terminal growth (%)", 0.0, 7.0, 4.0, 0.25) / 100
        dr = c[4].slider("Discount rate (%)", 6.0, 18.0, 12.0, 0.25) / 100
        nd = (last["debt"] if pd.notna(last["debt"]) else 0) - (last["cash"] if pd.notna(last["cash"]) else 0)
        try:
            val = valuation.dcf_per_share(base, gr, yrs, tg, dr, nd, shares)
            up = val / price - 1
            st.metric("DCF value per share", num(val, 2), f"{up:+.0%} vs price")
            rates = [dr - 0.02, dr - 0.01, dr, dr + 0.01, dr + 0.02]
            tgs = [max(tg - 0.01, 0), tg, tg + 0.01]
            sens = valuation.sensitivity(base, gr, yrs, nd, shares, rates, tgs)
            st.markdown("Value per share by discount rate (rows) and terminal growth (columns)")
            st.dataframe(sens.style.format("{:,.1f}"), width="stretch")
            st.caption(SRC + " Most of a DCF value usually sits in the terminal value. "
                       "If small changes swing the answer a lot, the answer is weak. Bear/base/bull cases and the "
                       "football field come in the next phase.")
        except ValueError as e:
            st.error(str(e))
    else:
        st.info("Enter a price and share count to see multiples and the DCF.")

# ---------------- peers ----------------
with tabs[7]:
    st.markdown("Compare latest-year metrics across companies, calculated the same way for each.")
    default_peers = "TCS.NS, INFY.NS, WIPRO.NS"
    peers = [p.strip().upper() for p in st.text_input("Tickers, comma separated", default_peers).split(",") if p.strip()]
    if st.button("Compare") and peers:
        rows = []
        for p in peers:
            r_ = company(p)
            if r_.data is None or r_.data.dropna(how="all").empty:
                st.warning(f"{p}: {r_.meta['note']}")
                continue
            pdf = r_.data.dropna(how="all")
            pm = metrics.build(pdf)
            rows.append({"Ticker": p + (" (snapshot)" if r_.is_fallback else ""),
                         "Revenue CAGR": metrics.cagr(pdf["revenue"]),
                         "EBITDA margin": pm["ebitda_margin"].iloc[-1], "ROE": pm["roe"].iloc[-1],
                         "ROCE": pm["roce"].iloc[-1], "ROIC": pm["roic"].iloc[-1],
                         "Debt/Equity": pm["debt_to_equity"].iloc[-1],
                         "FCF margin": pm["fcf_margin"].iloc[-1], "Years": len(pdf), "As of": r_.as_of})
        if rows:
            t = pd.DataFrame(rows).set_index("Ticker")
            pcts = ["Revenue CAGR", "EBITDA margin", "ROE", "ROCE", "ROIC", "FCF margin"]
            st.dataframe(t.style.format({c: "{:.1%}" for c in pcts} | {"Debt/Equity": "{:.2f}"}), width="stretch")
            st.caption("Source: Yahoo Finance via yfinance (or saved snapshot where marked). "
                       "Compare each company with the best performer and the median, not with its own past alone.")

# ---------------- data ----------------
with tabs[8]:
    st.markdown(f"The numbers the app is using. {SRC} Check them against the company's filings before relying on them.")
    st.dataframe(df.rename(columns=LABELS), width="stretch")
    st.download_button("Download as CSV", df.reset_index().rename(columns={"index": "year"}).to_csv(index=False),
                       "company_data.csv", "text/csv")
    st.markdown("**Calculated metrics**")
    st.dataframe(m, width="stretch")

st.divider()
st.caption("Educational analysis only. Not investment advice, and not a recommendation to buy or sell any "
           "security. Data from free public sources can be incomplete or wrong: verify against company filings.")
