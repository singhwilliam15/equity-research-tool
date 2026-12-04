import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from contextlib import contextmanager

from er import (valuation, overview as overview_mod, tickers as tickers_mod, assumptions, banks, banks_ui, nbfc, data, fetch, guidance, interpret, macro, macro_ui, metrics, peers as peers_mod, quality, quality_ui, reconcile,
                reconcile_ui, scores, valuation_ui)
from er.schema import COLUMNS, LABELS

st.set_page_config(page_title="Macro to Margin", layout="wide")
st.title("Macro to Margin")
st.caption("Any listed company, top-down and bottom-up: the world and India, then growth, margins, returns, cash, "
           "quality, valuation and how the two views reconcile. Free public data, no upload or login needed. "
           "If a live source fails the app shows the saved copy and says so.")
with st.expander("New here? How to use this in 30 seconds", expanded=False):
    st.markdown(
        "1. **Pick a company** in the left sidebar (ten are ready to go, or type any NSE ticker such as `DMART.NS`).\n"
        "2. **Read left to right.** *Global* and *India* set the backdrop. *Overview* to *What it may mean* cover the "
        "business, *Quality and management* checks earnings quality and what management promised, *Valuation* builds "
        "bear, base and bull values, and *Macro link and reconciliation* compares your growth assumption with a "
        "top-down range.\n"
        "3. **Every number shows its source and date.** Orange or yellow notes mean data is saved, stale or missing: "
        "that is shown on purpose, never hidden.\n"
        "4. **Change the assumptions.** Growth, margins and discount rates in *Valuation* are starting points, not forecasts.\n\n"
        "Interpretations are hypotheses (\"possible meaning\", \"check\"), not verdicts, and nothing here is a buy or sell call.")


@contextmanager
def guard(label: str):
    """Show a plain message instead of a traceback if one section fails; other tabs keep working."""
    try:
        yield
    except Exception as e:  # Streamlit's own stop/rerun signals are BaseExceptions and pass through
        st.warning(f"The {label} section could not be drawn for this company. The data behind it may be missing "
                   "or in an unexpected shape. The other tabs still work.")
        with st.expander("Technical detail"):
            st.code(f"{type(e).__name__}: {str(e)[:400]}")


@st.cache_data(show_spinner=False, ttl=3600)
def wb_series(provider: str, code: str, country: str):
    """One World Bank series for the reconciliation tab, or None if it cannot be loaded."""
    try:
        return fetch.fetch_macro_series(provider, code, country).data
    except Exception:
        return None


@st.cache_data(show_spinner="Fetching financials...", ttl=3600)
def company(ticker: str):
    return fetch.fetch_company(ticker)


@st.cache_data(show_spinner=False, ttl=900)
def quote(ticker: str):
    """Latest traded price with its time. Refreshes every 15 minutes; statements stay cached for an hour."""
    return fetch.latest_price(ticker)


@st.cache_data(show_spinner="Fetching price history...", ttl=3600)
def prices(ticker: str, currency: str | None):
    return fetch.fetch_prices(ticker, currency)


@st.cache_data(show_spinner="Fetching macro indicators...", ttl=1800)
def macro_board():
    return macro.load_board()


def pct(x):
    return "n/a" if pd.isna(x) else f"{x:.1%}"


def num(x, d=1):
    return "n/a" if pd.isna(x) else f"{x:,.{d}f}"


TONE = {"good": "Usually good", "bad": "Usually a concern", "depends": "Depends"}
board = macro_board()

