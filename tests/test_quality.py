"""Shipped quality data checks (offline)."""
import pandas as pd
import pytest

from er import quality




def test_shipped_reliance_items_validate_and_promoter_row_is_sourced():
    items = quality.load_items("RELIANCE.NS")
    assert {i["type"] for i in items} == set(quality.ITEM_TYPES)
    assert all(quality.validate_item(i) == [] for i in items)
    sh = quality.load_shareholding("RELIANCE.NS")
    mar, sep = sh.iloc[0], sh.iloc[-1]
    assert mar["promoter_pct"] == 49.11 and pd.isna(mar["pledged_pct_of_promoter"])     # annual report: pledge not stated, left blank
    assert sep["promoter_pct"] == 50.44 and sep["pledged_pct_of_promoter"] == 0.0       # Sep 2026 filing: no promoter shares encumbered
    assert sep["fii_pct"] == pytest.approx(15.98 + 0.52) and sep["dii_pct"] == pytest.approx(10.31 + 9.47 + 0.05 + 1.62)
    assert all(str(u).startswith("http") for u in sh["source_url"])


def test_shipped_tata_steel_and_sun_items_validate_and_promoter_rows_are_sourced():
    # annual-report row (pledge not stated, blank), then the June 2026 filing with pledge, FII and DII
    for ticker, promoter, later in (("TATASTEEL.NS", 33.19, (32.94, 0.0, 18.27 + 0.63, 14.71 + 9.47 + 0.13 + 1.89)),
                                    ("SUNPHARMA.NS", 54.5, (54.48, 1.65, 14.15 + 0.39, 12.84 + 7.02 + 0.05 + 1.88))):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
        sh = quality.load_shareholding(ticker)
        first, last = sh.iloc[0], sh.iloc[-1]
        assert first["promoter_pct"] == promoter and pd.isna(first["pledged_pct_of_promoter"]), ticker
        assert (last["promoter_pct"], last["pledged_pct_of_promoter"]) == later[:2], ticker
        assert last["fii_pct"] == pytest.approx(later[2]) and last["dii_pct"] == pytest.approx(later[3]), ticker
        assert all(str(u).startswith("http") for u in sh["source_url"])


def test_shipped_britannia_and_ntpc_items_validate_and_missing_data_stays_blank():
    for ticker in ("BRITANNIA.NS", "NTPC.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    last = quality.load_shareholding("NTPC.NS").iloc[-1]
    assert len(quality.load_shareholding("NTPC.NS")) == 1          # the same-quarter filing replaces the annual-report row
    assert last["promoter_pct"] == 51.1 and last["pledged_pct_of_promoter"] == 0.0
    assert last["fii_pct"] == pytest.approx(15.96 + 0.58) and last["dii_pct"] == pytest.approx(17.83 + 8.54 + 0.02 + 2.43)
    assert quality.load_shareholding("BRITANNIA.NS") is None       # the report prints no promoter table: left blank


def test_shipped_asian_paints_and_hdfc_bank_items_validate():
    for ticker in ("ASIANPAINT.NS", "HDFCBANK.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    ap = quality.load_shareholding("ASIANPAINT.NS")
    assert list(ap["promoter_pct"]) == [52.63, 52.65]                # Mar 2026 annual report, then Sep 2026 filing
    assert ap.iloc[-1]["pledged_pct_of_promoter"] == 10.37 and 52344227 / 504985198 * 100 == pytest.approx(10.37, abs=0.01)
    assert quality.load_shareholding("HDFCBANK.NS") is None       # no promoter holding stated: left blank


def test_shipped_tcs_lt_and_titan_items_validate():
    for ticker in ("TCS.NS", "LT.NS", "TITAN.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    promoter = lambda t: quality.load_shareholding(t).iloc[-1]["promoter_pct"]
    assert promoter("TCS.NS") == 71.77
    assert promoter("TITAN.NS") == 48.72                           # 27.88 (TIDCO) + 20.84 (Tata Sons)
    assert promoter("LT.NS") == 0.0                                # the report states the promoter holding is Nil
