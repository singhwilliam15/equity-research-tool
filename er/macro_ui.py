"""Streamlit rendering for the Global and India tabs. Logic and data live in er.macro."""
from __future__ import annotations
import pandas as pd
import plotly.express as px
import streamlit as st

from . import macro

ARROW = {"up": "up", "down": "down", "flat": "flat", "n/a": "n/a"}


def fmt_value(v: float, unit: str) -> str:
    if pd.isna(v):
        return "n/a"
    body = f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}"
    return f"{body} {unit}"


def status_text(r: macro.Reading) -> str:
    base = {"live": f"Live (fetched {r.as_of})",
            "snapshot": f"Saved reading (released {r.as_of})",
            "snapshot (live fetch failed)": f"Saved snapshot (live fetch failed; saved {r.as_of})",
            "missing": "No data yet"}[r.status]
    return base + (", STALE" if r.stale and r.status != "missing" else "")


def board_table(readings: list[macro.Reading]) -> pd.DataFrame:
    rows = []
    for r in readings:
        rng = ("n/a" if pd.isna(r.low_5y) else
               f"{fmt_value(r.low_5y, '')} to {fmt_value(r.high_5y, '')}".replace("  ", " "))
        rows.append({
            "Indicator": r.indicator.name,
            "Latest": fmt_value(r.latest, r.indicator.unit) if r.status != "missing" else "n/a",
            "Period": r.latest_date.strftime("%d %b %Y") if r.latest_date is not None else "n/a",
            "5-year range": rng,
            "Direction": ARROW[r.direction],
            "Status": status_text(r),
            "Source": r.source or "n/a",
        })
    return pd.DataFrame(rows).set_index("Indicator")


def _summary_line(readings: list[macro.Reading]) -> str:
    live = sum(r.status == "live" for r in readings)
    snap = sum(r.status.startswith("snapshot") for r in readings)
    miss = sum(r.status == "missing" for r in readings)
    failed = sum(r.status == "snapshot (live fetch failed)" for r in readings)
    stale = sum(r.stale and r.status != "missing" for r in readings)
    txt = f"{live} live, {snap} from saved readings, {miss} with no data yet."
    if failed:
        txt += f" {failed} live fetches failed and fell back to the snapshot."
    if stale:
        txt += f" {stale} readings are older than their normal release cycle (marked STALE)."
    return txt


def _details(readings: list[macro.Reading]) -> None:
    with st.expander("Sources, links and notes for each indicator"):
        for r in readings:
            line = f"**{r.indicator.name}**: {r.source or 'no source yet'}"
            if r.source_url:
                line += f" ([link]({r.source_url}))"
            if r.indicator.note:
                line += f". {r.indicator.note}"
            if r.note:
                line += f" {r.note}"
            st.markdown(line)
        errs = [(r.indicator.name, r.extra["error"]) for r in readings if r.extra.get("error")]
        if errs:
            with st.expander("Technical detail"):
                for n, e in errs:
                    st.code(f"{n}: {e}")


def _chart(readings: list[macro.Reading], key: str) -> None:
    have = [r for r in readings if r.series is not None and len(r.series) >= 2]
    if not have:
        return
    pick = st.selectbox("Chart an indicator", [r.indicator.name for r in have], key=key)
    r = next(x for x in have if x.indicator.name == pick)
    s = r.series[r.series.index >= r.series.index[-1] - pd.DateOffset(years=10)]
    fig = px.line(s, markers=len(s) < 40, title=f"{r.indicator.name} ({r.indicator.unit})")
    fig.update_layout(showlegend=False, xaxis_title="", yaxis_title=r.indicator.unit)
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Source: {r.source}. {status_text(r)}.")


def render_global(board: dict) -> None:
    readings = [board[i.key] for i in macro.GLOBAL]
    st.subheader("Global backdrop")
    st.caption(_summary_line(readings))
    st.dataframe(board_table(readings), width="stretch")
    st.caption("Latest value, its date, the 5-year range and the direction against about a month ago (daily series), "
               "a quarter ago (monthly) or a year ago (annual). Direction is a description, not a forecast.")
    _details(readings)
    _chart(readings, "glob_chart")

    st.subheader("Geopolitical flags")
    g = macro.load_geopolitics()
    pick = st.selectbox("Show flags tagged for", ["All sectors"] + macro.SECTORS, key="geo_sector")
    shown = g if pick == "All sectors" else macro.geopolitics_for(g, pick)
    if shown.empty:
        st.info("No flags tagged for this sector yet.")
    for _, row in shown.iterrows():
        with st.expander(f"{row['date']:%d %b %Y}: {row['event'][:110]}"):
            st.markdown(f"**Sectors:** {row['sectors']}")
            st.markdown(f"**Possible meaning / check:** {row['why_it_matters']}")
            st.markdown(f"**Source:** [{row['source']}]({row['source_url']})")
            if isinstance(row.get("status_note"), str) and row["status_note"]:
                st.caption(row["status_note"])
    st.caption("Flags are curated by hand from the cited sources and are dated at the time of entry; "
               "events move quickly, so check the link for the latest position.")


def render_india(board: dict) -> None:
    st.subheader("India macro dashboard")
    allr = [board[i.key] for i in macro.INDIA]
    st.caption(_summary_line(allr))
    for theme in macro.INDIA_THEMES:
        rs = [board[i.key] for i in macro.INDIA if i.theme == theme]
        st.markdown(f"**{theme}**")
        st.dataframe(board_table(rs), width="stretch")
    st.caption("Live where a stable free feed exists (World Bank, FRED, Yahoo Finance). Everything else is a dated "
               "saved reading with its release date and link, or 'No data yet' where none has been added. "
               "Official Indian sites often block automated requests, so these rows are updated by hand each month "
               "in data/snapshots/macro/macro.csv. Check each against the primary release.")
    _details(allr)
    _chart(allr, "in_chart")