# ---------------- sidebar: data ----------------
with st.sidebar:
    st.header("Data")
    mode = st.radio("Source", ["Live ticker", "Upload file", "Both (upload wins)"], index=0)
    ticker, res, up_df = "", None, None
    if mode != "Upload file":
        names = {f"{n} ({t})": t for t, (n, _) in reconcile.SHOWCASE.items()}
        choice = st.selectbox("Company", list(names) + ["Other: type a ticker"], index=3,
                              help="Ten showcase companies work offline too, using saved snapshots.")
        if choice.startswith("Other"):
            typed = st.text_input("Ticker or company name, e.g. DMART or DMART.NS", "", key="typed_ticker")
            ticker = ""
            if typed.strip():
                rs = tickers_mod.resolve(typed, lambda t: company(t).data is not None)
                ticker = rs["ticker"]
                for msg in rs["messages"]:
                    st.caption(msg)
                if not rs["found"]:
                    st.warning(f"No financial statements found for {typed.strip().upper()}.")
                    found = tickers_mod.search_by_name(typed)
                    if found:
                        st.caption("Did you mean:")
                    for hit in found:
                        st.button(f"{hit['name']}: {hit['ticker']}", key=f"pick_{hit['ticker']}",
                                  on_click=lambda t=hit["ticker"]: st.session_state.update(typed_ticker=t))
        else:
            ticker = names[choice]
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
    if res.meta.get("error"):
        with st.expander("Technical detail"):
            st.code(res.meta["error"])

df = data.merge_preferring_upload(live_df, up_df)
if df is None or df.dropna(how="all").empty:
    st.info("Enter a ticker (for example TCS.NS, LT.NS, TITAN.NS) or upload a file to analyse a company. "
            "A sample file is in sample_data/. The Global and India tabs below work without one.")
    t_glob, t_ind = st.tabs(["Global", "India"])
    with t_glob, guard("Global"):
        macro_ui.render_global(board)
    with t_ind, guard("India"):
        macro_ui.render_india(board)
    st.stop()
df = df.dropna(how="all")
if up_df is not None:
    source = f"{source} + uploaded file (upload wins)" if live_df is not None else "uploaded file"
_ca = assumptions.for_company(ticker) if ticker else assumptions.for_company("UPLOAD")
df_raw = df                                               # as the statements report it: only the cost of debt uses this
df = metrics.apply_gold_metal_loans(df, _ca["gold_metal_loans"])      # gold metal loans: debt -> working capital, once, here
m = metrics.build(df)
GOLD = _ca["gold_metal_loans"]


def gold_note() -> str:
    """One sentence saying where the gold metal loans reclassification applies, shown on the tabs it touches."""
    if not GOLD:
        return ""
    parts = "; ".join(f"FY{y}: {a:,.0f} {unit} ({GOLD['items'][y]['source'][:90]}..., page {GOLD['items'][y]['page']})"
                      for y, a in sorted(GOLD["by_year"].items()))
    return (f"Gold metal loans ({parts}) are repaid in gold and fund the gold inventory, so they are taken out of debt and "
            "netted against working capital in the years shown only; other years are as reported. This changes debt, "
            "working capital, ROIC, the WACC weights and the equity bridge. The cost of debt keeps total borrowings "
            "because interest includes the interest on gold loans.")


name = tickers_mod.display_name(info, ticker, (fetch.load_snapshot(ticker).meta.get("info") if ticker and fetch.load_snapshot(ticker) is not None else None))
sector = info.get("sector")
SRC = f"Source: {source}, as of {as_of}. Units: {unit}. Fiscal years {int(df.index[0])} to {int(df.index[-1])}."
if res is not None and res.is_fallback:
    SRC += " (SAVED SNAPSHOT, not live.)"
if res is not None and res.meta.get("fx_note"):
    SRC += " " + res.meta["fx_note"]

Q = quote(ticker) if ticker else None                       # most recent traded price and when it traded
default_price = float(Q.price) if Q is not None and Q.price else float(info.get("currentPrice") or info.get("regularMarketPrice") or 0.0)
divisor = res.meta.get("divisor", 1e7) if res is not None else 1e7
if info.get("sharesOutstanding"):
    default_shares = float(info["sharesOutstanding"]) / divisor
    shares_source = (res.meta.get("shares_source") if res is not None else "") or "Yahoo info (sharesOutstanding)"
    if res is not None and res.is_fallback:
        shares_source = "saved snapshot (Yahoo sharesOutstanding)"
elif pd.notna(df["shares_out"].iloc[-1]):
    default_shares = float(df["shares_out"].iloc[-1])
    shares_source = "latest statements (shares_out)"
