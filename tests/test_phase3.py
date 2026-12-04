"""Phase 3 tests: macro indicators, parsing, fallbacks, and integrity of the shipped data files."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from er import fetch, macro

TODAY = date(2026, 12, 1)


def fake_fetched(series, source="Fake feed"):
    return fetch.Fetched(series, "2026-12-01", source, False, {})


# ------------------------------------------------------------------ registry
def test_registry_shape():
    keys = [i.key for i in macro.ALL]
    assert len(keys) == len(set(keys))
    assert len(macro.GLOBAL) == 9                                   # the nine global series in CLAUDE.md
    assert len(macro.INDIA) >= 23
    assert {i.theme for i in macro.INDIA} == set(macro.INDIA_THEMES) and len(macro.INDIA_THEMES) == 7
    for i in macro.ALL:
        if i.provider != "manual":
            assert i.code, i.key
        if i.provider == "worldbank":
            assert i.country, i.key
        assert i.freq in macro.STALE_DAYS and i.region in ("global", "india")


# ------------------------------------------------------------------- parsers
def test_parse_worldbank_drops_empty_years_and_sorts():
    payload = [{"page": 1}, [{"date": "2025", "value": 7.5}, {"date": "2024", "value": None},
                             {"date": "2023", "value": 8.2}]]
    s = fetch.parse_worldbank(payload)
    assert list(s.values) == [8.2, 7.5] and s.index[-1] == pd.Timestamp("2025-12-31")
    assert fetch.parse_worldbank([{"message": "error"}]).empty


def test_parse_fred_handles_missing_marker():
    text = "observation_date,DGS10\n2026-11-25,4.90\n2026-11-26,.\n2026-11-27,4.94\n"
    s = fetch.parse_fred(text)
    assert list(s.values) == [4.90, 4.94] and s.index[-1] == pd.Timestamp("2026-11-27")


# ----------------------------------------------------------------- summarize
def test_summarize_direction_range_and_freshness():
    idx = pd.to_datetime(["2021-11-01", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30"])
    s = pd.Series([50.0, 80.0, 85.0, 95.0, 90.0, 100.0], index=idx)   # first point is just over 5 years back
    out = macro.summarize(s, "daily", today=TODAY)
    assert out["latest"] == 100.0 and out["latest_date"] == pd.Timestamp("2026-11-30")
    assert out["direction"] == "up"                               # vs 90 on or before 31 Oct
    assert (out["low_5y"], out["high_5y"]) == (80.0, 100.0)       # 2021-11-01 is more than 5 years back
    assert out["stale"] is False


def test_summarize_down_flat_and_stale():
    idx = pd.to_datetime(["2026-04-30", "2026-07-31"])
    assert macro.summarize(pd.Series([6.0, 5.0], index=idx), "monthly", today=TODAY)["direction"] == "down"
    assert macro.summarize(pd.Series([100.0, 100.1], index=idx), "monthly", today=TODAY)["direction"] == "flat"
    assert macro.summarize(pd.Series([6.0, 5.0], index=idx), "monthly", today=TODAY)["stale"] is True  # 123 days
    one = macro.summarize(pd.Series([6.0], index=idx[:1]), "monthly", today=TODAY)
    assert one["direction"] == "n/a" and np.isnan(one["low_5y"])           # one reading: no range, no direction


def test_summarize_empty():
    assert macro.summarize(pd.Series(dtype=float), "daily") == {}


# ------------------------------------------------------- live, fallback, missing
def snap_frame(rows):
    df = pd.DataFrame(rows, columns=macro.SNAP_COLUMNS)
    df["date"] = pd.to_datetime(df["date"])
    return df


FOREX = macro.BY_KEY["in_forex"]


def test_live_reading_applies_scale_and_labels_source():
    s = pd.Series([600000.0, 700000.0], index=pd.to_datetime(["2026-08-01", "2026-09-01"]))   # US$ million
    r = macro.read_indicator(FOREX, snap_frame([]), lambda p, c, k: fake_fetched(s, "FRED test"))
    assert r.status == "live" and r.latest == pytest.approx(700.0)        # US$ billion
    assert r.source == "FRED test" and r.as_of == "2026-12-01"


def failing(*_):
    raise RuntimeError("network down")


def test_failed_fetch_falls_back_to_snapshot_with_dates():
    snap = snap_frame([["in_forex", "2026-06-01", 650.0, "FRED saved", "2026-11-01", "", ""],
                       ["in_forex", "2026-07-01", 655.0, "FRED saved", "2026-11-01", "", ""]])
    r = macro.read_indicator(FOREX, snap, failing)
    assert r.status == "snapshot (live fetch failed)" and r.latest == 655.0
    assert r.as_of == "2026-11-01" and r.source == "FRED saved"
    assert "did not respond" in r.note and "network down" not in r.note and "network down" in r.extra["error"]


def test_failed_fetch_and_no_snapshot_is_missing_not_an_error():
    r = macro.read_indicator(FOREX, snap_frame([]), failing)
    assert r.status == "missing" and np.isnan(r.latest) and "did not respond" in r.note and "network down" in r.extra["error"]


def test_manual_indicator_reads_snapshot_and_missing_when_empty():
    ind = macro.BY_KEY["in_cpi"]
    snap = snap_frame([["in_cpi", "2026-10-31", 6.09, "MoSPI", "2026-11-12", "https://x", "Provisional"]])
    r = macro.read_indicator(ind, snap, failing)          # fetcher must not even be needed
    assert r.status == "snapshot" and r.latest == 6.09 and r.source_url == "https://x" and "Provisional" in r.note
    assert macro.read_indicator(ind, snap_frame([]), failing).status == "missing"


def test_load_board_returns_every_indicator_even_when_everything_fails():
    board = macro.load_board(fetcher=failing, snap=snap_frame([]))
    assert set(board) == {i.key for i in macro.ALL}
    assert all(r.status == "missing" for r in board.values())


# ----------------------------------------------------------------- refresh
def test_refresh_keeps_manual_rows_and_old_rows_for_failed_keys(tmp_path):
    p = tmp_path / "macro.csv"
    snap_frame([["in_cpi", "2026-10-31", 6.09, "MoSPI", "2026-11-12", "https://x", ""],
                ["vix", "2026-11-01", 20.0, "old Yahoo", "2026-11-02", "", ""]]).assign(
        date=lambda d: d["date"].dt.date.astype(str)).to_csv(p, index=False)

    def fetcher(provider, code, country):
        if code == "^VIX":
            raise RuntimeError("blocked")
        idx = pd.to_datetime(["2026-11-24", "2026-11-27", "2026-11-30"])
        return fake_fetched(pd.Series([1.0, 2.0, 3.0], index=idx), f"Fake {code}")

    status = macro.refresh_snapshot(fetcher, p)
    out = macro.load_snapshot_file(p)
    assert status["vix"].startswith("FAILED") and status["brent"] == "ok"
    assert (out["key"] == "in_cpi").sum() == 1                              # hand-entered row untouched
    assert out[out["key"] == "vix"]["source"].iloc[0] == "old Yahoo"        # failed key keeps its old rows
    assert (out["key"] == "brent").sum() >= 1


# --------------------------------------------------------- geopolitical flags
def test_geopolitics_filter_by_sector():
    g = pd.DataFrame({"date": pd.to_datetime(["2026-01-01", "2026-02-01", "2026-03-01"]),
                      "sectors": ["Utilities;Finance", "All", "Health Technology"]})
    assert list(macro.geopolitics_for(g, "Utilities").index) == [0, 1]
    assert len(macro.geopolitics_for(g, None)) == 3
    assert list(macro.geopolitics_for(g, "Health Technology").index) == [1, 2]


# ---------------------------------------------- integrity of the shipped data
def test_shipped_snapshot_rows_are_sourced_and_dated():
    snap = macro.load_snapshot_file()
    assert not snap.empty and set(snap["key"]) <= set(macro.BY_KEY)
    assert snap["value"].notna().all() and snap["source"].notna().all() and snap["as_of"].notna().all()
    manual = snap[snap["key"].map(lambda k: macro.BY_KEY[k].provider == "manual")]
    assert not manual.empty
    assert manual["source_url"].astype(str).str.startswith("http").all()       # every hand entry has a link
    assert (manual["date"] <= pd.to_datetime(manual["as_of"])).all()           # period never after release date


def test_every_live_indicator_has_a_saved_fallback():
    snap = macro.load_snapshot_file()
    for i in macro.ALL:
        if i.provider != "manual":
            assert (snap["key"] == i.key).any(), f"{i.key} has no saved fallback; run scripts/make_macro_snapshots.py"


def test_shipped_geopolitics_are_cited_and_tagged():
    g = macro.load_geopolitics()
    assert len(g) >= 3
    for _, row in g.iterrows():
        assert str(row["source_url"]).startswith("http") and row["why_it_matters"].startswith("Possible meaning")
        tags = [t.strip() for t in row["sectors"].split(";")]
        assert all(t in macro.SECTORS or t == "All" for t in tags), tags


def test_blank_manual_indicators_show_as_missing_not_invented():
    board = macro.load_board(fetcher=failing)          # real snapshot file, no network
    assert board["in_pmi_mfg"].status == "missing" and board["in_cpi"].latest == pytest.approx(6.09)
    assert board["in_repo"].latest == pytest.approx(5.25)
    assert np.isnan(board["in_cpi"].low_5y)                      # two points are not a 5-year range


def test_network_down_every_live_indicator_falls_back_with_a_date():
    board = macro.load_board(fetcher=failing)
    for i in macro.ALL:
        if i.provider != "manual":
            r = board[i.key]
            assert r.status == "snapshot (live fetch failed)", i.key
            assert pd.notna(r.latest) and r.latest_date is not None and r.as_of and r.source, i.key
