"""Streamlit rendering for the Quality and management tab. Logic lives in er.quality and er.guidance."""
from __future__ import annotations
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from . import guidance, interpret, quality

STATUS_LABEL = {"delivered": "Delivered", "partly": "Partly delivered", "missed": "Missed", "pending": "Pending"}
ITEM_LABEL = {"related_party": "Related-party transactions", "auditor_remark": "Auditor remarks",
              "contingent_liability": "Contingent liabilities"}
WHERE_TO_LOOK = {
    "related_party": "Annual report: notes to accounts, 'Related party disclosures' (Ind AS 24), and the Board's report on Form AOC-2.",
    "auditor_remark": "Annual report: the Independent Auditor's Report, especially 'Qualified opinion', 'Emphasis of matter', 'Key audit matters' and the CARO annexure.",
    "contingent_liability": "Annual report: notes to accounts, 'Contingent liabilities and commitments' (tax disputes, guarantees, litigation).",
}


def _pct(x):
    return "n/a" if pd.isna(x) else f"{x:.1%}"


def render(df: pd.DataFrame, m: pd.DataFrame, info: dict, ticker: str, unit: str, SRC: str,
           guidance_doc: dict | None, items: list[dict], shareholding: pd.DataFrame | None) -> None:
    from .scores import is_financial
    if is_financial(info.get("sector")):
        st.warning("This looks like a bank, NBFC or insurer. For lenders, debt is raw material and operating cash "
                   "flow swings with loan growth, so sections 1 to 3 are not meaningful. Read the guidance "
                   "tracker and the ownership section, and use the Bank view tab for bank-specific measures.")
    # ----------------------------------------------------- earnings vs cash flow
    st.subheader("1. Earnings against cash flow")
    ev = quality.earnings_vs_cash(df, 3)
    t = ev["table"].dropna(how="all")
    fig = go.Figure()
    fig.add_bar(x=t.index, y=t["net_income"], name="Net income")
    fig.add_bar(x=t.index, y=t["cfo"], name="Cash from operations")
    fig.update_layout(barmode="group", title=f"Profit and operating cash ({unit})", xaxis=dict(type="category"))
    st.plotly_chart(fig, width="stretch")
    st.write(ev["flag"])
    st.caption(SRC + " A gap that widens year after year needs an explanation.")

    # ------------------------------------------------------------- debt trend
    st.subheader("2. Debt trend")
    d = m[["debt_to_equity", "net_debt_to_ebitda", "interest_cover"]].rename(columns={
        "debt_to_equity": "Debt to equity (x)", "net_debt_to_ebitda": "Net debt / EBITDA (x)",
        "interest_cover": "Interest cover (x)"})
    d.insert(0, "Total debt", df["debt"])
    d.insert(1, "Cash", df["cash"])
    st.dataframe(d.style.format("{:,.2f}", na_rep="n/a"), width="stretch")
    keys = {"debt_to_equity", "net_debt_to_ebitda", "interest_cover"}
    for it in [i for i in interpret.interpret(m, 3) if i["metric"] in keys]:
        st.markdown(f"- **{it['label']}** ({it['move']}): possible meaning: {it['meaning']} Check: {it['check']}")
    st.caption(SRC)

    # --------------------------------------------------- capital allocation
    st.subheader("3. Capital allocation")
    a = quality.capital_allocation(df, 3)
    if a["shares"]:
        parts = pd.DataFrame({"Use": list(a["shares"]), "Share of operating cash": list(a["shares"].values())})
        pos = parts[parts["Share of operating cash"] > 0]
        st.plotly_chart(px.pie(pos, names="Use", values="Share of operating cash",
                               title=f"Where operating cash went, {a['years_used'][0]} to {a['years_used'][-1]}"),
                        width="stretch")
        c = st.columns(3)
        c[0].metric("Reinvestment (capex / CFO)", _pct(a["reinvestment_rate"]))
        c[1].metric("Payout (dividends + buybacks) / net income", _pct(a["payout_ratio"]))
        nb = a.get("net_borrowing", float("nan"))
        c[2].metric(f"Net borrowing ({unit})", "n/a" if pd.isna(nb) else f"{nb:,.0f}")
    st.write(quality.allocation_reading(a))
    st.caption(SRC + " Years used: " + (", ".join(map(str, a["years_used"])) or "none") +
               ". Years missing a cash-flow line are left out, not estimated.")

    # ------------------------------------------------------------- ownership
    st.subheader("4. Promoter holding and pledging")
    ins = info.get("heldPercentInsiders")
    if shareholding is not None:
        last = shareholding.iloc[-1]
        c = st.columns(3)
        c[0].metric("Promoter holding", f"{last['promoter_pct']:.2f}%")
        c[1].metric("Pledged (of promoter shares)", "n/a" if pd.isna(last["pledged_pct_of_promoter"]) else f"{last['pledged_pct_of_promoter']:.2f}%")
        c[2].metric("As of", f"{last['date']:%d %b %Y}")
        st.write(quality.pledge_flag(last))
        st.dataframe(shareholding.set_index("date"), width="stretch")
        st.caption(f"Source: {last['source']} ({last['source_url']}), saved {last['as_of']}.")
    else:
        st.info("No saved shareholding pattern for this company. Promoter holding and pledging come from the BSE "
                "shareholding pattern filed each quarter; BSE and NSE block automated access, so add a row to "
                f"data/snapshots/shareholding/{ticker}.csv by hand from the filing (columns: "
                + ", ".join(quality.SHAREHOLDING_COLUMNS) + ").")
        if ins is not None:
            st.write(f"Yahoo Finance reports insiders hold about {ins:.1%} (a rough proxy for promoter holding; "
                     "it says nothing about pledging). Check the filing.")

    # ------------------------------------------ related party, auditor, contingent
    st.subheader("5. Related-party transactions, auditor remarks, contingent liabilities")
    for kind, label in ITEM_LABEL.items():
        rows = [i for i in items if i["type"] == kind]
        st.markdown(f"**{label}**")
        if not rows:
            st.write("Not yet extracted for this company. Where to look: " + WHERE_TO_LOOK[kind])
        for i in rows:
            with st.expander(f"{i['fy']}: {i['summary']}"):
                st.markdown(f"> {i['quote']}")
                st.caption(f"{i['source']}, page {i['page']}. [Source]({i['source_url']}). Reviewed by: {i['reviewed_by']}")
    st.caption("Reviewed items only. Each links to its source passage.")

    # -------------------------------------------------------- guidance tracker
    st.subheader("6. Guidance tracker")
    if not guidance_doc:
        st.info("No reviewed guidance records for this company yet. The first batch covers L&T (LT.NS) and TCS (TCS.NS). "
                "Records are extracted offline from official transcripts and checked by hand before they ship; "
                "see the README for how to add a company.")
        return
    recs = guidance_doc["records"]
    meta = guidance_doc["meta"]
    pol = meta.get("policy")
    if not recs:
        if pol:
            st.info(pol["finding"])
            st.markdown(f"> {pol['statement']}")
            st.caption(f"{pol['source']}, PDF page {pol['page']}. [Source document]({pol['source_url']})")
            for r_ in pol.get("qualitative_remarks", []):
                st.caption(f"Qualitative remark (not tracked), page {r_['page']}: \"{r_['quote'][:300]}\"")
        else:
            st.info("No guidance records for this company.")
        return
    s = guidance.summarize(recs)
    c = st.columns(5)
    c[0].metric("Statements tracked", s["total"])
    c[1].metric("Delivered", s["delivered"])
    c[2].metric("Partly", s["partly"])
    c[3].metric("Missed", s["missed"])
    c[4].metric("Pending", s["pending"], help="Time frame not complete, or the actual is not in the sources reviewed.")
    if s["scored"]:
        st.write(f"Of {s['scored']} statements that can be scored, {s['delivered']} were delivered in full "
                 f"({s['hit_rate']:.0%}). A small sample: read each record.")
    if not meta.get("owner_checked"):
        st.warning("These records were extracted by pattern matching and given a first-pass review by Claude. "
                   "The owner's hand check is still pending (set owner_checked to true in the JSON once done).")
    rec = guidance.recurring_reasons(recs)
    if rec:
        st.markdown("**Reasons that recur across calls:** " +
                    "; ".join(f"{k} (calls dated {', '.join(v)})" for k, v in rec.items()))
    else:
        st.caption("No stated reason for a miss has appeared in two different calls yet.")
    plans = [r for r in recs if r["metric"] in ("capex", "debt")]
    if plans:
        st.markdown("**Stated capex and debt plans**")
        for r in plans:
            st.write(f"- {r['promised_value']} ({r['horizon']}): {r['quote']}")
    only = st.multiselect("Filter by status", list(STATUS_LABEL.values()), default=list(STATUS_LABEL.values()))
    inv = {v: k for k, v in STATUS_LABEL.items()}
    for r in sorted(recs, key=lambda x: (x["date"], x["id"]), reverse=True):
        if STATUS_LABEL[r["status"]] not in only:
            continue
        head = f"{STATUS_LABEL[r['status']]} | {r['date']} | {r['metric']} | {r['promised_value']} | {r['horizon']}"
        with st.expander(head):
            st.markdown(f"> {r['quote']}")
            st.caption(f"{r['source']}, page {r['page']}. [Source document]({r['source_url']})")
            st.markdown(f"**Later actual:** {r['later_actual'] or 'not yet available'}")
            if r.get("actual_source_url"):
                st.caption(f"Actual from {r['actual_source']}, page {r['actual_page']}. [Link]({r['actual_source_url']})")
            if r.get("stated_reason"):
                st.markdown(f"**Stated reason:** {r['stated_reason']}  \nTags: {', '.join(r['stated_reason_tags'])}")
            if r.get("note"):
                st.markdown(f"**Note:** {r['note']}")
            st.caption(f"Status basis: {r['scoring_basis'] or 'n/a'}. Reviewed by: {r['reviewed_by']}.")
            with st.expander("Source passage"):
                st.write(r["passage"])
    st.caption(f"{meta['method']} Built {meta['built']}. Statements are the company's own words and are not "
               "predictions by this tool.")