else:
    default_shares, shares_source = 0.0, "not available"
mcap_est = default_price * default_shares if default_price > 0 and default_shares > 0 else None

price_res = prices(ticker, info.get("currency")) if ticker and live_df is not None and not res.is_fallback else None

CATEGORY = banks.classify(ticker or "", sector, info.get("industry"))          # bank | nbfc | insurer | ... | None
IS_BANK, IS_NBFC, IS_INSURER = CATEGORY == "bank", CATEGORY == "nbfc", CATEGORY == "insurer"
LENDER_TAB = {"bank": "Bank view", "nbfc": "NBFC view", "insurer": "Insurer note"}.get(CATEGORY)
TAB_NAMES = ["Global", "India", "Overview"] + ([LENDER_TAB] if LENDER_TAB else []) + [
    "Growth and margins", "Returns", "Cash and leverage", "Scores", "What it may mean", "Quality and management",
    "Valuation", "Macro link and reconciliation", "Peers", "Data"]
T = dict(zip(TAB_NAMES, st.tabs(TAB_NAMES)))

# ---------------- global and india (same for every company) ----------------
with T['Global'], guard('Global'):
    macro_ui.render_global(board)

with T['India'], guard('India'):
    macro_ui.render_india(board)

# ---------------- overview ----------------
with T['Overview'], guard('Overview'):
    st.subheader(name)
    _bits = [x for x in (ticker, info.get("sector"), info.get("industry"), info.get("exchange")) if x]
    if _bits:
        st.caption(" | ".join(_bits))
    st.caption(SRC)
    _lender = CATEGORY in ("bank", "nbfc")
    if info.get("longBusinessSummary"):
        with st.expander("What the company does (company description from Yahoo Finance)", expanded=True):
            st.write(info["longBusinessSummary"])
    else:
        st.caption("No company description in the saved data. It appears when live data loads; the Quality tab and the "
                   "annual report describe the business.")

    # market snapshot
    if default_price > 0 and default_shares > 0:
        _mu = valuation.multiples(default_price, default_shares, df)
        mk = st.columns(5)
        mk[0].metric("Price (Rs)", f"{default_price:,.2f}")
        mk[1].metric(f"Market cap ({unit})", f"{default_price * default_shares:,.0f}")
        mk[2].metric("P/E (latest year)", f"{_mu['pe']:.1f}x" if pd.notna(_mu["pe"]) and _mu["pe"] > 0 else "n/m")
        mk[3].metric("EV / EBITDA", f"{_mu['ev_ebitda']:.1f}x" if pd.notna(_mu["ev_ebitda"]) and _mu["ev_ebitda"] > 0 else "n/m")
        mk[4].metric("Price / book", f"{_mu['price_to_book']:.1f}x" if pd.notna(_mu["price_to_book"]) and _mu["price_to_book"] > 0 else "n/m")
        st.caption("Multiples use the latest fiscal year's statements and the price on the Valuation tab; n/m = not meaningful "
                   "(loss or negative figure). Price date and source are on the Valuation tab.")

    # latest year cards
    st.markdown(f"**Latest year (FY{df.index[-1]}), {unit}**")
    _cards = overview_mod.latest_cards(df, m, _lender)
    cc = st.columns(len(_cards))
    for col, cd in zip(cc, _cards):
        col.metric(cd["label"], f"{cd['value']:,.0f}" if pd.notna(cd["value"]) else "n/a",
                   None if cd["change"] is None or pd.isna(cd["change"]) else f"{cd['change']:+.1%} vs last year")

    # highlights
    _hl = overview_mod.highlights(df, m, _lender, growth=(banks.cagr_after_breaks(df['revenue'], banks.derive(df))[0] if _lender else None))
    if _hl:
        st.markdown("**At a glance**")
        for h_ in _hl:
            st.write("- " + h_)

    # year by year
    st.markdown("**Year by year**")
    _ht = overview_mod.history_table(df, m, _lender)
    _fmt = {r: ("{:.1%}" if r in overview_mod.PERCENT_ROWS else "{:.2f}" if r == "Debt to equity" else "{:,.0f}") for r in _ht.index}
    _shown = _ht.apply(lambda row: row.map(lambda x, f=_fmt[row.name]: "n/a" if pd.isna(x) else f.format(x)), axis=1)
    st.dataframe(_shown, width="stretch")
    _fig = go.Figure()
    _fig.add_bar(x=df.index, y=df["revenue"], name="Revenue", marker_color="#4C78A8")
    _fig.add_bar(x=df.index, y=df["net_income"], name="Net income", marker_color="#54A24B")
    _fig.update_layout(barmode="group", height=280, margin=dict(l=10, r=10, t=30, b=30), title=f"Revenue and net income ({unit})",
                       xaxis=dict(type="category"))
    st.plotly_chart(_fig, width="stretch")

    n_years = len(df)
    st.markdown("**Key ratios**")
    c = st.columns(5)
    _rep_ov, _roe_rep, _brk = None, None, []
    if CATEGORY in ("bank", "nbfc") and ticker:
        _rep_ov = banks.load_reported(ticker)
        _roe_rep = banks.reported_return(_rep_ov, "roe_pct")
        _bd = banks.derive(df)
        rev_cagr, _brk = banks.cagr_after_breaks(df["revenue"], _bd)
        ni_cagr, _ = banks.cagr_after_breaks(df["net_income"], _bd)
    else:
        rev_cagr, ni_cagr = metrics.cagr(df["revenue"]), metrics.cagr(df["net_income"])
    _win = (f"Counted from {max(_brk)} because assets grew more than {banks.BREAK_GROWTH:.0%} that year "
            "(a merger or similar), so earlier years are not comparable." if _brk else f"Over {n_years} years of data")
    c[0].metric("Revenue CAGR", pct(rev_cagr), help=_win)
    _loss_note = metrics.loss_start_note(df["net_income"])
    if _loss_note and pd.isna(ni_cagr):
        c[1].metric("Net income CAGR", "Not meaningful", help=_loss_note)
    else:
        c[1].metric("Net income CAGR", pct(ni_cagr), help=_win)
    c[2].metric("EBITDA margin (latest)", pct(m["ebitda_margin"].iloc[-1]))
    if _roe_rep:
        c[3].metric("ROE (reported)", pct(_roe_rep["value"]),
                    help=f"{_roe_rep['source']}, page {_roe_rep['page']}, year to {_roe_rep['period_end']}")
    else:
        c[3].metric("ROE (latest)", pct(m["roe"].iloc[-1]))
    c[4].metric("ROCE (latest)", pct(m["roce"].iloc[-1]))
    if _loss_note and pd.isna(ni_cagr):
        st.caption(f"Net income growth: {_loss_note}.")
    if _roe_rep:
        st.caption(f"ROE reported by the company: {pct(_roe_rep['value'])} ({_roe_rep['source']}, page {_roe_rep['page']}). "
                   f"Calculated from Yahoo: {pct(m['roe'].iloc[-1])}; differs from reported (see the Data tab note). "
                   "The reported figure is the one to use.")
    if CATEGORY in ("bank", "nbfc"):
        st.warning(f"This looks like a {'bank' if IS_BANK else 'non-bank lender (NBFC)'}. The industrial ratios here "
                   f"(ROCE, Altman Z, working-capital days) are not meaningful for it. Use the {LENDER_TAB} tab and "
                   "the price-to-book valuation instead.")
    elif IS_INSURER:
        st.warning("This looks like an insurer. The industrial ratios here are not meaningful for it, and bank "
                   "measures do not apply either. See the Insurer note tab for what to use instead.")
    elif CATEGORY in ("capital_markets", "other_financial"):
        st.warning("This is a financial company that is neither a bank, an NBFC nor an insurer. Industrial ratios "
                   "such as ROCE and working-capital days may not mean much for it; read them with care.")
    if _ca["segment_notes"]:
        st.info(_ca["segment_notes"])
    st.markdown("**Things to check**")
    flags = metrics.red_flags(df, m)
    if flags:
        for f_ in flags:
            st.write("- " + f_)
    else:
        st.write("No automatic flags fired. That is not a clean bill of health: read the filings.")
    if n_years < 5:
        st.warning(f"Only {n_years} years of data. Upload a longer history to see a full cycle.")

# ---------------- lender / insurer view (each financial type is treated separately) ----------------
if LENDER_TAB:
    with T[LENDER_TAB], guard(LENDER_TAB):
        rep = banks.load_reported(ticker) if ticker else None
        if IS_BANK:
            banks_ui.render(df, info, ticker or "upload", unit, SRC, rep)
        elif IS_NBFC:
            banks_ui.render_nbfc(df, info, ticker or "upload", unit, SRC, rep)
        else:
            banks_ui.render_insurer(df, info, SRC)

# ---------------- growth and margins ----------------
with T['Growth and margins'], guard('Growth and margins'):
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
with T['Returns'], guard('Returns'):
    a, b = st.columns(2)
    r = m[["roe", "roce", "roic"]].rename(columns={"roe": "ROE", "roce": "ROCE", "roic": "ROIC"})
    fig = px.line(r, markers=True, title="ROE, ROCE and ROIC")
    fig.update_layout(yaxis_tickformat=".0%", xaxis=dict(type="category"), legend_title="")
    a.plotly_chart(fig, width="stretch")
    d = m[["net_margin", "asset_turnover", "equity_multiplier", "roe"]].rename(columns={
        "net_margin": "Net margin", "asset_turnover": "Asset turnover (x)",
        "equity_multiplier": "Equity multiplier (x)", "roe": "ROE"})
    b.markdown("**DuPont: ROE = net margin x asset turnover x equity multiplier** (average balances)")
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
with T['Cash and leverage'], guard('Cash and leverage'):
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
    if GOLD:
        lev["Debt to equity as reported (x)"] = metrics.debt_to_equity_reported(df)
    b.markdown("**Leverage**")
    b.dataframe(lev.style.format("{:.2f}"), width="stretch")
    if GOLD:
        b.caption(gold_note() + " The 'as reported' row puts the gold loans back into debt.")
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
with T['Scores'], guard('Scores'):
    sc = scores.all_scores(df, market_cap=mcap_est, sector=sector)
    st.caption(SRC + " These are screens that raise questions. None of them proves anything.")
    p_, z_, b_, s_ = sc["piotroski"], sc["altman"], sc["beneish"], sc["sloan"]
    c = st.columns(4)
    _lender = CATEGORY in ("bank", "nbfc")
    _utility = (info.get("sector") or "").strip().lower() == "utilities"
    if _utility:
        st.warning("Read with care for regulated utilities: high leverage is part of the regulated model.")
    if _lender:
        c[0].metric("Piotroski F-score", "Not meaningful for lenders",
                    help="Its tests use current ratios, asset turnover and gross margin, which do not apply to a bank or NBFC.")
    else:
        c[0].metric("Piotroski F-score", f"{p_['score']} / 9" if p_["available"] == 9 else f"{p_['score']} of {p_['available']} tests",
                    help="9 pass/fail tests of profitability, leverage and efficiency. 8-9 strong, 0-2 weak.")
    c[1].metric("Altman Z", num(z_["z"], 2), z_["zone"] if not np.isnan(z_["z"]) else None, delta_color="off")
    c[2].metric("Beneish M", num(b_["m"], 2), help="Above -1.78 may indicate earnings manipulation.")
    c[3].metric("Sloan accruals", pct(s_["ratio"]))
    if _lender:
        st.markdown("**Piotroski**: Not meaningful for lenders. Use the lender tab (asset quality, capital, margins) instead.")
    else:
        st.markdown(f"**Piotroski** ({p_['band']}), fiscal {p_['year']}")
        st.dataframe(pd.DataFrame([{"Test": n, "Result": "n/a (data missing)" if v is None else ("Pass" if v else "Fail")}
                                   for n, v in p_["tests"]]).set_index("Test"), width="stretch")
    st.markdown("**Altman Z** (original manufacturer model)")
    if z_["warning"]:
        st.warning(z_["warning"])
    if z_.get("market_note"):
        st.info(z_["market_note"])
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
with T['What it may mean'], guard('What it may mean'):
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

# ---------------- quality and management ----------------
with T['Quality and management'], guard('Quality and management'):
    quality_ui.render(df, m, info, ticker or "upload", unit, SRC, guidance.load_guidance(ticker) if ticker else None,
                      quality.load_items(ticker) if ticker else [],
                      quality.load_shareholding(ticker) if ticker else None)

# ---------------- valuation ----------------
with T['Valuation'], guard('Valuation'):
    valuation_ui.render(df, m, info, ticker or "upload", unit, source, SRC, default_price, default_shares,
                        price_res, company, macro.risk_free_reading(board["in_gsec10"], macro.load_snapshot_file()), df_raw=df_raw, gold_text=gold_note(),
                        quote=Q, quote_fn=quote, shares_source=shares_source)

# ---------------- macro link and reconciliation ----------------
with T['Macro link and reconciliation'], guard('Macro link and reconciliation'):
    reconcile_ui.render(ticker or "upload", name, df, m, info, board, price_res, wb_series, SRC)

# ---------------- peers ----------------
with T['Peers'], guard('Peers'):
    st.markdown("Compare latest-year metrics across companies, calculated the same way for each.")
    default_peers = ("HDFCBANK.NS, ICICIBANK.NS, SBIN.NS, KOTAKBANK.NS, AXISBANK.NS" if IS_BANK
                     else "BAJFINANCE.NS, CHOLAFIN.NS, SHRIRAMFIN.NS, MUTHOOTFIN.NS" if IS_NBFC
                     else peers_mod.default_text(ticker, include_self=True, industry=info.get("industry")) if peers_mod.load(ticker or "", industry=info.get("industry"))["peers"]
                     else "")
    peers = [p.strip().upper() for p in st.text_input("Tickers, comma separated", default_peers).split(",") if p.strip()]
    if IS_BANK or IS_NBFC:
        st.caption(f"{'Bank' if IS_BANK else 'NBFC'} peers are compared on lender measures. Margin figures are proxies "
                   "built the same way for every company; a merger year can distort growth, so check each company's own view tab.")
    if IS_INSURER:
        st.info("Peer comparison for insurers needs measures such as value of new business, embedded value and "
                "solvency, which are not available from free statements, so no table is built.")
    def _pq(tk):
        """Latest traded price of a peer and when it traded (cached for 15 minutes)."""
        q_ = quote(tk)
        when = "n/a" if q_.as_of is None else (fetch.fmt_day(q_.as_of) + ("" if q_.kind != "intraday" else f", {q_.as_of:%H:%M}"))
        return {"Price": q_.price if q_.price else np.nan, "Price as of": (when + (", saved snapshot" if q_.kind == "snapshot" else ""))}

    if st.button("Compare") and peers and not IS_INSURER:
        rows = []
        for p in peers:
            r_ = company(p)
            if r_.data is None or r_.data.dropna(how="all").empty:
                st.warning(f"{p}: {r_.meta['note']}")
                continue
            pdf = r_.data.dropna(how="all")
            if IS_NBFC:
                nd = nbfc.derive_nbfc(pdf).iloc[-1]
                rows.append({"Ticker": p + (" (snapshot)" if r_.is_fallback else ""),
                             "Loan growth": nd["loan_growth"], "Yield (proxy)": nd["yield_proxy"],
                             "Cost of borrowings (proxy)": nd["cost_of_borrowings_proxy"], "Spread (proxy)": nd["spread_proxy"],
                             "ROA": nd["roa"], "ROE": nd["roe"], "Debt / equity": nd["debt_to_equity"],
                             "Years": len(pdf), "As of": r_.as_of, **_pq(p)})
                continue
            if IS_BANK:
                bd = banks.derive(pdf).iloc[-1]
                rows.append({"Ticker": p + (" (snapshot)" if r_.is_fallback else ""),
                             "NII growth": bd["nii_growth"], "NIM proxy": bd["nim_proxy"],
                             "Cost to income (proxy)": bd["cost_to_income_proxy"], "Non-interest share": bd["fee_share"],
                             "ROA": bd["roa"], "ROE": bd["roe"], "Loan growth": bd["loan_growth"],
                             "Assets / equity": bd["equity_multiplier"], "Years": len(pdf), "As of": r_.as_of, **_pq(p)})
                continue
            pm = metrics.build(pdf)
            rows.append({"Ticker": p + (" (snapshot)" if r_.is_fallback else ""),
                         "Revenue CAGR": metrics.cagr(pdf["revenue"]),
                         "EBITDA margin": pm["ebitda_margin"].iloc[-1], "ROE": pm["roe"].iloc[-1],
                         "ROCE": pm["roce"].iloc[-1], "ROIC": pm["roic"].iloc[-1],
                         "Debt/Equity": pm["debt_to_equity"].iloc[-1],
                         "FCF margin": pm["fcf_margin"].iloc[-1], "Years": len(pdf), "As of": r_.as_of, **_pq(p)})
        if rows:
            t = pd.DataFrame(rows).set_index("Ticker")
            if IS_BANK or IS_NBFC:
                xcols = ("Assets / equity", "Debt / equity")
                pcts = [c for c in t.columns if c not in xcols + ("Years", "As of", "Price", "Price as of")]
                st.dataframe(t.style.format({c: "{:.1%}" for c in pcts} | {c: "{:.2f}" for c in xcols if c in t.columns},
                                            na_rep="n/a"), width="stretch")
            else:
                pcts = ["Revenue CAGR", "EBITDA margin", "ROE", "ROCE", "ROIC", "FCF margin"]
                st.dataframe(t.style.format({c: "{:.1%}" for c in pcts} | {"Debt/Equity": "{:.2f}"}), width="stretch")
            st.caption("Source: Yahoo Finance via yfinance (or saved snapshot where marked). "
                       "Compare each company with the best performer and the median, not with its own past alone.")

# ---------------- data ----------------
with T['Data'], guard('Data'):
    st.markdown(f"The numbers the app is using. {SRC} Check them against the company's filings before relying on them.")
    st.dataframe(df.rename(columns=LABELS), width="stretch")
    st.download_button("Download as CSV", df.reset_index().rename(columns={"index": "year"}).to_csv(index=False),
                       "company_data.csv", "text/csv")
    if CATEGORY in ("bank", "nbfc"):
        st.info("Yahoo's `equity` line for this company is read from the row 'Stockholders Equity' (first match in "
                "er/data.py). For HDFC Bank that row shows Rs 8.17 lakh crore for FY2026, which is far above the "
                "equity a 14.29% reported ROE on about Rs 70,000 crore of profit would imply. So the Yahoo-derived ROE "
                "(about 8.9%) is not comparable with the reported one. No figure was changed: the reported ROE is "
                "shown on the Overview with its source, and the Yahoo figure is kept beside it for transparency.")
    st.markdown("**Calculated metrics**")
    st.dataframe(m, width="stretch")

st.divider()
with st.expander("About, data sources and limits"):
    st.markdown(
        "**What this is:** a free equity research screener built as a learning project, covering top-down "
        "(world, India, sector) and bottom-up (company) analysis, with every number tied to a source and a date.\n\n"
        "**Sources:** company financials and prices from Yahoo Finance (via yfinance); GDP and external data from the "
        "World Bank; rates and reserves from FRED; Indian releases (IIP, CPI, GST and similar) and geopolitical flags "
        "are hand-entered with links in the repository; guidance records come from official earnings-call transcripts.\n\n"
        "**Limits:** Yahoo gives about four years of statements and can mislabel lines for Indian companies. "
        "Several Indian monthly indicators have no free "
        "automated feed and show \"No data yet\" until they are added. Guidance coverage is a first batch only. "
        "Scores, correlations and sector maps are screens that raise questions, not answers. Always check numbers "
        "against the company's filings.")
st.caption("Educational analysis only. Not investment advice, and not a recommendation to buy or sell any "
           "security. Data from free public sources can be incomplete or wrong: verify against company filings.")
